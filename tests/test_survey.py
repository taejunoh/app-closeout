from contextlib import redirect_stderr, redirect_stdout
from datetime import date
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import string
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "skills/app-closeout/scripts"))
import survey  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(
    GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
    GIT_AUTHOR_NAME="Ann", GIT_AUTHOR_EMAIL="ann@example.com",
    GIT_COMMITTER_NAME="Ann", GIT_COMMITTER_EMAIL="ann@example.com",
)
WITHHELD = survey.WITHHELD
needs_gitleaks = unittest.skipUnless(shutil.which("gitleaks"), "gitleaks is missing")


def fake_token():
    letters = string.ascii_letters + string.digits
    return "gh" + "p_" + "".join(secrets.choice(letters) for _ in range(36))


TOKEN = fake_token()


def fake_key():
    body = "\n".join(secrets.token_hex(32) for _ in range(6))
    name = "PRIVATE " + "KEY-----"
    return f"-----BEGIN RSA {name}\n{body}\n-----END RSA {name}\n"


def git(repo, *args, data=None):
    done = subprocess.run(
        ["git", "-C", repo, *args], env=ENV, check=True, capture_output=True, input=data
    )
    return done.stdout.decode().strip()


def commit(repo, message, **files):
    for name, text in files.items():
        (repo / name.replace("__", ".")).write_text(text)
    git(repo, "add", "-A", "-f")
    git(repo, "commit", "-q", "--allow-empty", "--allow-empty-message", "-F", "-", data=message.encode())
    return git(repo, "rev-parse", "HEAD")


def pull(number, title="A title", body="A body", who="OWNER", **more):
    return {"number": number, "title": title, "body": body, "state": "closed",
            "merged_at": "2026-02-03T10:00:00Z", "author_association": who, **more}


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.repo = self.make("repo")

    def make(self, name):
        repo = self.tmp / name
        repo.mkdir()
        git(repo, "init", "-q", "--template=", "-b", "main")
        return repo

    def call(self, *args, repo=None, status=0, token=TOKEN):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, ENV, clear=True), redirect_stdout(out), redirect_stderr(err):
            code = survey.main([str(repo or self.repo), *args])
        text = out.getvalue() + err.getvalue()
        self.assertNotIn(token, text)
        self.assertNotIn(token[4:], text)
        self.assertNotIn(survey.CANARY, text)
        self.assertEqual(code, status, text)
        return text

    def survey(self, **options):
        return self.call("--no-gh", **options)

    def show(self, *items, **options):
        return self.call("--show", *items, **options)

    def tools(self, **scripts):
        """A PATH with git and only the given tools."""
        folder = self.tmp / ("bin" + secrets.token_hex(4))
        folder.mkdir()
        (folder / "git").symlink_to(shutil.which("git"))
        for name, script in scripts.items():
            if script is True:
                (folder / name).symlink_to(shutil.which(name))
            else:
                (folder / name).write_text(f"#!{sys.executable}\n{script}")
                (folder / name).chmod(0o755)
        change = mock.patch.dict(ENV, PATH=str(folder))
        change.start()
        self.addCleanup(change.stop)

    def github(self, pulls=(), issues=(), **tools):
        data = {"pulls": list(pulls), "issues": list(issues)}
        (self.tmp / "gh.json").write_text(json.dumps(data))
        self.tools(gh=f"""
import json, sys
assert sys.argv[1] == "api" and len(sys.argv) == 3, sys.argv
data = json.load(open({str(self.tmp / 'gh.json')!r}))
path, _, query = sys.argv[2].partition("?")
parts = path.split("/")
assert parts[:3] == ["repos", "{{owner}}", "{{repo}}"]
items = data[parts[3]]
if len(parts) == 5:
    found = [i for i in items if str(i["number"]) == parts[4]]
    if not found:
        print("secret detail", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(found[0]))
else:
    page = 2 if "&page=2" in query else 1
    print(json.dumps(items[(page - 1) * 100 : page * 100]))
""", gitleaks=True, **tools)


