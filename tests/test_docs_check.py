from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import string
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/app-closeout/scripts"
SCRIPT = SCRIPTS / "docs_check.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import docs_check  # noqa: E402

MOBILE = "https://github.com/acme/tidepool-mobile"
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
ROLES = {
    "README": f"[Web](README.md), [Mobile]({MOBILE}/blob/HEAD/README.md)",
    "Architecture": "[a](docs/architecture.md)",
    "Operations": "[o](docs/runbook.md)",
    "Release": f"[Web](docs/release.md), [Mobile]({MOBILE}/blob/HEAD/docs/shipping.md)",
    "Assets": "[s](docs/assets.md)",
}


TODAY = date(2026, 12, 22)
CHECKED = "Last checked: 2026-12-20, commit `74b5bfd`\n"
HEADER = (
    "| Item | Value | Held by | Renews | Source | Checked |\n"
    "|---|---|---|---|---|---|\n"
)


def day(offset):
    return (TODAY + timedelta(offset)).isoformat()


def row(renews="-", source="owner", checked=day(0), value="v"):
    return f"| i | {value} | h | {renews} | {source} | {checked} |\n"


# A valid ledger that never goes stale, whatever the real date is.
ASSETS = HEADER + row(source="repo: `README.md`", checked="2000-01-01")


def fake_token():
    letters = string.ascii_letters + string.digits
    return "gh" + "p_" + "".join(secrets.choice(letters) for _ in range(36))


def readme(**changes):
    rows = dict(ROLES, **changes)
    body = "".join(f"| {k} | {v} |\n" for k, v in rows.items() if v is not None)
    return f"# Tidepool\n\n## App docs\n\n| Role | Files |\n|---|---|\n{body}"


LOAD_REPO = docs_check.load_repo
FIXTURES = None


def git(repo, *args):
    subprocess.run(
        ["git", "-C", repo, *args], env=ENV, check=True, capture_output=True
    )


def make_repo(root, origin, files):
    root.mkdir()
    git(root, "init", "-q", "--template=")  # no sample hooks to copy
    if origin:
        git(root, "remote", "add", "origin", origin)
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    return root


def fixtures():
    """Build the two repositories once; each test works on its own copy."""
    global FIXTURES
    if FIXTURES is None:
        tmp = tempfile.TemporaryDirectory()
        unittest.addModuleCleanup(tmp.cleanup)
        FIXTURES = Path(tmp.name)
        docs = ("architecture", "runbook", "release")
        make_repo(
            FIXTURES / "web",
            "git@github.com:acme/tidepool.git",
            {
                "README.md": readme(),
                **{f"docs/{d}.md": CHECKED for d in docs},
                "docs/assets.md": ASSETS,
            },
        )
        make_repo(
            FIXTURES / "mobile",
            MOBILE + ".git",
            {"README.md": "# Mobile\n", "docs/shipping.md": CHECKED},
        )
    return FIXTURES


def tearDownModule():
    global FIXTURES
    FIXTURES = None  # the module cleanup removes the folder


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.loaded = None  # repositories by slug, for CheckBase.repos
        self.cache = {}  # repositories by (path, home), for run_cli
        # A clean stand-in, so results do not depend on an installed Gitleaks.
        self.bin = self.tmp / "bin"
        self.program(self.bin / "gitleaks", "echo '[]'\n")
        self.path = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        for name in ("web", "mobile"):
            shutil.copytree(fixtures() / name, self.tmp / name)
        self.web, self.mobile = self.tmp / "web", self.tmp / "mobile"

    def program(self, path, body, shell="/bin/sh"):
        self.write(path, f"#!{shell}\n{body}")
        path.chmod(0o755)
        return str(path)

    def git(self, repo, *args):
        # The tracked files or the origin may change.
        self.loaded = None
        self.cache.clear()
        git(repo, *args)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def repo(self, name, origin, files):
        return make_repo(self.tmp / name, origin, files)

    def load(self, root, *, home=False, local=False):
        key = (str(root), home, local)
        if key not in self.cache:
            self.cache[key] = LOAD_REPO(root, home=home, local=local)
        return self.cache[key]

    def run_cli(self, *args):
        """Call main() here; SubprocessTests covers the script as a program."""
        args = [str(a) for a in args]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, dict(ENV, PATH=self.path), clear=True):
            with mock.patch.object(docs_check, "load_repo", self.load):
                with redirect_stdout(out), redirect_stderr(err):
                    status = docs_check.main(args)
        return subprocess.CompletedProcess(
            args, status, out.getvalue(), err.getvalue()
        )

    def check(self, *args, repos=None):
        args = ["--home", self.web, "--today", TODAY.isoformat(), *args]
        for repo in [self.mobile] if repos is None else repos:
            args += ["--repo", repo]
        result = self.run_cli(*args, "--json")
        self.assertIn(result.returncode, (0, 1), result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["exit"], result.returncode)
        return report

    def codes(self, **kwargs):
        return [f["code"] for f in self.check(**kwargs)["findings"]]

    def cannot_run(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        return result.stderr


class ParsingTests(unittest.TestCase):
    def setUp(self):
        self.d = docs_check

    def test_github_slug(self):
        for url in (
            "https://github.com/Acme/Notes.git",
            "https://user:pw@github.com/acme/notes",
            "git@github.com:acme/notes.git",
            "ssh://git@github.com:22/acme/notes/",
        ):
            self.assertEqual(self.d.github_slug(url), "acme/notes", url)
        for url in (
            "https://gitlab.com/acme/notes",
            "https://github.com.evil.test/acme/notes",
            "https://github.com/acme/notes/blob/HEAD/README.md",
            "../notes",
        ):
            self.assertIsNone(self.d.github_slug(url), url)

    def test_visible_lines_cells_links(self):
        text = "a\n```md\n[x](y.md)\n```\n~~~~\n~~~\nb\n~~~~\nc"
        self.assertEqual(list(self.d.visible_lines(text)), [(1, "a"), (9, "c")])
        self.assertEqual(self.d.cells(r"| a \| b | c |"), ["a | b", "c"])
        self.assertEqual(
            self.d.links("`[n](no.md)` [y](<a b.md>) [z](c.md \"t\")"),
            ["a b.md", "c.md"],
        )

    def test_tables(self):
        text = "x | y\n\n| a | b |\n|---|:-:|\n| 1 | 2 |\n\n```\n|c|\n|-|\n```\n"
        self.assertEqual(
            self.d.tables(text), [(3, ["a", "b"], [(5, ["1", "2"])])]
        )

    def test_resolve(self):
        home = self.d.Repo(Path("/h"), "acme/notes", frozenset())
        other = self.d.Repo(Path("/o"), "acme/app", frozenset())
        repos = {"acme/notes": home, "acme/app": other}

        def resolve(target):
            return self.d.resolve(target, "docs/a.md", home, repos)

        self.assertEqual(resolve("b%20c.md#x"), (home, "docs/b c.md"))
        self.assertEqual(resolve("/README.md"), (home, "README.md"))
        self.assertEqual(resolve("../../x.md"), (home, "../x.md"))
        self.assertEqual(
            resolve("https://github.com/Acme/App/blob/main/d/e.md?plain=1"),
            (other, "d/e.md"),
        )
        self.assertEqual(
            resolve("https://github.com/acme/notes/tree/HEAD/docs"), (home, "docs")
        )
        for target in (
            "#top",
            "mailto:a@b.invalid",
            "https://example.com/blob/HEAD/a",
            "//example.com/a",
            "https://github.com/acme/unknown/blob/HEAD/a.md",
            "https://github.com/acme/app",
        ):
            self.assertIsNone(resolve(target), target)


class RoleTests(Base):
    def set_readme(self, **changes):
        self.write(self.web / "README.md", readme(**changes))

    def test_clean(self):
        report = self.check()
        self.assertEqual(
            report,
            {"exit": 0, "errors": 0, "warnings": 0, "unverified": 0, "findings": []},
        )
        result = self.run_cli("--home", self.web, "--repo", self.mobile)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "0 errors, 0 warnings, 0 unverified\n")

    def test_role_files(self):
        d = docs_check
        home = d.load_repo(self.web, home=True)
        mobile = d.load_repo(self.mobile)
        repos = {home.slug: home, mobile.slug: mobile}
        self.set_readme(Release="[a](docs/release.md), [b](docs/assets.md)")
        files, findings = d.role_files(home, repos)
        self.assertEqual(findings, [])
        self.assertEqual(
            [(f.path, f.primary) for f in files if f.role == "Release"],
            [("docs/release.md", True), ("docs/assets.md", False)],
        )
        self.assertEqual(
            [f.repo for f in files if f.role == "README"], [home, mobile]
        )

    def test_korean_roles(self):
        text = readme()
        for english, korean in (
            ("Architecture", "구조"),
            ("Operations", "운영"),
            ("Release", "출시"),
            ("Assets", "자산"),
        ):
            text = text.replace(f"| {english} |", f"| {korean} |")
        self.write(self.web / "README.md", text)
        self.assertEqual(self.codes(), [])

    def test_role_missing(self):
        self.set_readme(Operations=None, Assets="see the wiki")
        report = self.check()
        self.assertEqual(report["exit"], 1)
        self.assertEqual(report["errors"], 2)
        self.assertEqual(
            {f["code"] for f in report["findings"]}, {"ROLE_MISSING"}
        )
        self.assertEqual(
            report["findings"][1],
            {
                "repo": "web",
                "path": "README.md",
                "line": 5,
                "level": "error",
                "code": "ROLE_MISSING",
                "message": "Operations has no file link",
            },
        )

    def test_readme_not_listed(self):
        self.set_readme(README="[Web](README.md)")
        self.assertEqual(self.codes(), ["README_NOT_LISTED"])
        self.set_readme(README=f"[Mobile]({MOBILE}/blob/HEAD/README.md)")
        self.assertEqual(self.codes(), ["README_NOT_LISTED"])

    def test_repo_not_given(self):
        self.assertEqual(self.codes(repos=[]), ["REPO_NOT_GIVEN"] * 2)
        self.set_readme(Assets="[s](docs/assets.md), [r](https://github.com/a/b)")
        self.assertEqual(self.codes(), ["REPO_NOT_GIVEN"])

    def test_home_url_and_other_urls(self):
        url = "https://github.com/Acme/Tidepool/blob/HEAD/docs/assets.md"
        self.set_readme(Assets=f"[s]({url}), [x](https://example.com), [y](#a)")
        self.assertEqual(self.codes(), [])

    def test_doc_missing(self):
        for target in (
            "docs/none.md",
            "docs/Assets.md",
            "docs",
            "../mobile/README.md",
        ):
            self.set_readme(Assets=f"[s]({target})")
            self.assertEqual(self.codes(), ["DOC_MISSING"], target)
        self.set_readme()
        (self.web / "docs/assets.md").unlink()
        self.assertEqual(self.codes(), ["DOC_MISSING"])

    def test_symlink_out_of_repository(self):
        self.write(self.tmp / "outside.md", "x\n")
        (self.web / "docs/out.md").symlink_to(self.tmp / "outside.md")
        self.git(self.web, "add", "docs/out.md")
        self.set_readme(Assets="[s](docs/out.md)")
        self.assertEqual(self.codes(), ["DOC_MISSING"])

    def test_linked_folder_inside_repository(self):
        (self.web / "more").symlink_to("docs")
        self.git(self.web, "add", "more")
        self.set_readme(Assets="[s](more/assets.md)")
        self.assertEqual(self.codes(), [])

    def test_doc_ignored_and_untracked(self):
        self.write(self.web / "docs/new.md", ASSETS)
        self.set_readme(Assets="[s](docs/new.md)")
        self.assertEqual(self.codes(), [])
        self.write(self.web / ".gitignore", "docs/new.md\ndocs/assets.md\n")
        self.assertEqual(self.codes(), ["DOC_IGNORED"])
        self.set_readme()
        self.assertEqual(self.codes(), [])

    def test_unicode_names(self):
        name = "docs/자산.md"
        self.write(self.web / unicodedata.normalize("NFD", name), ASSETS)
        self.git(self.web, "add", "-A")
        self.set_readme(Assets=f"[s]({unicodedata.normalize('NFC', name)})")
        self.assertEqual(self.codes(), [])

    def test_unverified_counted_once_per_file(self):
        mark = "**Unverified:** why"
        self.write(
            self.web / "docs/assets.md",
            f"{CHECKED}{mark} {mark}\n```\n{mark}\n```\n{ASSETS}",
        )
        self.set_readme(Operations="[o](docs/assets.md)")
        report = self.check()
        self.assertEqual((report["exit"], report["unverified"]), (0, 2))

    def test_text_output(self):
        self.set_readme(Assets="[s](docs/secret-cell.md)")
        result = self.run_cli("--home", self.web, "--repo", self.mobile)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            result.stdout,
            "error DOC_MISSING web:README.md:11 Assets: link 1 points to a "
            "missing file\n1 errors, 0 warnings, 0 unverified\n",
        )


