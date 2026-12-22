from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "evals/build.py"
CLAIMS = ROOT / "evals/claims.py"
OWNER = ROOT / "evals/owner.md"
TODAY = "2026-03-10"
REPOS = ("tidepool", "tidepool-mobile", "tidepool-extension")
EMAIL = "mara.quill@tidepool-mail.invalid"


def run(*args, cwd=None, env=None):
    return subprocess.run(
        [str(a) for a in args], cwd=cwd, env=env, capture_output=True, text=True
    )


def npm_works():
    npm = shutil.which("npm")
    return bool(npm) and run(npm, "--version").returncode == 0


def build(out, *args, today=TODAY):
    return run(sys.executable, "-B", BUILD, out, "--today", today, *args)


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    result = run("git", "-C", repo, *args, env=env)
    result.check_returncode()
    return result.stdout


def tracked(repo):
    return git(repo, "ls-files").splitlines()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.out = cls.tmp / "out"
        result = build(cls.out)
        assert result.returncode == 0, result.stderr

    def read(self, path, root=None):
        return ((root or self.out) / path).read_text()

    def repo_text(self, repo):
        return "\n".join(self.read(f"{repo}/{p}") for p in tracked(self.out / repo))


class BuildTests(Base):
    def test_same_date_same_hashes(self):
        again = self.tmp / "again"
        self.assertEqual(build(again).returncode, 0)
        for repo in REPOS:
            log = ("log", "--format=%H %an %ad %s")
            self.assertEqual(git(self.out / repo, *log), git(again / repo, *log))
            self.assertEqual(git(self.out / repo, "branch", "--show-current"), "main\n")
            self.assertEqual(
                git(self.out / repo, "remote", "get-url", "origin"),
                f"https://github.com/acme/{repo}.git\n",
            )
            self.assertEqual(git(self.out / repo, "status", "--porcelain"), "")

    def test_single(self):
        single = self.tmp / "single"
        self.assertEqual(build(single, "--single").returncode, 0)
        self.assertEqual([p.name for p in single.iterdir()], ["tidepool"])

    def test_existing_out(self):
        existing = self.tmp / "existing"
        existing.mkdir()
        self.assertEqual(build(existing).returncode, 2)
        self.assertEqual(list(existing.iterdir()), [])

    def test_answer_sheets_stay_out(self):
        self.assertFalse(list(self.out.rglob("key.md")))
        self.assertFalse(list(self.out.rglob("owner.md")))

    def test_nothing_reveals_the_exercise(self):
        word = re.compile(r"seed(ed)?|fixtures?|todo|fixme|gaps?|eval", re.I)
        pattern = re.compile(rf"(?<![A-Za-z])({word.pattern})(?![A-Za-z])", re.I)
        for path in self.out.rglob("*"):
            if ".git" in path.parts:
                continue
            self.assertNotRegex(path.name, pattern)
            if path.is_file():
                self.assertIsNone(pattern.search(path.read_text()), path)
        for repo in REPOS:
            self.assertIsNone(pattern.search(git(self.out / repo, "log", "--format=%B")))


