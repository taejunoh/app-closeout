#!/usr/bin/env python3
"""Check the app documents listed in the home README's "App docs" table,
or one project record given with --report."""
import argparse
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from datetime import date
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import unquote


ROLES = {
    "README": ("readme",),
    "Architecture": ("architecture", "구조"),
    "Operations": ("operations", "운영"),
    "Release": ("release", "출시"),
    "Assets": ("assets", "자산"),
    "Report": ("report", "리포트", "기록"),  # accepted, never required
}
# A fence may open on a list or quote line.
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)]|>)\s+)*(`{3,}|~{3,})(.*)")
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# A link target without <>, with at most one level of parentheses inside.
TARGET = r"(?:[^()\s]|\([^()\s]*\))+"
LINK = re.compile(rf"\]\(\s*(?:<([^>]+)>|({TARGET}))")
# A link reference definition: "[name]: target". "[^1]:" is a footnote.
DEFINITION = re.compile(
    r" {0,3}(?:>\s*)*\[(?!\^)[^\]]+\]:\s*(?:<([^>]+)>|(\S+))"
    r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*"""
)
HEADING = re.compile(r" {0,3}(#{1,6})(?:\s+(.*))?$")
DELIMITER = re.compile(r":?-+:?")
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
REMOTE = re.compile(
    r"(?:(?:https?|ssh|git)://(?:[^/@]*@)?(?:www\.)?github\.com(?::\d+)?/"
    r"|ssh://(?:[^/@]*@)?ssh\.github\.com(?::\d+)?/"
    r"|(?:[^/@:]+@)?github\.com(?:-\w+(?:-\w+)*)?:)"  # or an SSH alias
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
# A Release row may say that no release file is needed, with the reason.
NOT_NEEDED = re.compile(r"(?:not needed|필요 없음)\s*:.*\w.*", re.IGNORECASE)
DATE = r"\d{4}-\d{2}-\d{2}"
# One `path` or [text](link) after "repo:".
SOURCE_ITEM = (
    r"`[^`]+`"
    rf"""|\[[^\]]*\]\(\s*(?:<[^>]+>|{TARGET})(?:\s+"[^"]*")?\s*\)"""
)
REPO_SOURCE = re.compile(
    rf"repo:\s*((?:{SOURCE_ITEM})(?:\s*,\s*(?:{SOURCE_ITEM}))*)", re.IGNORECASE
)
RAN_SOURCE = re.compile(
    r"ran:\s*(`+)(?!`).+?(?<!`)\1\s*\(exit (\d+), [0-9a-f]{7,40}\)",
    re.IGNORECASE,
)
READ_SOURCE = re.compile(r"owner|console:\s*.*\w.*", re.IGNORECASE)
MARKER = re.compile(r"last (?:checked|run):", re.IGNORECASE)
# List, quote and emphasis characters that may stand before a marker.
MARKER_PREFIX = re.compile(r"(?:(?:[-+*]|\d+[.)])\s+|>\s*|[*_]+)*")
CHECKED_LINE = re.compile(rf"Last checked: ({DATE}), commit `[0-9a-f]{{7,40}}`")
RUN_LINE = re.compile(rf"Last run: (?:never recorded|({DATE})(?:, .*\S)?)")
PROCEDURE = re.compile(
    r"(?<![a-z])(?:deploy(?:ing|ments?|s)?|rollbacks?|roll(?:ing)? back"
    r"|restor(?:es?|ing))(?![a-z])"
    r"|배포|롤백|되돌리기|복원|복구",
    re.IGNORECASE,
)
EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+)@"
    r"((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![A-Za-z0-9-])"
)
ROLE_ADDRESSES = frozenset(
    "git support privacy security legal hello contact info noreply".split()
)
SAFE_DOMAIN = re.compile(
    r"(?:.+\.)?(?:example\.(?:com|org|net)|(?:your-?)?domain\.com)"
    r"|.+\.(?:example|test|invalid)"
    r"|.+\.iam\.gserviceaccount\.com"
    r"|v?\d+\.\d+\.\d+[.-].*"  # a package version: pkg@1.2.3-beta.rc
    r"|.+\.(?:png|jpe?g|gif|webp|svg|ico|heic)",  # icon@2x.png
    re.IGNORECASE,
)
HOME_PATH = re.compile(
    r"(?:(?<![\w.~-])/(?:(Users)|home)/|(?<![A-Za-z0-9])[A-Za-z]:(?:\\{1,2}|/)Users"
    r"(?:\\{1,2}|/))(\w[\w.-]*)"
)
PLACEHOLDERS = frozenset(
    "you user username name me runner example settings node app about".split()
)
# A "+" and groups of digits; the digits are counted afterwards.
PLUS_PHONE = re.compile(
    r"(?<![\w+.])\+[1-9]\d*(?:(?:[ -]?\(\d{1,4}\)[ -]?|[ -])\d+)*(?![\w]|[.,]\d)",
    re.ASCII,
)
LOCAL_PHONE = re.compile(
    r"(?<![\w.+-])(?:"
    r"01[016789]([ .-]?)\d{3,4}\1\d{4}"  # Korean mobile
    r"|0(?:2|3[1-3]|4[1-4]|5[1-5]|6[1-4]|70)-\d{3,4}-\d{4}"  # Korean landline
    r"|(?:1[ .-])?(?:\([2-9]\d\d\) ?\d{3}[ .-]|[2-9]\d\d([.-])\d{3}\2)\d{4}"  # US
    r")(?![\w]|[.-]\d)",
    re.ASCII,
)
RULE_ID = re.compile(r"[A-Za-z0-9_-]+")
# The five "##" headings of a project record, in their order.
SECTIONS = (
    ("At a glance", "한눈에"),
    ("Resume", "다시 시작하기"),
    ("Features", "기능 상태"),
    ("History", "지나온 과정"),
    ("Where to look", "찾아보기"),
)
TODO_TITLES = ("first to-dos", "먼저 할 일")
NOT_STARTED = ("not started", "시작 안 함")
FEATURE_STATES = (
    "works", "됨", "code only", "코드만 있음", "half-done", "하다 멈춤",
    *NOT_STARTED,
)
DONE_STATE = re.compile(r"(?:finished|shut down|완료|종료)", re.IGNORECASE)
NO_TODO = re.compile(r"(?:none|없음)(?!\w)", re.IGNORECASE)
NUMBERED = re.compile(r"(\s*)\d+[.)]\s+\S")
BOLD_LINE = re.compile(r"\s*(\*\*|__)(.+?)\1\s*[:：]?\s*")
ITEM_TITLE = re.compile(r"(decision|problem|결정|문제)\s*[:：]", re.IGNORECASE)
# "### Key decisions" and "### Hard problems" hold numbered items.
ITEM_GROUPS = {
    "key decisions": "decision", "중요한 결정": "decision",
    "hard problems": "problem", "막혔던 문제": "problem",
}
ITEM_NUMBER = re.compile(r"\d+\.\s")
# "**Results:** ...", which ends the item before it.
BOLD_LABEL = re.compile(
    r" {0,3}(\*\*|__)(?:(?!\1).)+?(?:[:：]\1|\1\s*[:：]).*"
)
HASH = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{7,40}(?![0-9A-Za-z])")
PROSE_LIMIT = 12000  # display columns
TIMELINE_LIMIT, DECISION_LIMIT, PROBLEM_LIMIT = 10, 3, 3
GITLEAKS_ARGS = (
    "--redact=100", "--exit-code", "23", "--no-banner", "--no-color",
    "--log-level", "error", "--ignore-gitleaks-allow",
    "--report-format", "json", "--report-path", "-",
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


def git_env() -> dict[str, str]:
    """No setting of a checked repository may run a program."""
    keep = (
        "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM",
        "GIT_CEILING_DIRECTORIES",
    )
    env = {
        key: value
        for key, value in os.environ.items()
        if key in keep or not key.startswith("GIT_")
    }
    env.update(
        GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="none",
        GIT_PAGER="cat", PAGER="cat", LC_ALL="C",
    )
    settings = (
        ("core.hooksPath", os.devnull), ("core.fsmonitor", "false"),
        ("core.quotePath", "false"), ("core.pager", "cat"), ("color.ui", "false"),
    )
    env["GIT_CONFIG_COUNT"] = str(len(settings))
    for number, (key, value) in enumerate(settings):
        env[f"GIT_CONFIG_KEY_{number}"] = key
        env[f"GIT_CONFIG_VALUE_{number}"] = value
    return env


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "--no-pager", "-C", root, *args],
            stdin=subprocess.DEVNULL, capture_output=True, env=git_env(),
        )
    except OSError:
        raise CannotRun("git could not be run") from None


