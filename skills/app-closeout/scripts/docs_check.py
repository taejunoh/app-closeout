#!/usr/bin/env python3
"""Check the app documents listed in the home README's "App docs" table."""
import argparse
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import date
import json
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote


ROLES = {
    "README": ("readme",),
    "Architecture": ("architecture", "구조"),
    "Operations": ("operations", "운영"),
    "Release": ("release", "출시"),
    "Assets": ("assets", "자산"),
}
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
LINK = re.compile(r"\]\(\s*(?:<([^>]+)>|([^)\s]+))")
HEADING = re.compile(r" {0,3}(#{1,6})(?:\s+(.*))?$")
DELIMITER = re.compile(r":?-+:?")
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
REMOTE = re.compile(
    r"(?:(?:https?|ssh|git)://(?:[^/@]*@)?(?:www\.)?github\.com(?::\d+)?/"
    r"|(?:[^/@:]+@)?github\.com:)"
    r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?",
    re.IGNORECASE,
)
BLOB = re.compile(
    r"https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)/(?:blob|tree)/[^/]+"
    r"(?:/(.*))?",
    re.IGNORECASE,
)
UNVERIFIED = "**Unverified:**"
LEDGER_HEADERS = (  # item, value, held by, renews, source, checked
    ("item", "value", "held by", "renews", "source", "checked"),
    ("항목", "값", "소유·보관", "갱신일", "출처", "확인일"),
)
DATE = r"\d{4}-\d{2}-\d{2}"
# One `path` or [text](link) after "repo:".
SOURCE_ITEM = r"`[^`]+`|\[[^\]]*\]\(\s*(?:<[^>]+>|[^)\s]+)\s*\)"
REPO_SOURCE = re.compile(
    rf"repo:\s*((?:{SOURCE_ITEM})(?:\s*,\s*(?:{SOURCE_ITEM}))*)", re.IGNORECASE
)
RAN_SOURCE = re.compile(
    r"ran:\s*(`+)(?!`).+?(?<!`)\1\s*\(exit (\d+), [0-9a-f]{7,40}\)",
    re.IGNORECASE,
)
READ_SOURCE = re.compile(r"owner|console:\s*.*\w.*", re.IGNORECASE)
MARKER = re.compile(r"last (?:checked|run):", re.IGNORECASE)
CHECKED_LINE = re.compile(rf"Last checked: ({DATE}), commit `[0-9a-f]{{7,40}}`")
RUN_LINE = re.compile(rf"Last run: (?:never recorded|({DATE})(?:, .*\S)?)")
PROCEDURE = re.compile(
    r"(?<![a-z])(?:deploy|deployment|rollback|roll back|restore)(?![a-z])"
    r"|배포|롤백|되돌리기|복원|복구",
    re.IGNORECASE,
)


@dataclass(frozen=True, order=True)
class Finding:
    repo: str
    path: str
    line: int
    level: str  # error | warning
    code: str
    message: str


@dataclass(frozen=True)
class Repo:
    root: Path
    slug: str | None
    tracked: frozenset[str]


@dataclass(frozen=True)
class RoleFile:
    role: str
    repo: Repo
    path: str
    primary: bool


class CannotRun(Exception):
    """The check cannot run (exit 2)."""


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", root, *args], capture_output=True)
    except OSError:
        raise CannotRun("git could not be run") from None


def load_repo(root: Path, *, home: bool = False) -> Repo:
    name = "--home" if home else "--repo"
    error = CannotRun(f"a {name} path is not the top folder of a git repository")
    if not root.is_dir():
        raise error
    top = git(root, "rev-parse", "--show-toplevel")
    if top.returncode or not os.path.samefile(
        os.fsdecode(top.stdout.rstrip(b"\r\n")), root
    ):
        raise error
    root = root.resolve()
    origin = git(root, "remote", "get-url", "origin")
    slug = None
    if not origin.returncode:
        slug = github_slug(os.fsdecode(origin.stdout).strip())
    if slug is None and not home:
        raise CannotRun(f"repository {root.name} has no GitHub origin")
    files = git(root, "ls-files", "-z")
    if files.returncode:
        raise CannotRun(f"cannot list the files of repository {root.name}")
    tracked = frozenset(nfc(os.fsdecode(p)) for p in files.stdout.split(b"\0") if p)
    return Repo(root, slug, tracked)


def github_slug(url: str) -> str | None:
    match = REMOTE.fullmatch(url)
    return f"{match[1]}/{match[2]}".lower() if match else None


def visible_lines(text: str) -> Iterator[tuple[int, str]]:
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = ""
        elif match and not (match[1][0] == "`" and "`" in match[2]):
            fence = match[1]
        else:
            yield number, line