class CannotRunTests(Base):
    def test_arguments(self):
        self.cannot_run()
        self.cannot_run("--home", self.web, "--today", "20261222")
        self.cannot_run("--home", self.web, "--today", "2026-02-30")
        secret = "https://x:" + "pw" * 8 + "@github.com/a/b"
        self.assertNotIn(secret, self.cannot_run("--home", self.web, secret))
        self.assertNotIn(secret, self.cannot_run("--home", secret))
        result = self.run_cli(
            "--home", self.web, "--repo", self.mobile, "--today", "2026-12-22"
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_readme_and_table(self):
        path = self.web / "README.md"
        for text in (
            "# x\n",
            "## App docs\n\n## Next\n\n| Role | Files |\n|---|---|\n",
            "```\n" + readme() + "```\n",
        ):
            path.write_text(text, encoding="utf-8")
            self.assertIn("App docs", self.cannot_run("--home", self.web))
        path.unlink()
        self.assertIn("README", self.cannot_run("--home", self.web))

    def test_not_utf8(self):
        (self.web / "docs/assets.md").write_bytes(b"hidden-text \xff\n")
        error = self.cannot_run("--home", self.web, "--repo", self.mobile)
        self.assertIn("docs/assets.md", error)
        self.assertNotIn("hidden-text", error)

    def test_repositories(self):
        self.cannot_run("--home", self.web / "docs")
        self.cannot_run("--home", self.tmp)
        self.cannot_run("--home", self.web, "--repo", self.web)
        self.cannot_run(
            "--home", self.web, "--repo", self.mobile, "--repo", self.mobile
        )
        copy = self.repo("copy", "git@github.com:ACME/Tidepool-Mobile", {})
        self.cannot_run("--home", self.web, "--repo", self.mobile, "--repo", copy)

    def test_repo_needs_github_origin_and_url_is_not_printed(self):
        token = "tok" + "en" * 8
        for name, origin in (
            ("none", None),
            ("other", f"https://u:{token}@gitlab.invalid/a/b.git"),
        ):
            root = self.repo(name, origin, {})
            error = self.cannot_run("--home", self.web, "--repo", root)
            self.assertNotIn(token, error)
            self.assertNotIn("gitlab", error)

    def test_home_without_origin(self):
        self.git(self.web, "remote", "remove", "origin")
        self.assertEqual(self.codes(), [])


class CheckBase(Base):
    def setUp(self):
        super().setUp()
        self.d = docs_check
        for path in ("app.json", "src/lib/a.py"):
            self.write(self.web / path, "{}\n")
        self.git(self.web, "add", "-A")

    def repos(self):
        if self.loaded is None:
            home = self.d.load_repo(self.web, home=True)
            mobile = self.d.load_repo(self.mobile)
            self.loaded = {home.slug: home, mobile.slug: mobile}
        return self.loaded

    def doc(self, role="Assets", path="docs/assets.md", primary=True):
        return self.d.RoleFile(
            role, self.repos()["acme/tidepool"], path, primary
        )

    def brief(self, findings):
        return [(f.line, f.level, f.code) for f in findings]


class LinkTests(CheckBase):
    def links(self, target, role_paths=()):
        found = self.d.check_links(
            self.doc(), f"x\n[y]({target})\n", self.repos(), set(role_paths)
        )
        for finding in found:
            self.assertEqual((finding.line, finding.level), (2, "error"))
            self.assertNotIn(target, finding.message)
        return [f.code for f in found]

    def test_good_links(self):
        for target in (
            "release.md",
            "/app.json",
            "../src",
            "../src/lib/",
            "..",
            "#top",
            "https://example.com/none",
            "mailto:a@b.invalid",
            "https://github.com/a/b/blob/HEAD/none.md",
            f"{MOBILE}/blob/HEAD/docs/shipping.md#x",
        ):
            self.assertEqual(self.links(target), [], target)

    def test_percent_encoding(self):
        self.write(self.web / "docs/a b.md", "x\n")
        self.git(self.web, "add", "-A")
        self.assertEqual(self.links("a%20b.md"), [])
        self.assertEqual(self.links("a%20c.md"), ["LINK_UNTRACKED"])

    def test_untracked(self):
        self.write(self.web / "docs/new/n.md", "x\n")
        for target in (
            "new/n.md",
            "new",
            "none.md",
            "Release.md",
            f"{MOBILE}/blob/HEAD/none.md",
        ):
            self.assertEqual(self.links(target), ["LINK_UNTRACKED"], target)

    def test_uncommitted_role_file(self):
        self.write(self.web / "docs/new.md", "x\n")
        key = (str(self.web), "docs/new.md")
        self.assertEqual(self.links("new.md", [key]), [])

    def test_outside(self):
        for target in ("../../mobile/README.md", "../.."):
            self.assertEqual(self.links(target), ["LINK_OUTSIDE"], target)
        self.write(self.tmp / "outside.md", "x\n")
        (self.web / "docs/out.md").symlink_to(self.tmp / "outside.md")
        self.git(self.web, "add", "-A")
        self.assertEqual(self.links("out.md"), ["LINK_OUTSIDE"])

    def test_code_is_not_checked(self):
        text = "`[a](none.md)` and `none.md`\n```\n[a](none.md)\n```\n"
        self.assertEqual(
            self.d.check_links(self.doc(), text, self.repos(), set()), []
        )


class LedgerTests(CheckBase):
    def ledger(self, *rows, text=None):
        text = HEADER + "".join(rows) if text is None else text
        found = self.d.check_ledger(self.doc(), text, self.repos(), TODAY)
        return [(f.level, f.code) for f in found]

    def assert_codes(self, code, *rows):
        for one in rows:
            self.assertEqual(self.ledger(one), [("error", code)], one)

    def assert_clean(self, *rows):
        for one in rows:
            self.assertEqual(self.ledger(one), [], one)

    def test_missing_table(self):
        for text in ("x\n", "```\n" + HEADER + "```\n", "| Item |\n|---|\n"):
            self.assertEqual(
                self.ledger(text=text), [("error", "LEDGER_MISSING")], text
            )

    def test_headers(self):
        korean = (
            "| 항목 | 값 | 소유·보관 | 갱신일 | 출처 | 확인일 |\n|-|-|-|-|-|-|\n"
        )
        self.assertEqual(self.ledger(text=korean + row()), [])
        shuffled = (
            "| CHECKED | source | Renews | held BY | value | Item |\n"
            "|-|-|-|-|-|-|\n"
        )
        self.assertEqual(
            self.ledger(text=shuffled + f"| {day(0)} | owner | - | h | v | i |\n"),
            [],
        )

    def test_every_table_and_line_numbers(self):
        text = HEADER + row() + "\n" + HEADER + row(source="x")
        found = self.d.check_ledger(self.doc(), text, self.repos(), TODAY)
        self.assertEqual(self.brief(found), [(7, "error", "LEDGER_SOURCE")])

    def test_sources(self):
        self.assert_clean(
            row(source="repo: `app.json`"),
            row(source="repo: `app.json:12`, `src/lib/a.py`"),
            row(source="repo: [app.json](../app.json)"),
            row(source=f"repo: [`d`]({MOBILE}/blob/HEAD/docs/shipping.md)"),
            row(source="ran: `make x` (exit 0, abc1234)"),
            row(source="ran: ``echo `a` `` (exit 0, " + "a" * 40 + ")"),
            row(source="owner"),
            row(source="console: Play Console"),
        )
        self.assert_codes(
            "LEDGER_SOURCE",
            row(source="-"),
            row(source=""),
            row(source="EAS"),
            row(source="repo: app.json"),
            row(source="repo: `app.json`,"),
            row(source="repo: [x](https://example.com/a)"),
            row(source="ran: `make x`"),
            row(source="ran: `make x` (exit 1, abc1234)"),
            row(source="ran: `make x` (exit 0, abc123)"),
            row(source="ran: make x (exit 0, abc1234)"),
            row(source="console:"),
        )
        # A short row is missing both Source and Checked.
        self.assertEqual(
            self.ledger("| i | v | h | - |\n"), [("error", "LEDGER_SOURCE")] * 2
        )

    def test_source_untracked(self):
        self.write(self.web / "new.json", "{}\n")
        for source in (
            "repo: `new.json`",
            "repo: `none.json`",
            "repo: `src`",
            "repo: `../mobile/README.md`",
            "repo: `app.json`, `none.json`",
            "repo: [n](../new.json)",
            "repo: [n](https://github.com/a/b/blob/HEAD/app.json)",
        ):
            self.assert_codes("SOURCE_UNTRACKED", row(source=source))

    def test_checked_and_renews_values(self):
        self.assert_clean(row(renews="unknown"), row(renews="모름"), row())
        self.assert_codes(
            "LEDGER_SOURCE",
            row(checked="-"),
            row(checked=""),
            row(checked="yesterday"),
        )
        self.assert_codes(
            "DATE_INVALID",
            row(checked="2026-02-30"),
            row(checked=day(1)),
            row(renews="soon"),
            row(renews=""),
            row(renews="2027-13-01"),
            row(renews="2027-1-01"),
        )
        self.assert_clean(row(checked=day(0)), row(checked=day(-1)))

    def test_stale(self):
        for source, limit in (
            ("ran: `x` (exit 0, abc1234)", 90),
            ("owner", 180),
            ("console: Play", 180),
        ):
            self.assert_clean(row(source=source, checked=day(-limit)))
            self.assert_codes("STALE", row(source=source, checked=day(-limit - 1)))
        self.assert_clean(row(source="repo: `app.json`", checked=day(-999)))

    def test_renewal(self):
        self.assert_codes("RENEWAL_PAST", row(renews=day(-1)))
        for offset in (0, 60):
            self.assertEqual(
                self.ledger(row(renews=day(offset))),
                [("warning", "RENEWAL_SOON")],
            )
        self.assert_clean(row(renews=day(61)))
        self.assertEqual(
            self.ledger(row(renews=day(-1), value="**Unverified:** why")),
            [("warning", "RENEWAL_PAST")],
        )

    def test_unverified_rows(self):
        mark = "**Unverified:** why"
        self.assert_clean(
            row(source="-", checked="-", value=mark),
            row(source=mark, checked=day(-999), renews=mark),
            row(source="repo: `none`", checked=mark),
            row(renews=f"{day(61)}. {mark}"),
        )
        self.assert_codes(
            "DATE_INVALID",
            row(value=mark, checked=day(1)),
            row(value=mark, checked="2026-02-30"),
            row(value=mark, checked="later"),
            row(value=mark, renews="2026-02-30"),
        )
        for value in ("**Unverified:**", "`**Unverified:** why`"):
            self.assert_codes("LEDGER_SOURCE", row(source="-", value=value))

    def test_messages_hide_cells(self):
        text = HEADER + row(
            renews="private-r", source="private-s", checked="private-c"
        )
        found = self.d.check_ledger(self.doc(), text, self.repos(), TODAY)
        self.assertEqual(len(found), 3)
        self.assertNotIn("private", " ".join(f.message for f in found))


class MarkerTests(CheckBase):
    def markers(self, text, role="Operations", primary=True):
        doc = self.doc(role, "docs/runbook.md", primary)
        return self.brief(self.d.check_markers(doc, text, TODAY))

    def codes_of(self, text, **kwargs):
        return [code for _, _, code in self.markers(text, **kwargs)]

    def test_format(self):
        for line in (
            f"Last checked: {day(0)}, commit `abc1234`",
            "Last run: never recorded",
            f"Last run: {day(0)}",
            f"Last run: {day(-999)}, by hand",
            "**Unverified:** why",
            "**Unverified:** `x`",
            "| **Unverified:** why | b |",
            "Write `**Unverified:**` after it.",
            "This number is unverified, so check it: now.",
        ):
            self.assertEqual(
                self.codes_of(CHECKED + line + "\n"), [], line
            )
        for line in (
            f"Last checked: {day(0)}",
            f"last checked: {day(0)}, commit `abc1234`",
            f"Last checked: {day(0)}, commit abc1234",
            f"Last checked: {day(0)}, commit `abc12`",
            "Last checked: never recorded",
            "Last run: yesterday",
            f"Last run: {day(0)} by hand",
            "Last run:",
            "**Backups. Unverified:** why",
            "Unverified: why",
            "**Unverified:**",
            "**Unverified:** -",
        ):
            self.assertEqual(
                self.markers(CHECKED + line + "\n"),
                [(2, "error", "MARKER_FORMAT")],
                line,
            )

    def test_reason_must_be_in_the_same_cell(self):
        table = CHECKED + "\n| a | b |\n|---|---|\n| {} | {} |\n"
        self.assertEqual(
            self.markers(table.format("**Unverified:**", "reason")),
            [(5, "error", "MARKER_FORMAT")],
        )
        self.assertEqual(
            self.markers(table.format("**Unverified:** why", "b")), []
        )

    def test_dates(self):
        for text in (
            f"Last checked: {day(1)}, commit `abc1234`",
            "Last checked: 2026-02-30, commit `abc1234`",
            CHECKED + f"Last run: {day(1)}",
            CHECKED + "Last run: 2026-02-30, x",
        ):
            self.assertEqual(self.codes_of(text), ["DATE_INVALID"], text)

    def test_stale(self):
        line = "Last checked: {}, commit `abc1234`\n"
        self.assertEqual(self.markers(line.format(day(-90))), [])
        self.assertEqual(
            self.markers(line.format(day(-91))), [(1, "warning", "DOC_STALE")]
        )

    def test_checked_missing(self):
        for role in ("Architecture", "Operations", "Release"):
            self.assertEqual(
                self.markers("x\n", role=role),
                [(1, "warning", "CHECKED_MISSING")],
            )
            self.assertEqual(self.markers("x\n", role=role, primary=False), [])
        for role in ("README", "Assets"):
            self.assertEqual(self.markers("x\n", role=role), [])
        self.assertEqual(
            self.codes_of("```\n" + CHECKED + "```\n"), ["CHECKED_MISSING"]
        )

    def test_other_files_get_only_format_and_date(self):
        old = f"Last checked: {day(-999)}, commit `abc1234`\n## Deploy\n"
        for kwargs in ({"primary": False}, {"role": "Assets"}):
            self.assertEqual(self.codes_of(old, **kwargs), [])

    def test_run_missing(self):
        for title in (
            "Deploy",
            "Web deployment",
            "ROLLBACK",
            "Roll back the API",
            "Restore history",
            "배포 방법",
            "롤백",
            "되돌리기",
            "DB 복원하기",
            "복구",
            "deploy를 하기",
        ):
            text = f"{CHECKED}## {title}\ntext\n## Other\nLast run: never recorded\n"
            self.assertEqual(
                self.markers(text), [(2, "warning", "RUN_MISSING")], title
            )
            self.assertEqual(
                self.markers(CHECKED + f"## {title}\n### Sub\nLast run: never recorded\n"),
                [],
                title,
            )
        for title in ("Redeploy", "Restored", "Logs"):
            self.assertEqual(self.markers(f"{CHECKED}## {title}\n"), [], title)
        for kwargs in ({"role": "Architecture"}, {"primary": False}):
            self.assertEqual(self.codes_of(CHECKED + "## Deploy\n", **kwargs), [])

    def test_run_missing_subsections(self):
        text = (
            f"{CHECKED}## Deploy\n### Deploy web\nLast run: never recorded\n"
            "### Deploy API\n```\nLast run: never recorded\n```\n"
        )
        self.assertEqual(self.markers(text), [(5, "warning", "RUN_MISSING")])


class ReferenceTests(CheckBase):
    def blocks(self, name):
        text = (ROOT / "skills/app-closeout/references" / name).read_text("utf-8")
        return text, re.findall(r"^```md\n(.*?)^```", text, re.M | re.S)

    def test_ledger_examples(self):
        text, blocks = self.blocks("ledger.md")
        today = date(2026, 1, 20)
        (table,) = blocks
        found = self.d.check_ledger(self.doc(), table, self.repos(), today)
        self.assertEqual([f.code for f in found], ["RENEWAL_SOON"])
        for part in (table, text):
            self.assertEqual(
                self.d.check_markers(self.doc(), part, today), []
            )

    def test_marker_examples(self):
        text, blocks = self.blocks("roles.md")
        today = date(2026, 1, 20)
        (markers,) = [b for b in blocks if "Last checked" in b]
        doc = self.doc("Operations", "docs/runbook.md")
        self.assertEqual(self.d.check_markers(doc, markers, today), [])
        self.assertEqual(
            self.d.check_markers(self.doc(), text, today), []
        )


class MainChecksTests(Base):
    def test_checks_run_once_per_file(self):
        self.write(
            self.web / "docs/runbook.md",
            "[x](none.md)\n**Unverified:**\n## Deploy\n",
        )
        rows = dict(Architecture="[a](docs/runbook.md)")
        rows["Release"] = "[r](docs/runbook.md)"
        self.write(self.web / "README.md", readme(**rows))
        report = self.check()
        self.assertEqual(
            sorted(f["code"] for f in report["findings"]),
            ["CHECKED_MISSING", "LINK_UNTRACKED", "MARKER_FORMAT", "RUN_MISSING"],
        )
        self.assertEqual((report["errors"], report["warnings"]), (2, 2))

    def test_shared_assets_file(self):
        self.write(self.web / "README.md", readme(Operations="[o](docs/assets.md)"))
        self.assertEqual(self.codes(), ["CHECKED_MISSING"])
        self.write(self.web / "docs/assets.md", CHECKED)
        self.assertEqual(self.codes(), ["LEDGER_MISSING"])

    def test_broken_table_link_reported_once(self):
        for target in ("docs/none.md", "../x.md"):
            self.write(self.web / "README.md", readme(Assets=f"[s]({target})"))
            self.assertEqual(self.codes(), ["DOC_MISSING"], target)
        self.write(self.web / "README.md", readme() + "\n[x](none.md)\n")
        self.assertEqual(self.codes(), ["LINK_UNTRACKED"])

    def test_today_defaults_to_now(self):
        self.write(self.web / "docs/runbook.md", CHECKED.replace("2026-12-20", "9999-01-01"))
        result = self.run_cli("--home", self.web, "--repo", self.mobile)
        self.assertIn("DATE_INVALID", result.stdout)


class PrivacyTests(CheckBase):
    def privacy(self, text, role="Assets"):
        found = self.d.check_privacy(self.doc(role), text)
        return [(f.line, f.level, f.code) for f in found]

    def assert_found(self, code, *values):
        for value in values:
            found = self.d.check_privacy(self.doc(), f"x\ny {value} z\n")
            self.assertEqual(self.brief(found), [(2, "error", code)], value)
            self.assertNotIn(value, found[0].message)

    def assert_allowed(self, *values):
        for value in values:
            self.assertEqual(self.privacy(f"y {value} z\n"), [], value)

    def test_email(self):
        at = "@"
        self.assert_found(
            "EMAIL",
            "jane.doe" + at + "acme.co",
            "jane+tag" + at + "mail.acme.io.",
            "<jane" + at + "acme.co>",
            "메일jane" + at + "acme.co로",
            "gitx" + at + "acme.co",
            "my-git" + at + "acme.co",
            "supports" + at + "acme.co",
            "a.support" + at + "acme.co",
            "jane" + at + "example.co",
            "jane" + at + "myexample.com",
            "jane" + at + "test.io",
        )
        roles = (
            "support privacy security legal hello contact info noreply "
            "Support NoReply git"
        ).split()
        self.assert_allowed(*(name + at + "acme.co" for name in roles))
        domains = (
            "example.com EXAMPLE.org example.net mail.example.com acme.example "
            "acme.test acme.invalid bot.iam.gserviceaccount.com"
        ).split()
        self.assert_allowed(*("jane" + at + domain for domain in domains))
        self.assert_allowed(
            "pkg@1.2.3",
            "pkg@^1.2.3",
            "pkg@1.2.3-beta.rc",
            "@scope/name",
            "@scope/name@2.0.0",
            "actions/checkout@v4",
            "icon@2x.png",
            "icon-60@3x.jpg",
        )

    def test_home_path(self):
        users, home = "/Us" + "ers/", "/ho" + "me/"
        windows = "C:" + "\\Us" + "ers\\"
        self.assert_found(
            "HOME_PATH",
            users + "jane",
            f"`{users}jane/app`",
            "file://" + users + "jane/a",
            "PATH=/bin:" + users + "jane/bin",
            home + "jdoe/x",
            windows + "Jane\\app",
            windows.replace("\\", "\\\\") + "Jane",
            windows.replace("\\", "/") + "Jane",
            users + "지은/app",
            users + "username2",
            home + "shared",
        )
        names = "you user username name me runner example You USER Runner".split()
        self.assert_allowed(*(users + name + "/a" for name in names))
        self.assert_allowed(*(home + name for name in names))
        self.assert_allowed(*(windows + name for name in names))
        self.assert_allowed(
            users + "<you>/a",
            users + "<your name>",
            users + "$USER",
            users + "Shared/a",
            users + "shared",
            users + "you.",
            "~/app",
            "https://acme.co" + home + "about",
            "docs" + home + "intro.md",
        )

    def test_phone(self):
        dash = "-".join
        self.assert_found(
            "PHONE",
            "+82 " + dash(("10", "1234", "5678")),
            "+82" + "1012345678",
            "+1 (212) " + dash(("555", "0123")),
            "+44 20 " + "7946 0958",
            "+1234" + "5678",
            "+12345678" + "9012345",
            dash(("010", "1234", "5678")),
            dash(("010", "1234", "5678")) + "로",
            "010 " + "1234 5678",
            "tel:" + dash(("011", "123", "4567")),
            dash(("02", "123", "4567")),
            dash(("031", "1234", "5678")),
            dash(("070", "1234", "5678")),
            dash(("212", "555", "0123")),
            "(212) " + dash(("555", "0123")),
            "1-" + dash(("212", "555", "0123")),
            ".".join(("212", "555", "0123")),
        )
        self.assert_allowed(
            "2026-12-22",
            "2026-12-22 10:00:00 +0900",
            "20261222",
            "22/12/2026",
            "v1.2.3",
            "1.2.0+20261222.1",
            "10.15.7.1234",
            "+1.2.3",
            "+1,234,567",
            "+1234567",
            "+1234567890123456",
            "bed8473",
            "0123456789abcdef0123456789abcdef01234567",
            "1234567890",
            "id6478123456",
            "App Store ID 6478123456",
            "192.168.100.200",
            "255.255.255.255:8080",
            "550e8400-e29b-41d4-a716-446655440000",
            "12345678-1234-1234-1234-123456789012",
            "00000000-0000-0010-1234-567800000000",
            "localhost:3000",
            "ports 3000-3005",
            "build 2026122201",
            "version 12 (345)",
            "01012345678901234",
            "-".join(("212", "555", "01234")),
            "-".join(("2026", "212", "555", "0123")),
        )

    def test_levels_code_blocks_and_one_per_line(self):
        value = "jane" + "@" + "acme.co"
        phone = "010-" + "1234-5678"
        text = f"```\n{value} {value} {phone} {phone}\n```\n`{value}`\n"
        self.assertEqual(
            sorted(self.privacy(text)),
            [(2, "error", "EMAIL"), (2, "error", "PHONE"), (4, "error", "EMAIL")],
        )
        for role in ("README", "Architecture", "Operations", "Release"):
            self.assertEqual(
                self.privacy(value, role), [(1, "warning", "EMAIL")], role
            )


class SecretTests(CheckBase):
    def stub(self, output="[]", status=0):
        self.log = self.tmp / "log.json"
        body = f"""import json, os, sys
config = sys.argv[sys.argv.index("--config") + 1]
with open({str(self.log)!r}, "w") as log:
    json.dump({{
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
        "files": os.listdir("."),
        "config": open(config).read(),
        "stdin": sys.stdin.buffer.read().decode("utf-8"),
        "env": [k for k in os.environ if k.startswith("GITLEAKS_")],
    }}, log)
print({output!r})
print("noise on stderr", file=sys.stderr)
sys.exit({status})
"""
        return self.program(self.tmp / "stub/gitleaks", body, sys.executable)

    def scan(self, gitleaks, text="text\n", role="Assets"):
        return self.d.scan_secrets(self.doc(role), text, gitleaks)

    def test_command(self):
        with mock.patch.dict(os.environ, {"GITLEAKS_CONFIG": "x"}):
            self.assertEqual(self.scan(self.stub(), "한글\nline\n"), [])
        seen = json.loads(self.log.read_text())
        config = seen["argv"][2]
        self.assertEqual(
            seen["argv"],
            [
                "stdin", "--config", config, "--redact=100",
                "--exit-code", "23", "--no-banner", "--no-color",
                "--log-level", "error", "--ignore-gitleaks-allow",
                "--report-format", "json", "--report-path", "-",
            ],
        )
        self.assertEqual(seen["config"], "[extend]\nuseDefault = true\n")
        self.assertEqual(seen["stdin"], "한글\nline\n")
        self.assertEqual((seen["files"], seen["env"]), ([], []))
        self.assertNotEqual(Path(seen["cwd"]), Path(config).parent)
        self.assertFalse(Path(seen["cwd"]).exists())
        self.assertFalse(Path(config).exists())

    def test_clean(self):
        for output in ("[]", "null"):
            self.assertEqual(self.scan(self.stub(output)), [], output)

    def test_findings(self):
        hidden = fake_token()
        items = [
            {"RuleID": "github-pat", "StartLine": 3, "Secret": hidden},
            {"RuleID": "other_rule", "StartLine": 3, "Match": hidden},
            {"RuleID": "bad rule " + hidden, "StartLine": 5},
        ]
        gitleaks = self.stub(json.dumps(items), 23)
        for role, level in (("Assets", "error"), ("README", "error")):
            found = self.scan(gitleaks, role=role)
            self.assertEqual(
                self.brief(found), [(3, level, "SECRET"), (5, level, "SECRET")]
            )
            self.assertIn("github-pat", found[0].message)
            self.assertNotIn("bad", found[1].message)
            self.assertNotIn(hidden, repr(found))

    def test_not_run(self):
        good = [{"RuleID": "r", "StartLine": 1}]
        for output, status in (
            ("[]", 1),
            ("[]", 23),
            ("null", 23),
            (json.dumps(good), 0),
            (json.dumps(good), 1),
            ("", 0),
            ("not json", 0),
            ("{}", 0),
            ("0", 0),
            ("{}", 23),
            ('["x"]', 23),
            ('[{"RuleID": "r"}]', 23),
            ('[{"StartLine": 1}]', 23),
        ):
            found = self.scan(self.stub(output, status))
            self.assertEqual(
                self.brief(found),
                [(1, "error", "GITLEAKS_NOT_RUN")],
                (output, status),
            )
            self.assertNotIn("noise", found[0].message)
        broken = self.program(self.tmp / "broken", "", "/no/such/shell")
        for gitleaks in (None, str(self.tmp / "absent"), broken):
            self.assertEqual(
                [f.code for f in self.scan(gitleaks)], ["GITLEAKS_NOT_RUN"]
            )

    def test_timeout(self):
        error = subprocess.TimeoutExpired("gitleaks", 60)
        doc = self.doc()
        with mock.patch.object(
            self.d.subprocess, "run", side_effect=error
        ) as run:
            found = self.d.scan_secrets(doc, "x", "gitleaks")
        self.assertEqual([f.code for f in found], ["GITLEAKS_NOT_RUN"])
        self.assertEqual(run.call_args.kwargs["timeout"], 60)


class MainScanTests(Base):
    NOT_RUN = ("web", "README.md", "error", "GITLEAKS_NOT_RUN")

    def found(self):
        return [
            (f["repo"], f["path"], f["level"], f["code"])
            for f in self.check()["findings"]
        ]

    def test_failure_is_reported_once(self):
        self.program(self.bin / "gitleaks", "/bin/cat >/dev/null\nexit 1\n")
        self.assertEqual(self.found(), [self.NOT_RUN])

    def test_missing_gitleaks(self):
        only_git = self.tmp / "only-git"
        self.program(only_git / "git", f'exec "{shutil.which("git")}" "$@"\n')
        self.path = str(only_git)
        self.assertEqual(self.found(), [self.NOT_RUN])

    def test_each_file_is_scanned_once(self):
        log = self.tmp / "count"
        self.program(
            self.bin / "gitleaks",
            f"/bin/cat >/dev/null\necho run >> '{log}'\necho '[]'\n",
        )
        self.write(
            self.web / "README.md", readme(Operations="[o](docs/release.md)")
        )
        self.check()
        # web: README, architecture, release, assets; mobile: README, shipping
        self.assertEqual(len(log.read_text().split()), 6)

    def test_privacy_levels_and_shared_file(self):
        value = "jane" + "@" + "acme.co"
        self.write(self.web / "docs/architecture.md", f"{CHECKED}{value}\n")
        self.write(self.web / "docs/assets.md", f"{CHECKED}{value}\n{ASSETS}")
        self.write(
            self.web / "README.md", readme(Operations="[o](docs/assets.md)")
        )
        report = self.check()
        self.assertEqual(
            [(f["path"], f["level"], f["code"]) for f in report["findings"]],
            [
                ("docs/architecture.md", "warning", "EMAIL"),
                ("docs/assets.md", "error", "EMAIL"),
            ],
        )
        self.assertNotIn(value, json.dumps(report))


class ReviewFindingTests(CheckBase):
    """One case that was wrong and one neighbour that stays clean, per item."""

    def set_readme(self, **changes):
        self.write(self.web / "README.md", readme(**changes))

    def links(self, text):
        found = self.d.check_links(self.doc(), text, self.repos(), set())
        return self.brief(found)

    def ledger(self, text):
        found = self.d.check_ledger(self.doc(), text, self.repos(), TODAY)
        return self.brief(found)

    def markers(self, text):
        doc = self.doc("Operations", "docs/runbook.md")
        return self.brief(self.d.check_markers(doc, text, TODAY))

    def privacy(self, value):
        found = self.d.check_privacy(self.doc(), value)
        return [f.code for f in found]

    def test_fence_on_a_list_line(self):
        for mark in ("- ", "1. ", "> ", "  * "):
            text = f"{mark}```sh\n  x\n  ```\n[a](none.md)\n"
            self.assertEqual(
                self.links(text), [(4, "error", "LINK_UNTRACKED")], mark
            )
        self.assertEqual(self.links("- ```sh\n  [a](none.md)\n  ```\n"), [])

    def test_ledger_headers(self):
        text = HEADER + row() + "\n| Item | Value | Held by |\n|-|-|-|\n"
        found = self.d.check_ledger(self.doc(), text, self.repos(), TODAY)
        self.assertEqual(self.brief(found), [(5, "error", "LEDGER_HEADERS")])
        self.assertIn("renews, source, checked", found[0].message)
        korean = HEADER + row() + "\n| 항목 | 값 | 확인일 |\n|-|-|-|\n"
        found = self.d.check_ledger(self.doc(), korean, self.repos(), TODAY)
        self.assertIn("소유·보관, 갱신일, 출처", found[0].message)
        other = HEADER + row() + "\n| Item | Value |\n|-|-|\n| a | b |\n"
        self.assertEqual(self.ledger(other), [])

    def test_stray_rows_and_empty_ledgers(self):
        self.assertEqual(
            self.ledger(HEADER + row() + "\n" + row()),
            [(5, "error", "LEDGER_ROW")],
        )
        self.assertEqual(self.ledger(HEADER), [(1, "error", "LEDGER_MISSING")])
        fenced = HEADER + row() + "\n```\n" + row() + "```\n"
        self.assertEqual(self.ledger(fenced), [])
        self.assertEqual(self.ledger(HEADER + "\n" + HEADER + row()), [])

    def test_release_not_needed(self):
        for cell in (
            "Not needed: deploys on push, no store or registry",
            "필요 없음: 푸시하면 배포",
        ):
            self.set_readme(Release=cell)
            self.assertEqual(self.codes(), [], cell)
        for changes in (
            {"Release": "Not needed:"},
            {"Release": "Not needed"},
            {"Operations": "Not needed: nothing runs"},
        ):
            self.set_readme(**changes)
            self.assertEqual(self.codes(), ["ROLE_MISSING"], changes)

    def test_parentheses_and_titles(self):
        self.write(self.web / "app/(tabs)/index.tsx", "x\n")
        self.git(self.web, "add", "-A")
        target = "../app/(tabs)/index.tsx"
        self.assertEqual(self.links(f"[i]({target})\n"), [])
        for source in (
            f"repo: [i]({target})",
            f'repo: [i]({target} "Tabs"), [a](../app.json "Config")',
        ):
            self.assertEqual(self.ledger(HEADER + row(source=source)), [], source)
        missing = "repo: [i](../app/(none)/index.tsx)"
        self.assertEqual(
            self.ledger(HEADER + row(source=missing)),
            [(3, "error", "SOURCE_UNTRACKED")],
        )

    def test_decorated_markers(self):
        for line in (
            "**Last run:** never recorded",
            "**Last run**: never recorded",
            "- Last run: never recorded",
            "> Last run: never recorded",
            "1. _Last run:_ never recorded",
        ):
            text = f"{CHECKED}## Deploy\n{line}\n"
            self.assertEqual(
                self.markers(text), [(3, "error", "MARKER_FORMAT")], line
            )
        self.assertEqual(
            self.markers("- **Last checked:** today\n"),
            [(1, "error", "MARKER_FORMAT")],
        )
        prose = "- `Last run` appears here.\n- The last run: none.\n"
        self.assertEqual(self.markers(CHECKED + prose), [])

    def test_last_run_note_is_documented(self):
        text = (ROOT / "skills/app-closeout/references/roles.md").read_text(
            "utf-8"
        )
        self.assertIn("`Last run: 2026-01-15, note`", text)
        self.assertEqual(
            self.markers(CHECKED + "Last run: 2026-01-15, note\n"), []
        )

    def test_ssh_aliases(self):
        for url in (
            "git@github.com-work:Acme/notes.git",
            "ssh://git@ssh.github.com:443/acme/notes",
        ):
            self.assertEqual(self.d.github_slug(url), "acme/notes", url)
        for url in (
            "git@gitlab.com-work:acme/notes.git",
            "git@github.com.evil.test:acme/notes",
            "git@github.com-a.evil.test:acme/notes",
            "ssh://git@ssh.github.com.evil.test/acme/notes",
        ):
            self.assertIsNone(self.d.github_slug(url), url)
        operations = (
            ROOT / "skills/app-closeout/references/operations.md"
        ).read_text("utf-8")
        self.assertIn("2 means it could not run.", operations)
        self.assertIn("`--repo` need a GitHub origin.", operations)

    def test_unseparated_mobile(self):
        for value in ("010" + "12345678", "011" + "1234567"):
            self.assertEqual(self.privacy(value), ["PHONE"], value)
        for value in ("010" + "123456789012", "99" + "01012345678"):
            self.assertEqual(self.privacy(value), [], value)

    def test_reference_definitions(self):
        for line in ("[y]: none.md", '[y]: <none.md> "Title"'):
            self.assertEqual(
                self.links(line + "\n"), [(1, "error", "LINK_UNTRACKED")], line
            )
        for line in (
            "[y]: release.md",
            "[y]: https://example.com/a",
            "[^1]: note",
            "[TODO]: fill this in",
        ):
            self.assertEqual(self.links(line + "\n"), [], line)

    def test_decorated_role_labels(self):
        text = readme()
        for old, new in (
            ("README", "[README](#readme)"),
            ("Architecture", "Architecture (구조)"),
            ("Operations", "1. Operations"),
            ("Release", "**2. Release** (출시)"),
        ):
            text = text.replace(f"| {old} |", f"| {new} |")
        self.write(self.web / "README.md", text)
        self.assertEqual(self.codes(), [])
        self.write(
            self.web / "README.md",
            readme().replace("| Operations |", "| Operations notes |"),
        )
        self.assertEqual(self.codes(), ["ROLE_MISSING"])

    def test_more_placeholders(self):
        at, users = "@", "/Us" + "ers/"
        for value in (
            "jane" + at + "yourdomain.com",
            "jane" + at + "your-domain.com",
            "jane" + at + "mail.domain.com",
            *(users + name for name in ("settings", "node", "app", "about")),
        ):
            self.assertEqual(self.privacy(value), [], value)
        self.assertEqual(self.privacy("jane" + at + "mydomain.com"), ["EMAIL"])
        self.assertEqual(self.privacy(users + "appleby"), ["HOME_PATH"])

    def test_more_procedure_words(self):
        for title in (
            "Deploying",
            "Deployments",
            "Deploys",
            "Rollbacks",
            "Rolling back",
            "Restoring",
            "Restores",
        ):
            self.assertEqual(
                self.markers(f"{CHECKED}## {title}\n"),
                [(2, "warning", "RUN_MISSING")],
                title,
            )
        for title in ("Deployer", "Rolling", "Restorative"):
            self.assertEqual(self.markers(f"{CHECKED}## {title}\n"), [], title)

    def test_readme_row_needs_a_readme(self):
        mobile = f"[Mobile]({MOBILE}/blob/HEAD/README.md)"
        self.set_readme(README=f"[Web](docs/assets.md), {mobile}")
        self.assertEqual(self.codes(), ["README_NOT_LISTED"])
        self.write(self.web / "docs/Readme-web.md", "x\n")
        self.git(self.web, "add", "-A")
        self.set_readme(README=f"[Web](docs/Readme-web.md), {mobile}")
        self.assertEqual(self.codes(), [])

    def test_scanning_stops_after_a_failure(self):
        log = self.tmp / "count"
        self.program(
            self.bin / "gitleaks",
            f"/bin/cat >/dev/null\necho run >> '{log}'\nexit 1\n",
        )
        self.assertEqual(self.codes(), ["GITLEAKS_NOT_RUN"])
        self.assertEqual(len(log.read_text().split()), 1)


ENGLISH = """# Tidepool project record

## At a glance

- **What:** a tide table for swimmers
- **State:** Paused. Last work 2026-01-15

## Resume

### First to-dos

1. Finish the sync in `src/sync.js`. Done when: its test passes

## Features

| Feature | State | Where | Evidence |
|---|---|---|---|
| Sign in | Works | `src/auth.js` | `test/auth.test.js` |
| Widgets | Not started | - | - |

## History

| When | What happened | Evidence |
|---|---|---|
| 2025-10 | First release | Not recorded |

### Decision: SQLite

- **Why:** Not recorded
- **Evidence:** `HASH`

## Where to look

- Base commit: `HASH`
"""
KOREAN = """# 물때 프로젝트 기록

## 한눈에

- **상태:** 종료. 마지막 작업 2026-01-15

## 다시 시작하기

**먼저 할 일**

없음

## 기능 상태

| 기능 | 상태 | 위치 | 근거 |
|---|---|---|---|
| 로그인 | 됨 | `src/auth.js` | `HASH` |
| 동기화 | 하다 멈춤 | `src/sync.js` | 기록 없음 |

## 지나온 과정

| 언제 | 일 | 근거 |
|---|---|---|
| 2025-10 | 첫 출시 | 태그 `v1.0.0` |

### 문제： 동기화 실패

- **근거：** 기록 없음

## 찾아보기

- **기준 커밋：** `HASH`
"""


NEW = """### Key decisions

**1. We sell a web service instead of a tool people install**

Two or three plain sentences.

Evidence: #12, `HASH`

### Hard problems

**1. The first real check stopped right after sign-in**

Sentences.

Evidence: #30
"""


class ReportTests(Base):
    PATH = "docs/project-report.md"

    def setUp(self):
        super().setUp()
        self.head = self.commit(self.web)

    def commit(self, repo):
        self.git(
            repo, "-c", "user.name=t", "-c", "user.email=t@example.test",
            "commit", "-q", "--allow-empty", "-m", "x",
        )
        return subprocess.run(
            ["git", "-C", repo, "rev-parse", "--short=10", "HEAD"],
            env=ENV, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def report(self, text=ENGLISH, *, home=None, repos=()):
        home = home or self.web
        self.write(home / self.PATH, text.replace("HASH", self.head))
        args = ["--home", home, "--report", self.PATH, "--json"]
        for repo in repos:
            args += ["--repo", repo]
        result = self.run_cli(*args)
        self.assertIn(result.returncode, (0, 1), result.stderr)
        return json.loads(result.stdout)["findings"]

    def found(self, old="", new="", **kwargs):
        self.assertIn(old, ENGLISH)
        text = ENGLISH.replace(old, new, 1) if old else ENGLISH + new
        return [(f["level"], f["code"]) for f in self.report(text, **kwargs)]

    def test_examples_pass_without_app_docs(self):
        (self.web / "README.md").unlink()
        self.assertEqual(self.report(ENGLISH), [])
        self.assertEqual(self.report(KOREAN), [])

    def test_template_in_reference_passes(self):
        text = (ROOT / "skills/app-closeout/references/report.md").read_text(
            "utf-8"
        )
        (template,) = re.findall(r"^```md\n(.*?)^```", text, re.M | re.S)
        self.assertIn("1a2b3c4", template)
        self.assertEqual(self.report(template.replace("1a2b3c4", "HASH")), [])

    def test_section(self):
        for old, new in (
            ("## Features", "## Functions"),
            ("## Where to look", "## Resume\n\n## Where to look"),
        ):
            self.assertIn(("error", "REPORT_SECTION"), self.found(old, new), new)
        head, rest = ENGLISH.split("## Resume")
        resume, rest = rest.split("## Features")
        swapped = f"## Resume{resume}" + head + "## Features" + rest
        self.assertEqual(
            [f["code"] for f in self.report(swapped)], ["REPORT_SECTION"]
        )

    def test_resume_todo(self):
        item = "1. Finish the sync in `src/sync.js`. Done when: its test passes"
        error = [("error", "RESUME_TODO")]
        self.assertEqual(self.found(item, "None"), error)
        self.assertEqual(self.found("### First to-dos", "### Later"), error)
        self.assertEqual(
            self.found(item, "1. a\n2. b\n3. c\n4. d"),
            [("warning", "RESUME_TODO")],
        )
        self.assertEqual(self.found(item, "1. a\n   1. b\n2. c\n3. d"), [])
        done = ENGLISH.replace("Paused.", "Shut down.").replace(item, "- None")
        self.assertEqual(self.report(done), [])

    def test_evidence(self):
        error = [("error", "REPORT_EVIDENCE")]
        for old, new in (
            ("`test/auth.test.js` |", " |"),
            ("First release | Not recorded", "First release | -"),
            ("- **Evidence:** `HASH`", "- **Evidence:**"),
        ):
            self.assertEqual(self.found(old, new), error, new)

    def test_feature_state(self):
        self.assertEqual(
            self.found("| Works |", "| Done |"), [("error", "FEATURE_STATE")]
        )
        self.assertEqual(self.found("| Works |", "| **Code only** |"), [])

    def test_base_commit(self):
        error = [("error", "RESUME_BASE")]
        line = "- Base commit: `HASH`"
        self.assertEqual(self.found(line, "- Code"), error)
        self.assertEqual(self.found(line, "- Base commit: `0000000`"), error)
        self.assertEqual(
            self.found(line, line + "\n- Base commit (other): `abc1234`"),
            [("warning", "RESUME_BASE")],
        )

    def test_several_repositories(self):
        other = self.commit(self.mobile)
        line = "- Base commit: `HASH`"
        named = f"{line}\n- Base commit (tidepool-mobile): `{other}`"
        repos = [self.mobile]
        self.assertEqual(self.found(line, named, repos=repos), [])
        wrong = f"{line}\n- Base commit (mobile): `0000000`"
        self.assertEqual(
            self.found(line, wrong, repos=repos), [("error", "RESUME_BASE")]
        )

    def test_repository_without_github_origin(self):
        other = self.repo("notes-api", None, {"a": "1\n"})
        head = self.commit(other)
        line = "- Base commit: `HASH`"
        named = f"{line}\n- Base commit (notes-api): `{head}`\n- See `{head}`"
        self.assertEqual(self.found(line, named, repos=[other]), [])
        wrong = f"{line}\n- Base commit (notes-api): `0000000`"
        self.assertEqual(
            self.found(line, wrong, repos=[other]), [("error", "RESUME_BASE")]
        )
        # Only a project record may name one.
        self.cannot_run("--home", self.web, "--repo", other)

    def test_unknown_hash_with_a_repository_not_given(self):
        line = "- Base commit: `HASH`"
        named = f"{line}\n- Base commit (other): `abc1234`\n- See `abc1235`"
        self.assertEqual(
            self.found(line, named),
            [("warning", "RESUME_BASE"), ("warning", "REF_UNKNOWN")],
        )

    def test_no_program_of_a_repository_runs(self):
        mark = self.tmp / "ran"
        script = self.tmp / "monitor.sh"
        script.write_text(f"#!/bin/sh\necho ran >> '{mark}'\n")
        script.chmod(0o755)
        self.git(self.web, "config", "core.fsmonitor", str(script))
        self.assertEqual(self.found(), [])
        self.assertFalse(mark.exists())

    def test_shallow_clone(self):
        old = self.head
        self.head = self.commit(self.web)
        clone = self.tmp / "shallow"
        subprocess.run(
            ["git", "clone", "-q", "--depth", "1", self.web.as_uri(), clone],
            env=ENV, check=True, capture_output=True,
        )
        line = "- Base commit: `HASH`"
        self.assertEqual(self.found(home=clone), [])
        found = self.report(
            ENGLISH.replace(line, f"- Base commit: `{old}`"), home=clone
        )
        self.assertEqual(
            [(f["level"], f["code"]) for f in found],
            [("warning", "RESUME_BASE")],
        )
        self.assertIn("shallow", found[0]["message"])

    def test_ref_unknown(self):
        self.assertEqual(
            self.found(new="See `abc1234`.\n"), [("error", "REF_UNKNOWN")]
        )
        url = "https://github.com/acme/other/blob/HEAD/a.md"
        fine = f"`1234567` `abcdefg` `HASH`\n```\n`abc1234`\n```\n[o]({url}) `abc1234`\n"
        self.assertEqual(self.found(new=fine), [])

    def test_long(self):
        warning = [("warning", "REPORT_LONG")]
        self.assertEqual(self.found(new="가" * 6100 + "\n"), warning)
        self.assertEqual(self.found(new="```\n" + "a" * 12100 + "\n```\n"), [])
        row = "| 2025-10 | First release | Not recorded |\n"
        self.assertEqual(self.found(row, row * 11), warning)
        for kind, limit in (("Decision", 2), ("Problem", 3)):
            item = f"### {kind}: x\n\nEvidence: #1\n\n"
            end = "## Where to look"
            self.assertEqual(self.found(end, item * limit + end), [], kind)
            self.assertEqual(
                self.found(end, item * (limit + 1) + end),
                warning,
                kind,
            )

    def layout(self, body):
        old = ENGLISH[ENGLISH.index("### Decision") : ENGLISH.index("## Where")]
        return self.report(ENGLISH.replace(old, body + "\n"))

    def lines(self, findings):
        return [(f["level"], f["code"], f["line"]) for f in findings]

    def line_of(self, body, part):
        start = ENGLISH[: ENGLISH.index("### Decision")].count("\n")
        return start + body[: body.index(part)].count("\n") + 1

    def test_numbered_items(self):
        self.assertEqual(self.layout(NEW), [])
        korean = (
            "### 중요한 결정\n\n**1. 웹 서비스로 판다**\n\n문장.\n\n"
            "- **근거：** 기록 없음\n\n"
            "### 막혔던 문제\n\n#### 1. 로그인 뒤 멈춤\n\n근거: #30\n"
        )
        old = KOREAN[KOREAN.index("### 문제") : KOREAN.index("## 찾아보기")]
        self.assertEqual(self.report(KOREAN.replace(old, korean + "\n")), [])

    def test_numbered_item_without_evidence(self):
        for old, new in (
            ("Evidence: #30", ""),
            ("Evidence: #30", "Evidence:"),
            ("Evidence: #30", "**Results:** one release\n\nEvidence: #30"),
            ("Evidence: #30", "```\nEvidence: #30\n```"),
        ):
            body = NEW.replace(old, new)
            line = self.line_of(body, "**1. The first real")
            self.assertEqual(
                self.lines(self.layout(body)),
                [("error", "REPORT_EVIDENCE", line)],
                new,
            )
        # The next item's evidence does not count.
        body = NEW.replace("Evidence: #12, `HASH`", "**2. Other**\n\nEvidence: #2")
        line = self.line_of(body, "**1. We sell")
        self.assertEqual(
            self.lines(self.layout(body)), [("error", "REPORT_EVIDENCE", line)]
        )

    def test_empty_item_section(self):
        body = NEW + "\n### Hard problems\n\nNone.\n"
        line = self.line_of(body, "### Hard problems\n\nNone")
        self.assertEqual(
            self.lines(self.layout(body)), [("error", "REPORT_EVIDENCE", line)]
        )

    def test_numbered_items_limit_and_fences(self):
        item = "**2. More**\n\nEvidence: #2\n\n"
        head = "### Hard problems"
        three = NEW.replace(head, item * 2 + head)
        self.assertEqual(self.layout(three), [])
        four = NEW.replace(head, item * 3 + head)
        warning = [("warning", "REPORT_LONG", 1)]
        self.assertEqual(self.lines(self.layout(four)), warning)
        mixed = three + "\n### Decision: x\n\nEvidence: #1\n"
        self.assertEqual(self.lines(self.layout(mixed)), warning)
        fenced = three + "\n```md\n### Hard problems\n\n" + item + "**9. x**\n```\n"
        self.assertEqual(self.layout(fenced), [])

    def test_shared_checks(self):
        self.assertEqual(
            self.found(new="[x](none.md) someone@corp.io\nLast run: soon\n"),
            [("error", "EMAIL"), ("error", "LINK_UNTRACKED")],
        )

    def test_cannot_run(self):
        self.write(self.web / ".gitignore", "secret.md\n")
        self.write(self.web / "secret.md", ENGLISH)
        self.write(self.tmp / "out.md", ENGLISH)
        for path in ("docs/none.md", "../out.md", self.tmp / "out.md", "secret.md"):
            self.cannot_run("--home", self.web, "--report", path)

    def test_app_docs_report_row(self):
        for label in ("Report", "리포트", "기록"):
            text = readme(**{label: f"[r]({self.PATH})"})
            self.write(self.web / "README.md", text)
            self.write(self.web / self.PATH, ENGLISH.replace("HASH", self.head))
            self.assertEqual(self.codes(), [], label)
        self.write(self.web / self.PATH, "Last checked: soon\n")
        codes = self.codes()
        self.assertIn("REPORT_SECTION", codes)
        self.assertNotIn("MARKER_FORMAT", codes)


class SubprocessTests(Base):
    """The script as a program: exit codes, streams, encoding, installed copy."""

    def process(self, *args, script=SCRIPT, **env):
        return subprocess.run(
            [sys.executable, "-B", script, *map(str, args)],
            env=dict(ENV, PATH=self.path, **env),
            capture_output=True,
        )

    def test_exit_codes_and_streams(self):
        args = ("--home", self.web, "--repo", self.mobile)
        clean = self.process(*args)
        self.assertEqual(
            (clean.returncode, clean.stdout, clean.stderr),
            (0, b"0 errors, 0 warnings, 0 unverified\n", b""),
        )
        broken = self.process("--home", self.web)
        self.assertEqual((broken.returncode, broken.stderr), (1, b""))
        self.assertIn(b"error REPO_NOT_GIVEN web:README.md:", broken.stdout)
        for bad in (("--home", self.tmp), ()):
            stopped = self.process(*bad)
            self.assertEqual((stopped.returncode, stopped.stdout), (2, b""))
            self.assertNotIn(b"Traceback", stopped.stderr)

    def test_encoding(self):
        self.write(self.web / "docs/자산.md", ASSETS + "[x](none.md)\n")
        self.write(self.web / "README.md", readme(Assets="[s](docs/자산.md)"))
        args = ("--home", self.web, "--repo", self.mobile)
        for encoding, name in (("ascii", r"\uc790\uc0b0"), ("utf-8", "자산")):
            done = self.process(*args, PYTHONIOENCODING=encoding)
            self.assertEqual((done.returncode, done.stderr), (1, b""))
            self.assertIn(f"web:docs/{name}.md:4 ".encode(), done.stdout)

    def test_installed_copy(self):
        home = self.tmp / "home"
        home.mkdir()
        env = dict(ENV, HOME=str(home))
        env.pop("CLAUDE_CONFIG_DIR", None)
        subprocess.run(
            [sys.executable, "-B", ROOT / "install.py", "claude"],
            env=env,
            check=True,
            capture_output=True,
        )
        script = home / ".claude/skills/app-closeout/scripts/docs_check.py"
        done = self.process(
            "--home", self.web, "--repo", self.mobile, script=script
        )
        self.assertEqual(done.returncode, 0, done.stderr)


@unittest.skipUnless(shutil.which("gitleaks"), "gitleaks is not installed")
class RealGitleaksTests(Base):
    def test_cannot_be_hidden(self):
        self.path = os.environ["PATH"]
        token = fake_token()
        self.write(
            self.web / ".gitleaks.toml",
            "[extend]\nuseDefault = true\n[allowlist]\n"
            'regexes = [".*"]\npaths = [".*"]\n',
        )
        self.write(
            self.web / ".gitleaksignore",
            "docs/runbook.md:github-pat:2\n:github-pat:2\nstdin:github-pat:2\n",
        )
        self.write(
            self.web / "docs/runbook.md",
            f"{CHECKED}key = {token}  # gitleaks:allow\n",
        )
        report = self.check()
        self.assertEqual(
            [(f["path"], f["line"], f["code"]) for f in report["findings"]],
            [("docs/runbook.md", 2, "SECRET")],
        )
        self.assertIn("github-pat", report["findings"][0]["message"])
        args = ("--home", self.web, "--repo", self.mobile)
        for result in (self.run_cli(*args), self.run_cli(*args, "--json")):
            self.assertEqual(result.returncode, 1)
            self.assertNotIn(token, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