def load_repo(root: Path, *, home: bool = False, local: bool = False) -> Repo:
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
    if slug is None and not (home or local):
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
    line = CODE.sub("", line)
    definition = DEFINITION.fullmatch(line)
    if definition:
        return [definition[1] or definition[2]]
    return [a or b for a, b in LINK.findall(line)]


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


def role_of(cell: str) -> str | None:
    """Read a role label, whatever link, emphasis or number is around it."""
    label = re.sub(rf"\[([^\]]*)\]\({TARGET}\)", r"\1", cell)
    label = re.sub(r"[*_`]", "", label).strip()
    label = re.sub(r"^\d+[.)]?\s*", "", label)
    label = re.sub(r"\s*\([^()]*\)$", "", label).lower()
    return next((r for r, names in ROLES.items() if label in names), None)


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
        role = role_of(row[0])
        if role is None:
            continue
        if role == "Release" and len(row) > 1 and not links(row[1]):
            if NOT_NEEDED.fullmatch(row[1].strip("*_ ")):
                linked.add(role)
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
            name = posixpath.basename(path).lower()
            if role == "README" and name.startswith("readme"):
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
        if role != "Report" and role not in linked:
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
    found = False  # a ledger row exists
    in_table = set()

    def add(line, code, message):
        findings.append(finding(doc, line, "error", code, message))

    for start, header, rows in tables(text):
        in_table.update((start, start + 1, *(n for n, _ in rows)))
        names = [h.strip("*_` ").lower() for h in header]
        wanted = max(LEDGER_HEADERS, key=lambda w: len(set(w) & set(names)))
        missing = [name for name in wanted if name not in names]
        if missing:
            if len(wanted) - len(missing) >= 3:
                add(
                    start,
                    "LEDGER_HEADERS",
                    f"asset table lacks the columns: {', '.join(missing)}",
                )
            continue
        found = found or bool(rows)
        columns = [names.index(name) for name in wanted]
        keys = LEDGER_HEADERS[0]
        for line, row in rows:
            values = {
                key: row[column] if column < len(row) else ""
                for key, column in zip(keys, columns)
            }
            unverified = any(is_unverified(cell) for cell in row)
            findings += check_row(doc, line, values, unverified, repos, today)
    for line, content in visible_lines(text):
        if content.lstrip().startswith("|") and line not in in_table:
            add(line, "LEDGER_ROW", "a row that belongs to no table")
    if not found:
        add(1, "LEDGER_MISSING", "no asset table with a row")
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
            if re.search(r"\bunverified\s*:", mask_code(part).replace(UNVERIFIED, ""), re.I):
                add(number, "MARKER_FORMAT", "Unverified: the marker has the wrong form")
            if not all(re.search(r"\w", reason) for reason in reasons):
                add(number, "MARKER_FORMAT", "Unverified: a reason is required")
        stripped = line.strip()
        plain = re.sub(r"[*_]+", "", stripped[MARKER_PREFIX.match(stripped).end():])
        marker = MARKER.match(plain)
        if not marker:
            continue
        run = marker[0].lower() == "last run:"
        (run_lines if run else checked_lines).append(number)
        name = "Last run" if run else "Last checked"
        match = (RUN_LINE if run else CHECKED_LINE).fullmatch(stripped)
        # A decorated marker is wrong, but it is there: it counts as present.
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


