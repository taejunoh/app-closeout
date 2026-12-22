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


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse messages echo argument values, which may hold a remote URL.
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: invalid arguments\n")


def iso_date(text: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise ValueError
    return date.fromisoformat(text)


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
        documents = {(f.repo.root, f.path): f for f in files}
        unverified = sum(
            line.count(UNVERIFIED)
            for doc in documents.values()
            for _, line in visible_lines(read_text(doc.repo, doc.path))
        )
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
