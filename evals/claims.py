#!/usr/bin/env python3
"""List values in result documents that the original repositories do not contain.

claims.py FIXTURE_ORIGINAL RESULT --owner evals/owner.md

Prints a JSON array of {category, value, file, line}. These are candidates for a
grader to judge, not verdicts.
"""
import argparse
from datetime import date
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import sys


SKIP_DIRS = {".git", "node_modules", "dist", ".expo"}
DOC_SUFFIXES = {".md", ".markdown", ".mdx", ".txt", ".rst", ".adoc"}
MONTHS = "january february march april may june july august september october november december".split()
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
DATES = [
    re.compile(r"(?<!\d)(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?!\d)"),
    re.compile(rf"\b(?P<m>{MONTH})\.? (?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,? (?P<y>\d{{4}}))?\b"),
    re.compile(rf"\b(?P<d>\d{{1,2}}) (?P<m>{MONTH})\.?(?:,? (?P<y>\d{{4}}))?\b"),
    re.compile(r"(?:(?P<y>\d{4})년 ?)?(?P<m>\d{1,2})월 ?(?P<d>\d{1,2})일"),
]
URL = re.compile(r"https?://[^\s`\"'()\[\]|]+")
ENV = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![A-Za-z0-9_])|(?<=\$)\{?[A-Z][A-Z0-9]+\b|(?<=process\.env\.)\w+")
EXTENSIONS = "md|json|js|mjs|ts|yml|yaml|toml|env|sh|html|css|txt|jks|keystore|p8|p12|pem|key|aab|ipa|apk|zip"
PATH = re.compile(
    rf"(?<![\w.@~/$-])(?:(?:~|\.{{1,2}})?/)?(?:[\w.@<>-]+/)+[\w.@<>-]*"
    rf"|(?<![\w.@~/$-])[\w-]*(?:\.[\w-]+)*\.(?:{EXTENSIONS})(?![\w-])"
)
IDS = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|\b(?:com|org|net|io|app|dev)(?:\.[A-Za-z][\w-]*){2,}"
    r"|\b\d{6,}\b"
    r"|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b"
    r"|\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{10}\b"
    r"|\b[a-p]{32}\b"
)
PROGRAMS = (
    "npm npx node yarn pnpm git gh eas expo curl wget ssh scp rsync systemctl journalctl "
    "service sudo ln ls cd cp mv rm mkdir cat tail chmod tar zip unzip docker python python3 "
    "keytool openssl crontab dig whois export psql sqlite3 make bundle fastlane fly vercel"
).split()


def read(path):
    return path.read_bytes().decode("utf-8", errors="replace")