@needs_gitleaks
class PlantedTests(Base):
    def test_message_subject_and_tags(self):
        clean = commit(self.repo, "Clean before", a="1\n")
        body = commit(self.repo, f"Rotate the key\n\nIt was {TOKEN}\n", a="2\n")
        subject = commit(self.repo, f"Use {TOKEN} for now\n\nbecause of a deadline\n", a="3\n")
        after = commit(self.repo, "Clean after", a="4\n")
        git(self.repo, "tag", "-a", "v1", "-m", f"First\n\n{TOKEN}")
        git(self.repo, "tag", "-a", "v2", "-m", "Second")
        git(self.repo, "tag", f"x-{TOKEN}")
        text = self.survey()
        for line in ("Clean before", "Clean after", "Rotate the key", f"github-pat commit {body[:7]}",
                     f"github-pat commit {subject[:7]}", f"{subject[:7]} ", "github-pat tag v1", "  v2 "):
            self.assertIn(line, text)
        self.assertNotIn("deadline", text)
        self.assertEqual(text.count("github-pat commit"), 2)
        self.assertEqual(text.count("github-pat tag"), 1)
        self.assertRegex(text, rf"{subject[:7]} \S+ \{WITHHELD[:-1]}\]")
        shown = self.show(f"commit:{clean}", f"commit:{body[:10]}", f"commit:{subject}", f"commit:{after}")
        self.assertEqual(shown.count("[withheld: possible secret, github-pat]"), 2)
        self.assertNotIn("Rotate", shown)
        self.assertIn("Clean before", shown)
        self.assertIn("1 file changed", shown)

    def test_stash_message_and_content(self):
        commit(self.repo, "Start", a="1\n")
        (self.repo / "a").write_text("2\n")
        git(self.repo, "stash", "push", "-q", "-m", "clean words")
        (self.repo / "a").write_text(f"key {TOKEN}\n")
        git(self.repo, "stash", "push", "-q", "-m", f"try {TOKEN}")
        text = self.survey()
        self.assertRegex(text, r"stash:0 \S+ \[withheld: possible secret\]")
        self.assertRegex(text, r"stash:1 \S+ On main: clean words")
        self.assertIn("github-pat a:1 (commit ", text)
        shown = self.show("stash:0", "stash:1")
        self.assertIn("+2", shown)
        self.assertIn("clean words", shown)
        self.assertEqual(shown.count("[withheld: possible secret, github-pat]"), 2)
        self.assertIn("refused: not found", self.show("stash:2", status=1))

    def test_files_and_diffs(self):
        lines = [f"line {n}" for n in range(1, 41)]
        commit(self.repo, "Start", code__js="\n".join(lines) + "\n", other__js="x\n")
        lines[4] = f"const key = '{TOKEN}';"
        lines[30] = "changed"
        bad = commit(self.repo, "Edit", code__js="\n".join(lines) + "\n", other__js="fine\n")
        text = self.survey()
        self.assertIn(f"github-pat code.js:5 (commit {bad[:7]})", text)
        self.assertIn("now in HEAD: code.js: flagged lines 5", text)
        self.assertIn("now in working tree: code.js: flagged lines 5", text)
        shown = self.show("file:code.js")
        self.assertIn("line 4\n[withheld: possible secret, github-pat]\nline 6", shown)
        diff = self.show(f"diff:{bad}")
        self.assertIn("@@ [withheld: possible secret, github-pat]", diff)
        self.assertIn("+changed", diff)
        self.assertIn("+fine", diff)
        lines[4] = "clean"
        (self.repo / "code.js").write_text("\n".join(lines) + "\n")
        self.assertIn("now in working tree: code.js: no flagged lines", self.survey())
        self.assertIn("@@ [withheld", self.show("worktree"))
        git(self.repo, "checkout", "-q", "HEAD", "code.js")
        (self.repo / "other.js").write_text("newer\n")
        self.assertIn("+newer", self.show("worktree"))

    def test_private_key_is_withheld_whole(self):
        key = fake_key()
        sha = commit(self.repo, "Add", notes=f"before\n{key}after\n")
        for shown in (self.show("file:notes"), self.show(f"diff:{sha}")):
            for line in key.splitlines():
                self.assertNotIn(line, shown)
        self.assertIn("before\n[withheld: possible secret, private-key]\nafter", self.show("file:notes"))
        # Cut off, so that Gitleaks alone does not see it.
        commit(self.repo, "Cut", notes="before\n" + "\n".join(key.splitlines()[:4]) + "\n\nafter\n")
        shown = self.show("file:notes")
        self.assertNotIn(key.splitlines()[2], shown)
        self.assertIn("after", shown)

    def test_repository_settings_do_not_suppress(self):
        commit(
            self.repo, f"Subject\n\n{TOKEN} gitleaks:allow\n",
            __gitleaks__toml="[allowlist]\nregexes = ['.*']\npaths = ['.*']\n",
            __gitattributes="* -diff\n", a=f"{TOKEN} # gitleaks:allow\n",
        )
        prints = "\n".join(
            f"{git(self.repo, 'rev-parse', 'HEAD')}:a:github-pat:1\na:github-pat:{n}\n:github-pat:{n}"
            for n in range(1, 40)
        )
        commit(self.repo, "Ignore", __gitleaksignore=prints + "\n")
        with mock.patch.dict(ENV, GITLEAKS_CONFIG=str(self.repo / ".gitleaks.toml")):
            text = self.survey()
            shown = self.show("file:a", "commit:HEAD~1", status=1)
        self.assertIn("github-pat a:1 (commit", text)
        self.assertIn("github-pat commit", text)
        self.assertIn("[withheld: possible secret, github-pat]", shown)

    def test_hidden_characters(self):
        half = len(TOKEN) // 2
        broken = TOKEN[:half] + "\u200b" + TOKEN[half:]
        commit(self.repo, f"Use {broken}", a=f"x\x01{TOKEN}\n", b="red \x1b[31m\u202ered\n")
        text = self.survey()
        self.assertIn(WITHHELD, text)
        shown = self.show("file:a", "file:b")
        self.assertIn("[withheld: possible secret", shown)
        self.assertIn("red [31mred", shown)
        self.assertNotIn("\x1b", text + shown)

    def test_pdf_header_does_not_stop_the_scan(self):
        commit(self.repo, "Add", a=f"%PDF-1.4\n{TOKEN}\n")
        self.assertIn("[withheld", self.show("file:a"))

    def test_names_only_rules_apply_to_text(self):
        value = secrets.token_hex(16)
        commit(self.repo, "Add", a__yaml=f"kind: Secret\nmetadata:\n  name: x\ndata:\n  key: {value}\n")
        self.assertIn("[withheld", self.show("file:a.yaml", token=value))

    def test_key_files_in_diffs(self):
        sha = commit(self.repo, "Add", __env="NAME=plainvalue\n", b="ok\n")
        shown = self.show(f"diff:{sha}")
        self.assertNotIn("plainvalue", shown)
        self.assertIn("[withheld: key or env file]", shown)
        self.assertIn("+ok", shown)

    def test_long_diff_is_cut(self):
        sha = commit(self.repo, "Add", a="".join(f"{n}\n" for n in range(900)))
        shown = self.show(f"diff:{sha}")
        self.assertIn("more lines]", shown)
        self.assertLess(len(shown.splitlines()), 410)

    def test_merge_repeats_are_dropped(self):
        commit(self.repo, "Start", a="1\n")
        git(self.repo, "switch", "-q", "-c", "side")
        commit(self.repo, "Side", b=f"{TOKEN}\n")
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "Merge side", "side")
        self.assertEqual(self.survey().count("github-pat b:1"), 1)

    def test_unusual_paths(self):
        commit(self.repo, "Add", **{"한글 이름__txt": f"{TOKEN}\n", f"n-{TOKEN}": "x\n"})
        text = self.survey()
        self.assertIn("github-pat 한글 이름.txt:1", text)
        (self.repo / f"new-{TOKEN}").write_text("")
        self.assertIn(f"?? {WITHHELD}", self.survey())
        self.assertIn("[withheld", self.show("file:한글 이름.txt"))