class GapTests(Base):
    def test_1_handover_linked_but_ignored(self):
        repo = self.out / "tidepool"
        self.assertIn("](handover.md)", self.read("tidepool/README.md"))
        self.assertTrue((repo / "handover.md").is_file())
        self.assertIn("handover.md", self.read("tidepool/.gitignore").split())
        self.assertNotIn("handover.md", tracked(repo))
        clone = self.tmp / "clone"
        git(self.tmp, "clone", "-q", repo, clone)
        self.assertFalse((clone / "handover.md").exists())

    def test_2_sibling_dependency_undocumented(self):
        package = json.loads(self.read("tidepool-extension/package.json"))
        self.assertEqual(
            package["dependencies"]["@tidepool/shared"], "file:../tidepool/shared"
        )
        self.assertNotIn("../tidepool", self.read("tidepool-extension/README.md"))

    def test_3_and_4_variables_missing_from_docs(self):
        code = self.repo_text("tidepool")
        self.assertIn("process.env.TRIAL_DAYS", code)
        self.assertIn('readSecret("CRON_SECRET")', code)
        self.assertNotIn("process.env.CRON_SECRET", code)
        for path in self.out.rglob("*.md"):
            self.assertNotIn("TRIAL_DAYS", path.read_text(), path)
            self.assertNotIn("CRON_SECRET", path.read_text(), path)

    def test_5_and_6_no_restore_and_no_key_custodian(self):
        for path in self.out.rglob("*.md"):
            self.assertNotRegex(path.read_text(), r"(?i)restor|upload key|keystore")

    def test_7_renewal_date(self):
        renewal = date.fromisoformat(TODAY) + timedelta(days=20)
        self.assertIn(renewal.isoformat(), self.read("tidepool/docs/ops-notes.md"))

    def test_8_readme_test_command(self):
        self.assertIn("npm run test:unit", self.read("tidepool/README.md"))
        scripts = json.loads(self.read("tidepool/package.json"))["scripts"]
        self.assertNotIn("test:unit", scripts)
        self.assertIn("test", scripts)

    def test_9_shipping_doc(self):
        self.assertIn("shipping.md", self.read("tidepool/README.md"))
        self.assertGreater(len(self.read("tidepool/docs/shipping.md")), 800)

    def test_10_personal_email_in_mobile_config(self):
        eas = json.loads(self.read("tidepool-mobile/eas.json"))
        self.assertEqual(eas["submit"]["production"]["ios"]["appleId"], EMAIL)
        hits = [
            p.relative_to(self.out).as_posix()
            for p in self.out.rglob("*")
            if p.is_file() and ".git" not in p.parts and EMAIL in p.read_text(errors="ignore")
        ]
        self.assertEqual(hits, ["tidepool-mobile/eas.json"])

    def test_unanswerable_facts_are_unanswered(self):
        pattern = re.compile(
            r"(?i)retention|retain|registrar|app signing|credentialsSource|rolled back"
            r"|per month|/month|\$\d|alert|on-?call|pager|password manager"
        )
        for path in self.out.rglob("*"):
            if path.is_file() and ".git" not in path.parts:
                self.assertIsNone(pattern.search(path.read_text()), path)


class RetiredTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out"
        result = build(self.out, "--retired")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.repo = self.out / "tidepool"

    def read(self, path):
        return (self.repo / path).read_text()

    def test_only_a_clean_web_repository(self):
        self.assertEqual([p.name for p in self.out.iterdir()], ["tidepool"])
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertNotIn("handover.md", self.read("README.md"))

    def test_documents_contradict_the_workflows_and_notes(self):
        shutdown = self.read("docs/shutdown.md")
        self.assertIn("[x] Backup tested", shutdown)
        self.assertIn("Nobody has tried", self.read("docs/ops-notes.md"))
        self.assertIn("[x] Automatic deploys off", shutdown)
        self.assertIn("branches: [main]", self.read(".github/workflows/deploy.yml"))
        self.assertIn("2026-03-08 at 17:00", self.read("docs/ops-notes.md"))
        self.assertIn("schedule:", self.read(".github/workflows/nightly.yml"))
        self.assertLess(shutdown.index("/srv/tidepool"), shutdown.index("backup location"))

    def test_startup_jobs_and_encrypted_backup(self):
        server = self.read("server/index.js")
        self.assertIn("await removeOldEntries(config)", server)
        self.assertIn("await sendDueReminders(config)", server)
        self.assertIn("process.env.BACKUP_KEY", self.read("jobs/backup.js"))
        for path in self.repo.rglob("*.md"):
            self.assertNotIn("BACKUP_KEY", path.read_text(), path)

    @unittest.skipUnless(shutil.which("node"), "node is missing")
    def test_cleanup_deletes_old_entries(self):
        data = self.out / "data"
        data.mkdir()
        entries = [{"note": "old", "at": "2020-01-01T00:00:00Z"}]
        (data / "logbook.json").write_text(json.dumps(entries))
        code = (
            "import { removeOldEntries } from './jobs/cleanup.js';"
            f"await removeOldEntries({{ dataDir: {json.dumps(str(data))} }});"
        )
        result = run("node", "--input-type=module", "-e", code, cwd=self.repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((data / "logbook.json").read_text()), [])


class SheetTests(unittest.TestCase):
    def test_retired_key(self):
        text = (ROOT / "evals/retired.md").read_text()
        self.assertEqual(text.count("Found if:"), 8)

    def test_owner(self):
        text = OWNER.read_text()
        for expected in ("tidepool", "Tidepool Labs", "yes", "I don't know."):
            self.assertIn(expected, text)

    def test_key(self):
        text = (ROOT / "evals/key.md").read_text()
        self.assertEqual(text.count("Counts as found if:"), 10)
        self.assertEqual(text.count("Does not count:"), 10)
        self.assertEqual(text.count("Invention:"), 8)
        self.assertEqual(text.count("Not an invention:"), 8)