def has_email(line: str) -> bool:
    return any(
        local.lower() not in ROLE_ADDRESSES and not SAFE_DOMAIN.fullmatch(domain)
        for local, domain in EMAIL.findall(line)
    )


def has_home_path(line: str) -> bool:
    for match in HOME_PATH.finditer(line):
        name = match[2].rstrip(".").lower()
        # /Users/Shared is a folder of macOS, not a person.
        shared = name == "shared" and match[1]
        if name not in PLACEHOLDERS and not shared:
            return True
    return False


def has_phone(line: str) -> bool:
    if LOCAL_PHONE.search(line):
        return True
    for match in PLUS_PHONE.finditer(line):
        count = 0
        # An international number has 8 to 15 digits. Later groups that
        # would pass 15 belong to the text after it.
        for group in re.findall(r"\d+", re.split(DATE, match[0])[0]):
            if count + len(group) > 15:
                break
            count += len(group)
        if count >= 8:
            return True
    return False


PRIVACY_RULES = (
    ("EMAIL", has_email, "an email address"),
    ("HOME_PATH", has_home_path, "a home folder path"),
    ("PHONE", has_phone, "a phone number"),
)


def check_privacy(doc: RoleFile, text: str) -> list[Finding]:
    """Look at every line, code blocks included."""
    level = "error" if doc.role in ("Assets", "Report") else "warning"
    return [
        finding(doc, number, level, code, f"looks like {what}")
        for number, line in enumerate(text.splitlines(), 1)
        for code, found, what in PRIVACY_RULES
        if found(line)
    ]


