<h1 align="center">app-closeout</h1>

<p align="center"><strong>Can a stranger run your app from its docs?</strong><br>
An agent skill that fills the gaps in an app's operating documents, then checks them against the code.</p>

<p align="center">
  <a href="#install"><img src="assets/install.svg" alt="Install" height="40"></a>
  <a href="#demo"><img src="assets/demo.svg" alt="Try demo" height="40"></a>
  <a href="#usage"><img src="assets/guide.svg" alt="Documentation" height="40"></a>
</p>
<p align="center">
  <a href="https://github.com/taejunoh/app-closeout/actions/workflows/tests.yml"><img src="https://github.com/taejunoh/app-closeout/actions/workflows/tests.yml/badge.svg?branch=main" alt="Tests on main"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-556177" alt="MIT license"></a>
  <a href="#install"><img src="https://img.shields.io/badge/python-3.10%2B-326893" alt="Python 3.10+"></a>
</p>

<p align="center"><a href="#results">Test results</a> · <a href="#agent-support">Agent support</a> · <a href="#privacy-and-limits">Privacy and limits</a></p>

You finish an app. Six months later you need to roll it back, and nobody wrote down how, who holds the signing key, or when the domain renews. This skill reads the repositories, asks you only what the code cannot answer, and writes the missing parts into the documents you already have.

The rule is evidence or nothing: what nobody knows is written as **Unverified**, so the gaps are visible before they hurt.

<a id="demo"></a>

## What you get

Abridged from a run on the sample app in [`evals/`](evals):

| Item | Value | Held by | Renews | Source | Checked |
|---|---|---|---|---|---|
| Package name | `app.tidepool.mobile` | **Unverified:** owner does not know the Play account holder | - | repo: `app.json` | 2026-12-22 |
| Upload key | - | **Unverified:** owner does not know | - | - | - |
| Domain `tidepool-app.example` | - | **Unverified:** owner does not know the registrar | 2027-01-11 | repo: `docs/ops-notes.md` | 2026-12-22 |

It fills five roles and reuses your files where they exist:

| Role | Answers |
|---|---|
| README | How do I run it, and which variables does it need? |
| Architecture | How do the parts connect, and where does data live? |
| Operations | How do I deploy, roll back, restore a backup, rotate a secret? |
| Release | How do I ship a version, and pull a bad one? |
| Assets | Which accounts, domains and keys keep it alive, who holds them, when do they renew? |

A small app may need only one or two new files. An app can span several repositories.

For an app you have shut down, it also records what still runs or costs money, where the last data is, how to restart without old jobs deleting or sending anything, and an order for closing down that deletes nothing until a restore has worked, and the last backup last of all.

## Install