def cells(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = re.sub(r"(?<!\\)\|$", "", body)
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", body)]


def links(line: str) -> list[str]:
    return [a or b for a, b in LINK.findall(CODE.sub("", line))]


def tables(text: str) -> list[tuple[int, list[str], list[tuple[int, list[str]]]]]:
    """Return (header line, header cells, [(line, cells)]) for each table."""
    lines = list(visible_lines(text))
    found = []
    index = 0
    while index + 1 < len(lines):
        (number, header), (after, delimiter) = lines[index], lines[index + 1]
        index += 1
        if not (
            after == number + 1
            and "|" in header
            and "|" in delimiter
            and all(DELIMITER.fullmatch(c) for c in cells(delimiter))
        ):
            continue
        rows = []
        index += 1
        while index < len(lines):
            row, line = lines[index]
            if row != after + len(rows) + 1 or "|" not in line:
                break
            rows.append((row, cells(line)))
            index += 1
        found.append((number, cells(header), rows))
    return found


def app_docs_table(text: str) -> tuple[int, list[tuple[int, list[str]]]]:
    headings = []
    for number, line in visible_lines(text):
        match = HEADING.match(line)
        if match:
            headings.append((number, len(match[1]), match[2] or ""))
    found = tables(text)
    for start, level, title in headings:
        if "app docs" not in title.lower():
            continue
        end = next(
            (n for n, other, _ in headings if n > start and other <= level),
            float("inf"),
        )
        for number, _, rows in found:
            if start < number < end:
                return number, rows
    raise CannotRun("the home README has no App docs table")


def find_path(root: Path, path: str) -> Path | None:
    """Find a file by exact case, also on a case-insensitive file system."""
    current = root
    for part in path.split("/"):
        try:
            names = os.listdir(current)
        except OSError:
            return None
        name = next((n for n in names if nfc(n) == nfc(part)), None)
        if name is None:
            return None
        current = current / name
    return current


def inside(repo: Repo, file: Path) -> bool:
    return Path(os.path.realpath(file)).is_relative_to(repo.root)


def read_text(repo: Repo, path: str) -> str:
    file = find_path(repo.root, path)
    try:
        if file is None or not inside(repo, file):
            raise OSError
        return file.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        raise CannotRun(
            f"cannot read {repo.root.name}:{path} as UTF-8 text"
        ) from None


def home_readme(home: Repo) -> str:
    names = sorted(
        (n for n in os.listdir(home.root) if n.lower() == "readme.md"),
        key=lambda n: (n != "README.md", n),
    )
    if not names or not (home.root / names[0]).is_file():
        raise CannotRun("the home repository has no README.md")
    return names[0]


def resolve(
    target: str, base: str, repo: Repo, repos: dict[str, Repo]
) -> tuple[Repo, str] | None:
    """Resolve a link found in the document at `base` inside `repo`.

    None means an outside URL, an anchor or a mail link. A returned path that
    is ".." or starts with "../" leaves the repository; callers must check.
    """
    url = BLOB.fullmatch(re.split(r"[?#]", target)[0])
    if url:
        repo = repos.get(f"{url[1]}/{url[2]}".lower())
        if repo is None:
            return None
        path = unquote(url[3] or "").lstrip("/")
    elif SCHEME.match(target) or target.startswith("//"):
        return None
    else:
        path = unquote(re.split(r"[?#]", target)[0])
        if not path:
            return None
        if path.startswith("/"):
            path = path.lstrip("/")
        else:
            path = posixpath.join(posixpath.dirname(base), path)
    return repo, nfc(posixpath.normpath(path))


def doc_problem(repo: Repo, path: str) -> tuple[str, str] | None:
    if path == ".." or path.startswith("../"):
        return "DOC_MISSING", "leaves the repository"
    file = find_path(repo.root, path)
    if file is None or not file.is_file():
        return "DOC_MISSING", "points to a missing file"
    if not inside(repo, file):
        return "DOC_MISSING", "leaves the repository"
    # git does not look through a symbolic link, so ask about the real file.
    real = Path(os.path.realpath(file)).relative_to(repo.root).as_posix()
    if nfc(real) not in repo.tracked:
        code = git(repo.root, "check-ignore", "-q", "--", real).returncode
        if code == 0:
            return "DOC_IGNORED", "points to an ignored, untracked file"
        if code != 1:
            raise CannotRun(f"git check-ignore failed in {repo.root.name}")
    return None


def role_files(
    home: Repo, repos: dict[str, Repo]
) -> tuple[list[RoleFile], list[Finding]]:
    readme = home_readme(home)
    header, rows = app_docs_table(read_text(home, readme))
    files: dict[tuple[str, Path, str], RoleFile] = {}
    findings = []

    def error(line, code, message):
        findings.append(
            Finding(home.root.name, readme, line, "error", code, message)
        )

    linked = set()  # roles with a file link, found or not
    listed = set()  # repository roots in the README row
    primaries = set()
    for line, row in rows:
        label = row[0].strip("*_` ").lower()
        role = next((r for r, names in ROLES.items() if label in names), None)
        if role is None:
            continue
        for number, target in enumerate(links(" | ".join(row[1:])), 1):
            found = resolve(target, readme, home, repos)
            if found is None:
                url = BLOB.fullmatch(re.split(r"[?#]", target)[0])
                slug = (
                    f"{url[1]}/{url[2]}".lower() if url else github_slug(target)
                )
                if slug and slug not in repos:
                    linked.add(role)
                    error(
                        line,
                        "REPO_NOT_GIVEN",
                        f"{role}: link {number} is in a repository "
                        "that was not given",
                    )
                continue
            repo, path = found
            linked.add(role)
            if role == "README":
                listed.add(repo.root)
            primary = (role, repo.root) not in primaries
            primaries.add((role, repo.root))
            problem = doc_problem(repo, path)
            if problem:
                error(line, problem[0], f"{role}: link {number} {problem[1]}")
            else:
                files.setdefault(
                    (role, repo.root, path), RoleFile(role, repo, path, primary)
                )
    for role in ROLES:
        if role not in linked:
            error(header, "ROLE_MISSING", f"{role} has no file link")
    for repo in {r.root: r for r in (home, *repos.values())}.values():
        if repo.root not in listed:
            error(
                header,
                "README_NOT_LISTED",
                f"the README of repository {repo.root.name} is not listed",
            )
    return list(files.values()), findings


def iso_date(text: str) -> date:
    if not re.fullmatch(DATE, text):
        raise ValueError
    return date.fromisoformat(text)


def parse_date(text: str) -> date | None:
    try:
        return iso_date(text)
    except ValueError:
        return None


def finding(doc: RoleFile, line: int, level: str, code: str, message: str):
    return Finding(doc.repo.root.name, doc.path, line, level, code, message)


def target_state(repo: Repo, path: str) -> str:
    """Return "outside", "untracked", "folder" or "file" for a resolved path."""
    if path == ".." or path.startswith("../"):
        return "outside"
    file = repo.root if path == "." else find_path(repo.root, path)
    if file is None or not file.exists():
        return "untracked"
    if not inside(repo, file):
        return "outside"
    real = nfc(Path(os.path.realpath(file)).relative_to(repo.root).as_posix())
    if file.is_file():
        return "file" if real in repo.tracked else "untracked"
    if real == "." or any(p.startswith(real + "/") for p in repo.tracked):
        return "folder"
    return "untracked"


def check_links(
    doc: RoleFile,
    text: str,
    repos: dict[str, Repo],
    role_paths: set[tuple[str, str]],
) -> list[Finding]:
    findings = []
    for line, content in visible_lines(text):
        for number, target in enumerate(links(content), 1):
            found = resolve(target, doc.path, doc.repo, repos)
            if found is None:
                continue
            repo, path = found
            state = target_state(repo, path)
            if state == "outside":
                code, problem = "LINK_OUTSIDE", "leaves the repository"
            elif state == "untracked" and (str(repo.root), path) not in role_paths:
                code, problem = "LINK_UNTRACKED", "points to nothing tracked"
            else:
                continue
            findings.append(
                finding(doc, line, "error", code, f"link {number} {problem}")
            )
    return findings


def mask_code(text: str) -> str:
    """Replace code spans, so that a quoted marker is not read as a marker."""
    return CODE.sub("x", text)


def is_unverified(cell: str) -> bool:
    """True if the cell or line has the marker followed by a reason."""
    parts = mask_code(cell).split(UNVERIFIED)[1:]
    return any(re.search(r"\w", part) for part in parts)


def cell_value(cell: str) -> str:
    """The part of a date cell that stands before any Unverified marker."""
    return mask_code(cell).split(UNVERIFIED)[0].strip(" .;,")


def source_problem(
    doc: RoleFile, source: str, repos: dict[str, Repo]
) -> str | None:
    """Return the code for a bad Source cell of a verified row, or None."""
    ran = RAN_SOURCE.fullmatch(source)
    if ran:
        return None if int(ran[2]) == 0 else "LEDGER_SOURCE"
    if READ_SOURCE.fullmatch(source):
        return None
    match = REPO_SOURCE.fullmatch(source)
    if not match:
        return "LEDGER_SOURCE"
    for item in re.findall(SOURCE_ITEM, match[1]):
        if item.startswith("`"):
            path = re.sub(r":\d+$", "", item.strip("`").strip())
            found = doc.repo, nfc(posixpath.normpath(path.lstrip("/")))
        else:
            target = LINK.search(item)
            target = target[1] or target[2]
            found = resolve(target, doc.path, doc.repo, repos)
            if found is None:
                # A repository that was not given cannot be looked into.
                return (
                    "SOURCE_UNTRACKED"
                    if BLOB.fullmatch(re.split(r"[?#]", target)[0])
                    else "LEDGER_SOURCE"
                )
        if target_state(*found) != "file":
            return "SOURCE_UNTRACKED"
    return None


def check_row(
    doc: RoleFile,
    line: int,
    row: dict[str, str],
    unverified: bool,
    repos: dict[str, Repo],
    today: date,
) -> list[Finding]:
    findings = []

    def add(code, message, level="error"):
        findings.append(finding(doc, line, level, code, message))

    renews = cell_value(row["renews"])
    due = parse_date(renews)
    if due:
        days = (due - today).days
        if days < 0:
            level = "warning" if unverified else "error"
            add("RENEWAL_PAST", "Renews: the date has passed", level)
        elif days <= 60:
            add("RENEWAL_SOON", "Renews: due within 60 days", "warning")
    elif renews.lower() not in ("-", "unknown", "모름") and not (
        not renews and is_unverified(row["renews"])
    ):
        add("DATE_INVALID", "Renews: not a date, - or unknown")

    value = cell_value(row["checked"])
    checked = parse_date(value)
    if checked and checked > today:
        add("DATE_INVALID", "Checked: the date is in the future")
        checked = None
    elif not checked and value not in ("", "-"):
        if unverified or re.fullmatch(DATE, value):
            add("DATE_INVALID", "Checked: not a date")
        else:
            add("LEDGER_SOURCE", "Checked: a date is required")
    if unverified:
        return findings
    if value in ("", "-"):
        add("LEDGER_SOURCE", "Checked: a date is required")

    source = row["source"].strip()
    problem = source_problem(doc, source, repos)
    if problem == "SOURCE_UNTRACKED":
        add(problem, "Source: a repo path is not tracked")
    elif problem:
        add(problem, "Source: missing or not one of the accepted forms")
    elif checked and not REPO_SOURCE.fullmatch(source):
        limit = 90 if RAN_SOURCE.fullmatch(source) else 180
        if (today - checked).days > limit:
            add("STALE", f"Checked: older than {limit} days")
    return findings


def check_ledger(
    doc: RoleFile, text: str, repos: dict[str, Repo], today: date
) -> list[Finding]:
    findings = []
    found = False
    for _, header, rows in tables(text):
        names = [h.strip("*_` ").lower() for h in header]
        wanted = next(
            (w for w in LEDGER_HEADERS if set(w) <= set(names)), None
        )
        if wanted is None:
            continue
        found = True
        columns = [names.index(name) for name in wanted]
        keys = LEDGER_HEADERS[0]
        for line, row in rows:
            values = {
                key: row[column] if column < len(row) else ""
                for key, column in zip(keys, columns)
            }
            unverified = any(is_unverified(cell) for cell in row)
            findings += check_row(doc, line, values, unverified, repos, today)
    if not found:
        findings.append(
            finding(doc, 1, "error", "LEDGER_MISSING", "no asset table")
        )
    return findings


def check_markers(doc: RoleFile, text: str, today: date) -> list[Finding]:
    findings = []

    def add(line, code, message, level="error"):
        findings.append(finding(doc, line, level, code, message))

    in_table = {
        line
        for header, _, rows in tables(text)
        for line in (header, *(n for n, _ in rows))
    }
    checked_lines, run_lines, headings = [], [], []
    for number, line in visible_lines(text):
        heading = HEADING.match(line)
        if heading:
            headings.append((number, len(heading[1]), heading[2] or ""))
        for part in cells(line) if number in in_table else [line]:
            reasons = mask_code(part).split(UNVERIFIED)[1:]
            if not all(re.search(r"\w", reason) for reason in reasons):
                add(number, "MARKER_FORMAT", "Unverified: a reason is required")
        stripped = line.strip()
        marker = MARKER.match(stripped)
        if not marker:
            continue
        run = marker[0].lower() == "last run:"
        (run_lines if run else checked_lines).append(number)
        name = "Last run" if run else "Last checked"
        match = (RUN_LINE if run else CHECKED_LINE).fullmatch(stripped)
        if not match:
            add(number, "MARKER_FORMAT", f"{name}: the line has the wrong form")
        elif match[1]:
            day = parse_date(match[1])
            if day is None or day > today:
                add(number, "DATE_INVALID", f"{name}: missing or future date")
            elif not run and doc.primary and (today - day).days > 90:
                if doc.role in ("Architecture", "Operations", "Release"):
                    add(
                        number,
                        "DOC_STALE",
                        "Last checked: older than 90 days",
                        "warning",
                    )
    if not doc.primary or doc.role not in (
        "Architecture",
        "Operations",
        "Release",
    ):
        return findings
    if not checked_lines:
        add(1, "CHECKED_MISSING", "no Last checked line", "warning")
    if doc.role == "Architecture":
        return findings
    for index, (start, level, title) in enumerate(headings):
        if not PROCEDURE.search(title):
            continue
        end = next(
            (n for n, other, _ in headings[index + 1 :] if other <= level),
            float("inf"),
        )
        if not any(start < n < end for n in run_lines):
            add(
                start,
                "RUN_MISSING",
                "no Last run line in this procedure section",
                "warning",
            )
    return findings


def check_documents(
    files: list[RoleFile],
    texts: dict[tuple[str, str], str],
    repos: dict[str, Repo],
    today: date,
) -> list[Finding]:
    """Run each check once per file, whatever number of roles it has."""
    documents: dict[tuple[str, str], list[RoleFile]] = {}
    for doc in files:
        documents.setdefault((str(doc.repo.root), doc.path), []).append(doc)

    def rank(doc):
        # The role that asks the most of the file speaks for it.
        if not doc.primary:
            return 0
        return {"Operations": 2, "Release": 2, "Architecture": 1}.get(doc.role, 0)

    findings = []
    for key, docs in documents.items():
        text = texts[key]
        findings += check_links(docs[0], text, repos, set(documents))
        assets = next((d for d in docs if d.role == "Assets"), None)
        if assets:
            findings += check_ledger(assets, text, repos, today)
        findings += check_markers(max(docs, key=rank), text, today)
    return findings


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse messages echo argument values, which may hold a remote URL.
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: invalid arguments\n")


def load_all(home_path: Path, repo_paths: list[Path]):
    home = load_repo(home_path, home=True)
    given = [home, *(load_repo(path) for path in repo_paths)]
    roots, repos = set(), {}
    for repo in given:
        if repo.root in roots or repo.slug in repos:
            raise CannotRun("the same repository was given twice")
        roots.add(repo.root)
        if repo.slug:
            repos[repo.slug] = repo
    return home, repos


def main(argv: list[str] | None = None) -> int:
    parser = Parser(prog="docs_check.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--home", required=True, type=Path, metavar="REPO")
    parser.add_argument(
        "--repo", action="append", default=[], type=Path, metavar="REPO"
    )
    parser.add_argument("--today", type=iso_date, metavar="YYYY-MM-DD")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return stop.code
    try:
        home, repos = load_all(args.home, args.repo)
        files, findings = role_files(home, repos)
        texts = {
            (str(f.repo.root), f.path): read_text(f.repo, f.path) for f in files
        }
        unverified = sum(
            line.count(UNVERIFIED)
            for text in texts.values()
            for _, line in visible_lines(text)
        )
        # The App docs table already reports its own broken links.
        table_lines = {f.line for f in findings if f.code.startswith("DOC_")}
        readme = home_readme(home)
        findings += [
            f
            for f in check_documents(
                files, texts, repos, args.today or date.today()
            )
            if not (
                f.code.startswith("LINK_")
                and (f.repo, f.path) == (home.root.name, readme)
                and f.line in table_lines
            )
        ]
    except CannotRun as problem:
        print(f"cannot run: {problem}", file=sys.stderr)
        return 2
    except OSError:
        print("cannot run: a file or folder could not be read", file=sys.stderr)
        return 2
    findings.sort()
    errors = sum(f.level == "error" for f in findings)
    warnings = len(findings) - errors
    status = 1 if errors else 0
    if args.json:
        report = {
            "exit": status,
            "errors": errors,
            "warnings": warnings,
            "unverified": unverified,
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(report, ensure_ascii=False))
    else:
        for f in findings:
            print(f"{f.level} {f.code} {f.repo}:{f.path}:{f.line} {f.message}")
        print(f"{errors} errors, {warnings} warnings, {unverified} unverified")
    return status


if __name__ == "__main__":
    sys.exit(main())
