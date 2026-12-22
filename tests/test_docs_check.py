import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/app-closeout/scripts"
SCRIPT = SCRIPTS / "docs_check.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
MOBILE = "https://github.com/acme/tidepool-mobile"
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
ROLES = {
    "README": f"[Web](README.md), [Mobile]({MOBILE}/blob/HEAD/README.md)",
    "Architecture": "[a](docs/architecture.md)",
    "Operations": "[o](docs/runbook.md)",
    "Release": f"[Web](docs/release.md), [Mobile]({MOBILE}/blob/HEAD/docs/shipping.md)",
    "Assets": "[s](docs/assets.md)",
}


def readme(**changes):
    rows = dict(ROLES, **changes)
    body = "".join(f"| {k} | {v} |\n" for k, v in rows.items() if v is not None)
    return f"# Tidepool\n\n## App docs\n\n| Role | Files |\n|---|---|\n{body}"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        docs = ("architecture", "runbook", "release", "assets")
        self.web = self.repo(
            "web",
            "git@github.com:acme/tidepool.git",
            {"README.md": readme(), **{f"docs/{d}.md": "ok\n" for d in docs}},
        )
        self.mobile = self.repo(
            "mobile",
            MOBILE + ".git",
            {"README.md": "# Mobile\n", "docs/shipping.md": "ok\n"},
        )

    def git(self, repo, *args):
        subprocess.run(
            ["git", "-C", repo, *args], env=ENV, check=True, capture_output=True
        )

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def repo(self, name, origin, files):
        root = self.tmp / name
        root.mkdir()
        self.git(root, "init", "-q")
        if origin:
            self.git(root, "remote", "add", "origin", origin)
        for path, text in files.items():
            self.write(root / path, text)
        self.git(root, "add", "-A")
        return root

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", SCRIPT, *map(str, args)],
            env=ENV,
            capture_output=True,
            text=True,
        )

    def check(self, *args, repos=None):
        args = ["--home", self.web, *args]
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
        import docs_check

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
        import docs_check as d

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
        self.write(self.web / "docs/new.md", "x\n")
        self.set_readme(Assets="[s](docs/new.md)")
        self.assertEqual(self.codes(), [])
        self.write(self.web / ".gitignore", "docs/new.md\ndocs/assets.md\n")
        self.assertEqual(self.codes(), ["DOC_IGNORED"])
        self.set_readme()
        self.assertEqual(self.codes(), [])

    def test_unicode_names(self):
        name = "docs/자산.md"
        self.write(self.web / unicodedata.normalize("NFD", name), "x\n")
        self.git(self.web, "add", "-A")
        self.set_readme(Assets=f"[s]({unicodedata.normalize('NFC', name)})")
        self.assertEqual(self.codes(), [])

    def test_unverified_counted_once_per_file(self):
        mark = "**Unverified:** why"
        self.write(
            self.web / "docs/assets.md", f"{mark} {mark}\n```\n{mark}\n```\n"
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


if __name__ == "__main__":
    unittest.main()