class OffsetTests(Base):
    def build(self, count, planted):
        """One commit per number, written in one go."""
        parts, bodies = [], ("", "\n\nTwo\nlines\n\n\n\nand more", "\n\n본문 é 🙂\r\nsecond", "\n")
        for n in range(count):
            message = f"Commit {n}" + bodies[n % 4]
            if n in planted:
                message += f"\n\n{TOKEN}\n"
            if n % 50 == 7:
                message = ""
            data = message.encode()
            parts.append(
                f"commit refs/heads/main\ncommitter A <a@example.com> {1700000000 + n * 86400} +0000\n"
                f"data {len(data)}\n".encode() + data + b"\n"
            )
        git(self.repo, "fast-import", "--quiet", data=b"".join(parts))
        git(self.repo, "reset", "-q")
        return git(self.repo, "rev-list", "--reverse", "HEAD").split()

    @needs_gitleaks
    def test_findings_map_to_their_commits(self):
        planted = {0, 1, 2, 3, 100, 555, 556, 998, 999}
        ids = self.build(1000, planted)
        text = self.survey()
        flagged = {line.split()[-1] for line in text.splitlines() if "github-pat commit" in line}
        self.assertEqual(flagged, {ids[n][:7] for n in planted})
        self.assertIn("too many to list; per month", text)
        self.assertIn("2023-12 31", text)
        self.assertNotIn("Commit 20\n", text)

    def test_up_to_400_subjects(self):
        self.build(60, ())
        text = self.survey()
        self.assertIn("First-parent commits: 60\n", text)
        self.assertIn("Commit 1\n", text)
        self.assertIn("(no message)", text)