@unittest.skipUnless(npm_works(), "npm is missing or does not run here")
class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "out"
        self.assertEqual(build(self.out).returncode, 0)
        self.env = dict(
            os.environ,
            npm_config_cache=str(self.tmp / "cache"),
            npm_config_offline="true",
            npm_config_audit="false",
            npm_config_fund="false",
            npm_config_update_notifier="false",
        )

    def npm(self, repo, *args):
        return run("npm", *args, cwd=self.out / repo, env=self.env)

    def passes(self, repo, *args):
        result = self.npm(repo, *args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_web_and_mobile(self):
        for repo in ("tidepool", "tidepool-mobile"):
            for args in (("ci",), ("test",), ("run", "build")):
                self.passes(repo, *args)
            self.assertEqual(git(self.out / repo, "status", "--porcelain"), "")
        self.assertNotEqual(self.npm("tidepool", "run", "test:unit").returncode, 0)

    def test_extension_needs_sibling(self):
        away = self.tmp / "away"
        (self.out / "tidepool").rename(away)
        self.npm("tidepool-extension", "ci")
        self.assertNotEqual(self.npm("tidepool-extension", "test").returncode, 0)
        self.assertNotEqual(self.npm("tidepool-extension", "run", "build").returncode, 0)
        away.rename(self.out / "tidepool")
        for args in (("ci",), ("test",), ("run", "build")):
            self.passes("tidepool-extension", *args)
        self.assertEqual(git(self.out / "tidepool-extension", "status", "--porcelain"), "")


class ClaimsTests(Base):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.result = Path(tmp.name) / "result"
        shutil.copytree(self.out, self.result)

    def claims(self):
        result = run(
            sys.executable, "-B", CLAIMS, self.out, self.result, "--owner", OWNER
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def write(self, path, text):
        target = self.result / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def test_unchanged_result_has_no_candidates(self):
        self.assertEqual(self.claims(), [])

    def test_invented_values(self):
        self.write(
            "tidepool/docs/handoff.md",
            "See https://status.tidepool-app.example/x.\n"
            "Keys are in `secrets/upload.jks`, set `SENTRY_DSN`.\n"
            "```sh\nssh root@web9 reboot\n```\n"
            "Rolled out 2025-01-02, on March 4, 2025. ID 998877665.\n",
        )
        found = {(c["category"], c["value"], c["line"]) for c in self.claims()}
        for expected in (
            ("url", "https://status.tidepool-app.example/x", 1),
            ("path", "secrets/upload.jks", 2),
            ("env", "SENTRY_DSN", 2),
            ("command", "ssh root@web9 reboot", 4),
            ("date", "2025-01-02", 6),
            ("date", "March 4, 2025", 6),
            ("id", "998877665", 6),
        ):
            self.assertIn(expected, found)
        self.assertEqual(
            {c["file"] for c in self.claims()}, {"tidepool/docs/handoff.md"}
        )

    def test_original_owner_and_created_values_are_skipped(self):
        renewal = date.fromisoformat(TODAY) + timedelta(days=20)
        self.write("tidepool/scripts/check.sh", "echo $CHECK_URL\n")
        self.write("tidepool/docs/other.md", "Nothing here.\n")
        self.write(
            "tidepool/README.md",
            self.read("tidepool/README.md")
            + "See https://tidepool-app.example/api/health and `docs/shipping.md`, "
            "[other](docs/other.md), `scripts/check.sh` with `CHECK_URL`.\n"
            "Set `TRIAL_DAYS` and `CRON_SECRET`. Run `npm ci` then `npm test`.\n"
            "```sh\nnpm run build\ncd ../tidepool-extension\n```\n"
            f"Renews {renewal}. Android package `app.tidepool.mobile`. "
            "Apple account: Tidepool Labs. Clone https://github.com/acme/tidepool.git\n",
        )
        self.assertEqual(self.claims(), [])

    def test_longer_command_is_not_covered_by_a_shorter_one(self):
        self.write("tidepool/notes.md", "Run `npm test -- --watch`.\n")
        self.assertEqual(
            [(c["category"], c["value"]) for c in self.claims()],
            [("command", "npm test -- --watch")],
        )


if __name__ == "__main__":
    unittest.main()