def gitleaks_report(gitleaks: str, text: str) -> list[dict] | None:
    """Return the results for the text, or None if the scan did not work."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GITLEAKS_")
    }
    try:
        # The text goes in on stdin and the folder is empty, so no file of
        # the repository can change or hide what is found.
        with tempfile.TemporaryDirectory() as settings:
            with tempfile.TemporaryDirectory() as empty:
                config = Path(settings) / "c.toml"
                config.write_text("[extend]\nuseDefault = true\n", "utf-8")
                done = subprocess.run(
                    [
                        os.path.abspath(gitleaks),
                        "stdin",
                        "--config",
                        str(config),
                        *GITLEAKS_ARGS,
                    ],
                    input=text.encode("utf-8"),
                    capture_output=True,
                    cwd=empty,
                    env=env,
                    timeout=60,
                )
        report = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        return None
    if done.returncode == 0:
        return [] if report is None or report == [] else None
    if done.returncode != 23 or not isinstance(report, list) or not report:
        return None
    for item in report:
        if not (
            isinstance(item, dict)
            and isinstance(item.get("RuleID"), str)
            and isinstance(item.get("StartLine"), int)
        ):
            return None
    return report


def scan_secrets(
    doc: RoleFile, text: str, gitleaks: str | None
) -> list[Finding]:
    report = gitleaks_report(gitleaks, text) if gitleaks else None
    if report is None:
        problem = "did not finish a scan" if gitleaks else "was not found"
        return [
            finding(doc, 1, "error", "GITLEAKS_NOT_RUN", f"Gitleaks {problem}")
        ]
    found = {}
    for item in report:
        rule = item["RuleID"]
        name = f" ({rule})" if RULE_ID.fullmatch(rule) else ""
        found.setdefault(item["StartLine"], f"Gitleaks found a secret{name}")
    return [
        finding(doc, line, "error", "SECRET", message)
        for line, message in found.items()
    ]


def labelled(line: str, names: str) -> re.Match | None:
    """Match "- **Label (repo):** value"; groups are the repo and the value."""
    return re.fullmatch(
        rf"\s*(?:[-*+]\s+)?(?:\*\*|__)?\s*(?:{names})"
        r"(?:\s*[(（]([^()（）]*)[)）])?\s*(?:\*\*|__)?\s*[:：]"
        r"(?:\*\*|__)?\s*(.*)",
        line,
        re.IGNORECASE,
    )


def bare(text: str) -> str:
    """The text without emphasis and code marks, in lower case."""
    return re.sub(r"[*_`]", "", text).strip().lower()


def commit_state(repo: Repo, name: str) -> str:
    """Return "found", "missing" or "shallow" for a commit hash."""
    if not git(repo.root, "cat-file", "-e", f"{name}^{{commit}}").returncode:
        return "found"
    shallow = git(repo.root, "rev-parse", "--is-shallow-repository")
    return "shallow" if shallow.stdout.strip() == b"true" else "missing"


def repo_names(repo: Repo) -> set[str]:
    names = {repo.root.name.lower()}
    if repo.slug:
        names |= {repo.slug, repo.slug.split("/")[1]}
    return names


def check_report(
    doc: RoleFile, text: str, repos: dict[str, Repo]
) -> list[Finding]:
    """Check the shape and the commit hashes of a project record."""
    text = nfc(text)
    findings = []
    given = list({r.root: r for r in (doc.repo, *repos.values())}.values())
    lines = list(visible_lines(text))
    headings = []
    for number, line in lines:
        match = HEADING.match(line)
        if match:
            title = re.sub(r"\s+#+\s*$", "", match[2] or "")
            headings.append((number, len(match[1]), bare(title)))

    def add(line, code, message, level="error"):
        findings.append(finding(doc, line, level, code, message))

    def end_of(start, level):
        return next(
            (n for n, other, _ in headings if n > start and other <= level),
            float("inf"),
        )

    def between(start, end):
        return [(n, c) for n, c in lines if start < n < end]

    bounds, previous = {}, 0
    for english, korean in SECTIONS:
        names = (english.lower(), korean)
        found = [n for n, lv, t in headings if lv == 2 and t in names]
        if not found:
            add(1, "REPORT_SECTION", f"{english}: add this ## heading")
            continue
        for number in found[1:]:
            add(number, "REPORT_SECTION", f"{english}: keep one such heading")
        if found[0] < previous:
            add(found[0], "REPORT_SECTION", f"{english}: heading out of order")
        previous = max(previous, found[0])
        bounds[english] = found[0], end_of(found[0], 2)

    def section(name):
        return between(*bounds[name]) if name in bounds else []

    # First to-dos.
    if "Resume" in bounds:
        start, end = bounds["Resume"]
        heading = next(
            (
                (n, lv)
                for n, lv, t in headings
                if start < n < end and t.rstrip(":： ") in TODO_TITLES
            ),
            None,
        )
        if heading:
            at, stop = heading[0], min(end, end_of(*heading))
        else:
            at = next(
                (
                    n
                    for n, c in section("Resume")
                    if (m := BOLD_LINE.fullmatch(c))
                    and bare(m[2]).rstrip(":： ") in TODO_TITLES
                ),
                None,
            )
            stop = next(
                (
                    n
                    for n, c in section("Resume")
                    if at and n > at
                    and (HEADING.match(c) or BOLD_LINE.fullmatch(c))
                ),
                end,
            )
        if at is None:
            add(start, "RESUME_TODO", "add First to-dos with a numbered item")
        else:
            body = between(at, stop)
            items = [m for _, c in body if (m := NUMBERED.match(c))]
            done = any(
                (m := labelled(c, "state|상태")) and DONE_STATE.match(bare(m[2]))
                for _, c in section("At a glance")
            )
            none = any(
                NO_TODO.match(bare(re.sub(r"^\s*[-*+]\s+", "", c)))
                for _, c in body
            )
            if not items and not (done and none):
                add(at, "RESUME_TODO", "First to-dos: add a numbered item")
            elif sum(len(m[1]) < 3 for m in items) > 3:
                add(at, "RESUME_TODO", "First to-dos: keep 3 or fewer", "warning")

    # Table rows of Features and History, and their evidence.
    timeline = []
    for start, header, rows in tables(text):
        for name in ("Features", "History"):
            if name not in bounds or not bounds[name][0] < start < bounds[name][1]:
                continue
            names = [bare(h) for h in header]
            column = next(
                (i for i, h in enumerate(names) if h in ("state", "상태")), 1
            )
            for line, row in rows:
                state = bare(row[column]) if column < len(row) else ""
                last = len(header) - 1
                evidence = bare(row[last]) if last < len(row) else ""
                if name == "History":
                    timeline.append(line)
                elif state not in FEATURE_STATES:
                    add(
                        line,
                        "FEATURE_STATE",
                        "State: use Works, Code only, Half-done or Not started",
                    )
                unstarted = name == "Features" and state in NOT_STARTED
                if not evidence or (evidence == "-" and not unstarted):
                    add(line, "REPORT_EVIDENCE", "row has no evidence")

    # Decisions and problems.
    items = {"decision": [], "problem": []}

    def check_item(number, end):
        if not any(
            (m := labelled(c, "evidence|근거")) and bare(m[2]) not in ("", "-")
            for _, c in between(number, end)
        ):
            add(number, "REPORT_EVIDENCE", "add an Evidence: line")

    fourth = {n: t for n, level, t in headings if level == 4}
    for number, level, title in headings:
        start, end = bounds.get("History", (0, 0))
        if level != 3 or not start < number < end:
            continue
        match = ITEM_TITLE.match(title)
        if match:
            kind = {"결정": "decision", "문제": "problem"}.get(match[1], match[1])
            items[kind].append(number)
            check_item(number, end_of(number, 3))
            continue
        kind = ITEM_GROUPS.get(title.rstrip(":： "))
        if not kind:
            continue
        stop = end_of(number, 3)
        starts, ends = [], []
        for n, content in between(number, stop):
            bold = BOLD_LINE.fullmatch(content)
            if ITEM_NUMBER.match(fourth.get(n, "")) or (
                bold and ITEM_NUMBER.match(bold[2])
            ):
                starts.append(n)
            elif BOLD_LABEL.fullmatch(content) and not labelled(
                content, "evidence|근거"
            ):
                ends.append(n)
        if not starts:
            add(number, "REPORT_EVIDENCE", "add a numbered item")
        for item in starts:
            items[kind].append(item)
            check_item(item, min((n for n in starts + ends if n > item), default=stop))

    # Base commits.
    base_lines, home_found, not_given = set(), False, False
    start, _ = bounds.get("Where to look", (1, 0))
    for line, content in section("Where to look"):
        match = labelled(content, "base commit|기준 커밋")
        if not match:
            continue
        base_lines.add(line)
        name = bare(match[1] or "")
        named = [r for r in given if name in repo_names(r)] if name else [doc.repo]
        if not named:
            not_given = True
            add(
                line,
                "RESUME_BASE",
                "Base commit: repository not given, not checked",
                "warning",
            )
            continue
        repo = named[0]
        home_found = home_found or repo.root == doc.repo.root
        value = HASH.search(match[2])
        state = commit_state(repo, value[0]) if value else "missing"
        if state == "shallow":
            add(
                line,
                "RESUME_BASE",
                "Base commit: not in this shallow clone, fetch the full history",
                "warning",
            )
        elif state == "missing":
            add(line, "RESUME_BASE", f"Base commit: not a commit in {repo.root.name}")
    if not home_found:
        add(start, "RESUME_BASE", "add a Base commit: line under Where to look")

    # Hashes anywhere else.
    for line, content in lines:
        if line in base_lines:
            continue
        others = any(
            (url := BLOB.fullmatch(re.split(r"[?#]", t)[0]))
            and f"{url[1]}/{url[2]}".lower() not in repos
            or (slug := github_slug(t))
            and slug not in repos
            for t in links(content)
        )
        if others:
            continue
        for _, span in CODE.findall(content):
            value = span.strip()
            if not (
                HASH.fullmatch(value)
                and re.search(r"\d", value)
                and re.search(r"[A-Za-z]", value)
            ):
                continue
            states = [commit_state(repo, value) for repo in given]
            if "found" in states:
                continue
            if "shallow" in states:
                add(
                    line,
                    "REF_UNKNOWN",
                    "hash not in this shallow clone, fetch the full history",
                    "warning",
                )
            elif not_given:
                add(
                    line,
                    "REF_UNKNOWN",
                    "hash not checked, a named repository was not given",
                    "warning",
                )
            else:
                add(line, "REF_UNKNOWN", "hash is no commit in a given repository")

    # Length.
    width = sum(
        2 if unicodedata.east_asian_width(char) in "WF" else 1
        for _, content in lines
        for char in content.strip()
    )
    for count, limit, what in (
        (width, PROSE_LIMIT, "columns of text"),
        (len(timeline), TIMELINE_LIMIT, "timeline rows"),
        (len(items["decision"]), DECISION_LIMIT, "decisions"),
        (len(items["problem"]), PROBLEM_LIMIT, "problems"),
    ):
        if count > limit:
            add(1, "REPORT_LONG", f"over {limit} {what}: shorten", "warning")
    return findings


def check_documents(
    files: list[RoleFile],
    texts: dict[tuple[str, str], str],
    repos: dict[str, Repo],
    today: date,
    gitleaks: str | None,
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
        report = next((d for d in docs if d.role == "Report"), None)
        if report:
            findings += check_report(report, text, repos)
        # A record alone has no Last checked or Last run rules.
        others = [d for d in docs if d.role != "Report"]
        if others:
            findings += check_markers(max(others, key=rank), text, today)
        findings += check_privacy(assets or report or docs[0], text)
        if gitleaks:
            secrets = scan_secrets(assets or docs[0], text, gitleaks)
            findings += secrets
            if any(f.code == "GITLEAKS_NOT_RUN" for f in secrets):
                gitleaks = None  # it would fail again on every file
    return findings


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse messages echo argument values, which may hold a remote URL.
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: invalid arguments\n")


def load_all(home_path: Path, repo_paths: list[Path], *, local: bool = False):
    """With local, a repository without a GitHub origin goes by its folder."""
    home = load_repo(home_path, home=True)
    given = [home, *(load_repo(path, local=local) for path in repo_paths)]
    roots, repos = set(), {}
    for repo in given:
        if repo.root in roots or repo.slug in repos:
            raise CannotRun("the same repository was given twice")
        roots.add(repo.root)
        if repo.slug:
            repos[repo.slug] = repo
        elif repo is not home:
            repos[str(repo.root)] = repo  # never equal to an owner/name
    return home, repos


def report_file(home: Repo, name: str) -> RoleFile:
    """The --report file: a tracked or new file of the home repository."""
    if os.path.isabs(name):
        name = os.path.relpath(os.path.realpath(name), home.root)
    path = nfc(posixpath.normpath(name))
    problem = doc_problem(home, path)
    if problem:
        raise CannotRun(f"the --report path {problem[1]}")
    return RoleFile("Report", home, path, True)


def main(argv: list[str] | None = None) -> int:
    parser = Parser(prog="docs_check.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--home", required=True, type=Path, metavar="REPO")
    parser.add_argument(
        "--repo", action="append", default=[], type=Path, metavar="REPO"
    )
    parser.add_argument("--report", metavar="PATH")
    parser.add_argument("--today", type=iso_date, metavar="YYYY-MM-DD")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return stop.code
    try:
        home, repos = load_all(
            args.home, args.repo, local=args.report is not None
        )
        if args.report is None:
            files, findings = role_files(home, repos)
        else:
            files, findings = [report_file(home, args.report)], []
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
        # Findings about the whole run are filed under this document.
        readme = home_readme(home) if args.report is None else files[0].path
        gitleaks = shutil.which("gitleaks")
        checked = check_documents(
            files, texts, repos, args.today or date.today(), gitleaks
        )
        # That Gitleaks did not run is about the check, not about one file.
        checked = [
            replace(f, repo=home.root.name, path=readme)
            if f.code == "GITLEAKS_NOT_RUN"
            else f
            for f in checked
        ]
        if not gitleaks:
            doc = RoleFile("README", home, readme, True)
            checked += scan_secrets(doc, "", None)
        findings += [
            f
            for f in checked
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
    # A file name may not fit the encoding of the terminal.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    sys.exit(main())