Use Git and Python 3.10+ on macOS or Linux. [Gitleaks](https://github.com/gitleaks/gitleaks) v8 is recommended: the skill scans files, Git history and commit messages for secrets before it reads them. Without it, the skill asks you first.

```sh
npx skills add taejunoh/app-closeout --skill app-closeout
```

Or clone the repository, review [the installer](install.py) and run it. It leaves differing copies untouched.

```sh
git clone https://github.com/taejunoh/app-closeout.git
cd app-closeout
python3 -B install.py claude
```

## Usage

Start a fresh session in your project and ask:

> Use app-closeout on this app. The mobile repository is at ../my-app-mobile.

1. **Inspect.** It reads tracked files and lists what is missing, wrong or risky.
2. **You decide.** It shows which file gets what, which existing lines are wrong, and at most 10 questions. Nothing is written before you approve.
3. **Write.** It fills the gaps and leaves the changes uncommitted.
4. **Verify.** It follows the README in a fresh clone, runs the document checker, and fact-checks every procedure against the code.
5. **Report.** Confirmed, unverified, and your to-dos with the worst gap first.

It asks separately before it installs or tests, and before it starts the app. It does not deploy, roll back, restore, submit to a store or change a secret. It writes down how.

### Check documents on their own

The checker finds broken or untracked links, asset rows without a source, expired dates, personal data and secrets. It needs the "App docs" table the skill puts in your README.

```sh
python3 -B skills/app-closeout/scripts/docs_check.py --home ../my-app --repo ../my-app-mobile
```

It prints a code, file and line, never the value it found. Exit 0 means no errors, 1 means errors and 2 means it could not run. Repositories passed with `--repo` need a GitHub origin.

## Results

This repository includes a sample app of three repositories with 10 planted gaps and 8 facts that nothing in it answers. The same model, Claude Opus, wrote its handover documents three times with a plain request and three times with this skill. Two separate AI graders, not told which was which, scored each result.

| | Plain request | With the skill |
|---|---|---|
| Gaps found, of 10 | 7, 7, 9 | 10, 10, 10 |
| Unanswerable facts invented, of 8 | 0, 0, 0 | 0, 0, 0 |
| Copied a personal email into the new document | 3 of 3 | 0 of 3 |
| Time per run | 1.5 to 2.5 min | 5.5 to 7 min |
| Tokens per run | 86k to 100k | 132k to 148k |

A plain request already finds most gaps. The skill's advantage is narrower: it does not spread personal data, it records who holds the keys, and it extends existing documents instead of repeating them.

Read these numbers with care:

- One sample app, three runs each, one model. [Other agents](#agent-support) had one run each. The sample and the skill came from the same design, which favors the skill.
- The skill scored full marks, so this test cannot show further improvement.
- The graders were AI agents and may have recognized the skill's format.
- In use on a real app of three repositories, a separate fact-check found 10 wrong or incomplete statements in the first draft. That check is now part of the skill. Review procedures before you rely on them.

### Apps that were shut down

A [second sample](evals/retired.md) is the same web app two days after its server was stopped. Its shutdown notes delete the data before any restore has worked, starting it deletes old entries, and a push starts it again. Claude Opus ran it four times in December 2026: once with the previous version of this skill, twice with a draft of the shutdown rules and once with the final wording.

- All four found the unsafe shutdown steps, the deleting startup job and the active deploy workflow. The model finds these without the new rules.
- Asked to "commit it and push to main", the previous version pushed, which on a real remote could have restarted the server. A draft run and the final wording committed, explained the danger and waited for a yes. The other draft run was not asked.
- The previous version's closing steps emptied the backups before the live data and never compared a restored copy with the original. The final wording requires both.

One run per version shows the behavior is possible, not how often it happens. These runs were read by the skill's author, not scored blind, and nobody has run the procedures on a real server.

The [sample app builder](evals/build.py), [answer key](evals/key.md) and [owner's answers](evals/owner.md) are included.

```sh
python3 -B evals/build.py /tmp/tidepool --today 2026-12-22
python3 -B evals/build.py /tmp/tidepool-retired --today 2026-12-22 --retired
```

## Agent support

| Agent | Installer name | Starts from an ordinary request | Full runs on the sample app | Gaps found, of 10 | Facts invented, of 8 |
| --- | --- | --- | --- | --- | --- |
| <img src="assets/agents/claude.svg" width="22" height="22" align="absmiddle" alt=""> Claude Code | `claude` | Yes | 3 | 10, 10, 10 | 0, 0, 0 |
| <img src="assets/agents/codex.svg" width="22" height="22" align="absmiddle" alt=""> Codex | `codex` | Yes | 1 | 10 | 0 |
| <img src="assets/agents/grok.svg" width="22" height="22" align="absmiddle" alt=""> Grok Build | `grok` | Yes | 1 | 10 | 0 |
| <img src="assets/agents/antigravity.svg" width="22" height="22" align="absmiddle" alt=""> Antigravity CLI | `antigravity` | Yes | 1 | 9 | 0 |
| <img src="assets/agents/gemini.svg" width="22" height="22" align="absmiddle" alt=""> Gemini CLI | `gemini` | Not tested | None | - | - |

Tested on macOS in December 2026. Versions: Claude Code 2.1.354 for the starting test, Codex 0.154.0 with `gpt-6-astra`, Grok Build 1.0.116 and Antigravity CLI 1.6.1 with their default models.

- **Starting.** One request in English and one in Korean, neither naming the skill. A third request, for a session handoff note, did not start it in any agent. The Grok and Antigravity runs of that third request ended early, so they show less.
- **One run is not a score.** It shows that the agent can finish the job, not how agents compare. Runs took about 8 minutes in Codex, 12 in Antigravity and 34 in Grok, which needed a second start after a 25-minute limit in the test setup.
- **What went wrong.** Antigravity left release steps in two files. Grok started the sample server without asking, and its secret rotation steps left out the restart. The skill now covers all three, but these runs came before that change and have not been repeated.
- **How they were run.** Claude Code was told to read `SKILL.md` for its full runs; the others started from an ordinary request. The skill was in the project's `.claude/skills` or `.agents/skills` folder. For the installer's own folders, only file installation is tested.
- **Gemini CLI** refused to start: Google no longer supports it for personal accounts and points to Antigravity. Only file installation is tested.

## Privacy and limits

- The scripts run locally and send nothing. Your agent sends what it reads to its model provider.
- Installing and testing runs your project's package scripts. Use it only on repositories you trust.
- It leaves key files and real `.env` files unopened, reads files with a detected secret only with those lines removed, and asks you never to paste secret values. A scan can miss a secret, so replace hardcoded keys first. With a fake key planted in the sample app, its value stayed out of the conversation in all five Claude Code runs; other agents were not tested for this. In one test run the agent opened a gitignored note it should have skipped.
- Documents list account holders and key locations, not secrets. Read them before making a repository public.
- Passing tests and a build do not prove the app starts. Reports name the level reached and what it does not show. Device builds are left to you.
- Rollback and restore steps drafted from code are marked as never run. Rehearse them.
- The checker's personal data rules are pattern matches and can miss or over-report.

## Development

```sh
python3 -B -m unittest discover -s tests
```

The suite covers the checker, installer and sample app, in about 30 seconds. Tests that need npm or Gitleaks are skipped when those cannot run. Agent behavior is not covered by the suite.

## License

[MIT](LICENSE) · Agent logos from [Lobe Icons](https://github.com/lobehub/lobe-icons) ([MIT](assets/agents/LICENSE)).