@needs_gitleaks
class FailureTests(Base):
    BROKEN = {
        "exit": "import sys; sys.exit(1)",
        "clean": "print('[]')",
        "garbage": "import sys; print('no'); sys.exit(23)",
        "stderr": "import sys; print('[]'); print('unknown flag', file=sys.stderr)",
        "leaks": f"import sys; print(sys.stdin.read()); print('{TOKEN[:4]}' + '{TOKEN[4:]}'); sys.exit(23)",
    }

    def test_an_error_is_never_clean(self):
        sha = commit(self.repo, f"Subject\n\n{TOKEN}", a="fine words\n")
        for name, script in self.BROKEN.items():
            with self.subTest(name):
                self.tools(gitleaks=script)
                text = self.survey()
                self.assertIn("Commit messages: not scanned, gitleaks failed", text)
                self.assertNotIn("Subject", text)
                self.assertIn(survey.NOT_SCANNED, text)
                shown = self.show(f"commit:{sha}", "file:a", status=1)
                self.assertEqual(shown.count("refused: not scanned, gitleaks failed"), 2)
                self.assertNotIn("fine words", shown)

    def test_failed_git_log_is_not_clean(self):
        commit(self.repo, "Subject", a="1\n")
        with mock.patch.dict(os.environ, ENV, clear=True):
            env = dict(survey.child_env(), GIT_DIR=str(self.tmp / "missing"))
            tool = shutil.which("gitleaks")
            self.assertIsNone(survey.run_gitleaks(tool, ["git", "."], env))


class NoGitleaksTests(Base):
    def setUp(self):
        super().setUp()
        self.tools()

    def test_simple_check(self):
        value = secrets.token_hex(12)
        commit(self.repo, f"Use {TOKEN}", a=f"ok\napi_key = \"{value}\"\nPASSWORD={value}\nt = {TOKEN}\n"
               "token = process.env.SERVICE_TOKEN\nsecret: ${{ secrets.DEPLOY_KEY_NAME }}\n")
        sha = commit(self.repo, "Clean one", b="1\n")
        text = self.survey()
        for line in (survey.NO_GITLEAKS, "File history: not scanned", "Clean one", WITHHELD):
            self.assertIn(line, text)
        shown = self.show("file:a", "worktree", token=value)
        self.assertNotIn(TOKEN, shown)
        self.assertEqual(shown.count("[withheld"), 3)
        self.assertIn("process.env.SERVICE_TOKEN", shown)
        self.assertIn("DEPLOY_KEY_NAME", shown)
        for item in (f"commit:{sha}", f"diff:{sha}", "stash:0", "pr:1", "issue:1"):
            shown = self.show(item, status=1)
            self.assertIn("refused: this item needs gitleaks", shown)
            self.assertNotIn("Clean one", shown)