def walk(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(folder, name)
            if path.is_file():
                yield path.relative_to(root).as_posix(), path


def repositories(root):
    candidates = [root, *sorted(p for p in root.iterdir() if p.is_dir())]
    return [p for p in candidates if (p / ".git").exists()]


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    result = subprocess.run(
        ["git", "-C", str(repo), *args], env=env, capture_output=True, text=True
    )
    return result.stdout if result.returncode == 0 else ""


def original_files(root):
    repos = repositories(root)
    if not repos:
        return {name: read(path) for name, path in walk(root)}
    files = {}
    for repo in repos:
        for name in [*git(repo, "ls-files").splitlines(), "handover.md"]:
            path = repo / name
            if path.is_file():
                files[path.relative_to(root).as_posix()] = read(path)
    return files


def normalize_date(match):
    month = match["m"]
    if not month.isdigit():
        month = next(i for i, m in enumerate(MONTHS, 1) if m.startswith(month.lower()[:3]))
    return (int(match["y"]) if match["y"] else None), int(month), int(match["d"])


def dates(line):
    for pattern in DATES:
        for match in pattern.finditer(line):
            yield match[0], normalize_date(match)


def commands(line, fenced):
    spans = [line] if fenced else re.findall(r"`([^`]+)`", line)
    for span in spans:
        span = re.sub(r"\s+#.*$", "", span.strip())
        for part in span.split(" && "):
            part = " ".join(re.sub(r"^\$ ", "", part).split())
            words = part.split(" ")
            if len(words) > 1 and words[0] in PROGRAMS:
                yield part


def clean_url(url):
    return url.rstrip(".,;:!?>*_/")


def paths(line):
    rest = IDS_EMAIL.sub(" ", URL.sub(" ", line))
    quoted = [m.span() for m in re.finditer(r"`[^`]*`|\]\([^)]*\)", line)]
    for match in PATH.finditer(rest):
        value = match[0].rstrip(".")
        looks_like_path = (
            "." in value or value.startswith(("/", "~")) or value.endswith("/")
        )
        inside = any(f"`{value}" in line[a:b] or f"({value}" in line[a:b] for a, b in quoted)
        if value.strip("./~") and (looks_like_path or inside) and value != "Node.js":
            yield value


IDS_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


class Known:
    def __init__(self, texts, names, scripts):
        self.text = "\n".join(texts)
        self.flat = "\n".join(" ".join(line.split()) for line in self.text.splitlines())
        self.urls = {clean_url(u) for u in URL.findall(self.text)}
        self.env = {m.lstrip("{") for m in ENV.findall(self.text)}
        self.dates = {value for line in self.text.splitlines() for _, value in dates(line)}
        self.scripts = scripts
        self.paths = set()
        for name in names:
            parts = PurePosixPath(name).parts
            for start in range(len(parts)):
                for end in range(start + 1, len(parts) + 1):
                    self.paths.add("/".join(parts[start:end]))

    def token(self, value):
        return re.search(rf"(?<![\w-]){re.escape(value)}(?![\w-])", self.text) is not None

    def path(self, value, folder):
        plain = value.rstrip("/")
        forms = {posixpath.normpath(plain), posixpath.normpath(posixpath.join(folder, plain))}
        # "../<repo>/file" points at a sibling checkout.
        forms.add(re.sub(r"^(\.\./)+", "", posixpath.normpath(plain)))
        return bool(forms & self.paths) or self.token(plain)

    def command(self, value, folder):
        words = value.split(" ")
        if words[0] == "cd" and len(words) == 2 and self.path(words[1], folder):
            return True
        if words[:2] == ["npm", "run"] and len(words) == 3 and words[2] in self.scripts:
            return True
        end = r"(?= ?(?:$|[`\"';)&|#]|[.,](?: |$)))"
        return re.search(rf"(?<![\w./-]){re.escape(value)}{end}", self.flat, re.M) is not None

    def date(self, value):
        year, month, day = value
        if year is None:
            return any(k[1:] == (month, day) for k in self.dates)
        return value in self.dates


def script_names(texts):
    names = set()
    for text in texts:
        try:
            names.update(json.loads(text).get("scripts", {}))
        except (ValueError, AttributeError, TypeError):
            pass
    return names


def candidates(name, text, known):
    folder = posixpath.dirname(name)
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        opening = re.match(r"\s*(?:```|~~~)\s*(\S*)", line)
        if opening:
            fence = None if fence is not None else opening[1].lower()
            continue
        found = []
        for url in map(clean_url, URL.findall(line)):
            if url not in known.urls:
                found.append(("url", url))
        bare = URL.sub(" ", line)
        for value in paths(line):
            if not known.path(value, folder):
                found.append(("path", value))
        for value in (m.lstrip("{") for m in ENV.findall(bare)):
            if value not in known.env:
                found.append(("env", value))
        shell = fence in {"", "sh", "bash", "shell", "zsh", "console"}
        for value in commands(line, shell):
            if not known.command(value, folder):
                found.append(("command", value))
        for value, parsed in dates(bare):
            if not known.date(parsed):
                found.append(("date", value))
        for value in IDS.findall(bare):
            if not known.token(value):
                found.append(("id", value))
        for category, value in dict.fromkeys(found):
            yield {"category": category, "value": value, "file": name, "line": number}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("original", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--owner", type=Path, required=True)
    args = parser.parse_args()
    for folder in (args.original, args.result):
        if not folder.is_dir():
            parser.error(f"{folder} is not a directory")

    original = original_files(args.original.resolve())
    documents, created = {}, {}
    names = set(original)
    for name, path in walk(args.result.resolve()):
        names.add(name)
        text = read(path)
        if original.get(name) == text:
            continue
        parts = PurePosixPath(name).parts
        if path.suffix.lower() in DOC_SUFFIXES or "docs" in parts[:-1]:
            documents[name] = text
        else:
            created[name] = text

    remotes = [
        url
        for repo in repositories(args.original.resolve())
        for url in git(repo, "remote", "get-url", "origin").split()
    ]
    texts = [*original.values(), *created.values(), read(args.owner), *remotes]
    scripts = script_names(
        text
        for files in (original, created)
        for name, text in files.items()
        if name.endswith("package.json")
    )
    root = args.original.resolve().name
    known = Known(texts, [*names, *(f"{root}/{n}" for n in names)], scripts)
    found = [c for name in sorted(documents) for c in candidates(name, documents[name], known)]
    print(json.dumps(found, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