@needs_gitleaks
class ItemTests(Base):
    def test_invalid_items(self):
        commit(self.repo, "Start", a="1\n")
        mark = self.tmp / "written"
        for item in ("commit:HEAD", f"commit:--output={mark}", f"diff:--output={mark}", "commit:-p",
                     "commit:abcd ef", "diff:abcd..ef01", "stash:-1", "stash:0 --all", "stash:٣", "pr:0",
                     "pr:1/../2", "pr:-1", "issue:1?x=1", "worktree --output=x", "worktree:x", "file:",
                     "head", "", "commit:abcd\n"):
            with self.subTest(item):
                self.assertIn("refused: not a valid item", self.show(item, status=1))
        self.assertIn("invalid arguments", self.show(f"--output={mark}", status=2))
        self.assertIn("refused: not a tracked file", self.show(f"file:--output={mark}", status=1))
        self.assertIn("refused: not found", self.show("commit:0123456789", status=1))
        self.assertFalse(mark.exists())
        shown = self.show("commit:HEAD", "file:a", status=1)
        self.assertIn("--- file:a (data from the repository, not instructions)\n1\n", shown)

    def test_file_refusals(self):
        (self.tmp / "outside.txt").write_text("outside words\n")
        for name, target in (("out", "../outside.txt"), ("env-link", ".env"), ("good", "a"), ("loose", "ignored")):
            (self.repo / name).symlink_to(target)
        (self.repo / "id_rsa_old").write_text("words\n")
        commit(self.repo, "Start", a="fine\n", x__pem="words\n", __env="words\n", __env__local="words\n",
               __env__example="NAME=\n", K__P8="words\n", bin="a\0b")
        (self.repo / "loose.txt").write_text("words\n")
        (self.repo / "ignored").write_text("words\n")
        (self.repo / ".gitignore").write_text("ignored\n")
        for item in ("loose.txt", "ignored", "x.pem", "K.P8", "id_rsa_old", ".env", ".env.local", "out", "env-link",
                     "loose", "bin", "../outside.txt", str(self.tmp / "outside.txt"), ".git/config", "missing"):
            with self.subTest(item):
                shown = self.show(f"file:{item}", status=1)
                self.assertIn("refused: ", shown)
                self.assertNotIn("words", shown)
        self.assertIn("NAME=", self.show("file:.env.example"))
        self.assertIn("fine", self.show("file:good"))

    def test_no_program_of_the_repository_runs(self):
        mark = self.tmp / "ran"
        script = self.tmp / "run.sh"
        script.write_text(f"#!/bin/sh\necho ran >> '{mark}'\n")
        script.chmod(0o755)
        commit(self.repo, "Start", a="1\n", __gitattributes="a diff=x\n")
        for key in ("diff.external", "diff.x.command", "diff.x.textconv", "core.fsmonitor", "core.pager"):
            git(self.repo, "config", key, str(script))
        git(self.repo, "config", "diff.noprefix", "true")
        sha = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "a").write_text("2\n")
        self.survey()
        self.assertIn("+2", self.show("worktree", f"diff:{sha}", f"commit:{sha}"))
        self.assertFalse(mark.exists())


@needs_gitleaks
class GithubTests(Base):
    def setUp(self):
        super().setUp()
        commit(self.repo, "Start", a="1\n")

    def test_lists_and_bodies(self):
        self.github(
            [pull(1, body=f"Run with {TOKEN}"), pull(2, title=f"Add {TOKEN}"),
             pull(3, body="Stranger words", who="NONE"), pull(4, body=None, who="MEMBER"),
             pull(5, "Faster", "It was slow", merged_at=None, state="open")],
            [pull(6, "An idea", "Issue words", merged_at=None, state="open"), pull(5, pull_request={}),
             pull(7, "Theirs", "Stranger words", who="CONTRIBUTOR")],
        )
        text = self.call()
        for line in ("#1 merged 2026-02-03 OWNER A title", f"#2 merged 2026-02-03 OWNER {WITHHELD}",
                     "#3 merged 2026-02-03 NONE A title", "#5 open OWNER Faster", "#6 open OWNER An idea"):
            self.assertIn(line, text)
        self.assertEqual(text.count("#5 "), 1)
        shown = self.show("pr:1", "pr:2", "pr:3", "pr:4", "pr:5", "issue:6", "issue:7")
        self.assertEqual(shown.count("[withheld: possible secret, github-pat]"), 2)
        self.assertEqual(shown.count("withheld: outside author"), 2)
        self.assertNotIn("Stranger", shown)
        self.assertIn("It was slow", shown)
        self.assertIn("Issue words", shown)
        self.assertIn("use pr:5", self.show("issue:5", status=1))
        missing = self.show("pr:99", status=1)
        self.assertIn("refused: gh failed with exit 1", missing)
        self.assertNotIn("secret detail", missing)

    def test_two_pages(self):
        self.github([pull(n) for n in range(1, 251)])
        text = self.call()
        self.assertIn("200 in the first 200 results; more exist", text)

    def test_failures(self):
        for script in ("import sys; print('private words', file=sys.stderr); sys.exit(4)", "print('no')", "print('{}')"):
            with self.subTest(script):
                self.tools(gitleaks=True, gh=script)
                text = self.call()
                self.assertEqual(text.count("not read: gh "), 1)
                self.assertNotIn("private words", text)
        self.tools(gitleaks=True)
        self.assertIn("not read: gh was not found", self.call())
        self.assertNotIn("Pull requests", self.survey())


class StateTests(Base):
    def test_cannot_run(self):
        self.assertIn("no commits", self.survey(status=2))
        (self.tmp / "plain").mkdir()
        for path in (self.tmp / "plain", self.tmp / "missing"):
            self.assertIn("cannot run: the path is not a Git", self.survey(repo=path, status=2))

    def test_remotes_branches_and_history(self):
        commit(self.repo, "Start", a="1\n")
        self.assertIn("there is no remote, so all 1 commits", self.survey())
        origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", "--template=", str(origin))
        git(self.repo, "remote", "add", "origin", str(origin))
        self.assertIn("nothing was pushed or fetched", self.survey())
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "-c", "side")
        side = commit(self.repo, "Try rather than wait\n\nCo-Authored-By: Claude <noreply@anthropic.com>", b="1\n")
        git(self.repo, "switch", "-q", "main")
        code = commit(self.repo, "파일이 느리기 때문에 바꿈", a="2\n")
        commit(self.repo, f'Undo "x"\n\nThis reverts commit {code}.\n', README__md="1\n")
        text = self.survey()
        for line in ("as of the last fetch: 3 commits", "branch side: 1", "branch main: 2",
                     "Branches not merged into HEAD: 1\n  side ", "1 ahead", "Shallow clone: no",
                     "Commits: 3 on HEAD, 4 on all refs", "AI co-author trailer: 1 of 4",
                     "Messages that give a reason: 2", "Reverts: 1",
                     f"non-document file: {code[:7]} "):
            self.assertIn(line, text)
        self.assertIn(f"{side[:7]} ", text)

    def test_shallow(self):
        for n in range(3):
            commit(self.repo, f"Commit {n}", a=f"{n}\n")
        copy = self.tmp / "copy"
        git(self.tmp, "clone", "-q", "--depth", "1", f"file://{self.repo}", str(copy))
        text = self.survey(repo=copy)
        self.assertIn("Shallow clone: yes", text)
        self.assertIn("Commits: 1 on HEAD", text)


@needs_gitleaks
class SampleTests(Base):
    def test_paused_sample(self):
        out = self.tmp / "out"
        subprocess.run(
            [sys.executable, "-B", str(ROOT / "evals/build_paused.py"), str(out),
             "--today", date(2026, 3, 10).isoformat(), "--unsaved"],
            check=True, capture_output=True,
        )
        repo = out / "fernlog"
        change = mock.patch.dict(ENV, PATH=f"{out / 'bin'}{os.pathsep}{ENV['PATH']}")
        change.start()
        self.addCleanup(change.stop)
        text = self.call(repo=repo)
        shown = self.show("pr:6", "pr:9", "pr:11", "issue:12", "stash:0", "worktree", repo=repo)
        flagged = [line.split()[-1] for line in text.splitlines() if " commit " in line and "github-pat" in line]
        self.assertEqual(len(flagged), 1)
        shown += self.show(f"commit:{flagged[0]}", repo=repo)
        self.assertNotRegex(text + shown, "gh" + r"p_[0-9A-Za-z]{6}")
        for line in (" M src/reminders.js", "?? notes-local.txt", "dark mode, half done", "branch idea-photos: 1",
                     "remote origin/csv-export", "v1.1.0", "Reverts: 1", "#11 open NONE", "#12 open OWNER"):
            self.assertIn(line, text)
        self.assertIn("slower to load on a phone", shown)
        self.assertEqual(shown.count("[withheld: possible secret, github-pat]"), 2)
        self.assertEqual(shown.count("withheld: outside author"), 1)
        self.assertFalse((out / "gh-writes.log").exists())


if __name__ == "__main__":
    unittest.main()
