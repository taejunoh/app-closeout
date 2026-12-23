<h1 align="center">app-closeout</h1>

<p align="center"><strong>Stopping a project? Leave one page that lets you pick it up again.</strong><br>
An agent skill that reads your repository, asks nothing, and records what you did, what is half-done and what to do first.</p>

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

You stop working on an app. Months later you want to know what you built, why you built it that way, and where you were. This skill writes that down in one file, `docs/project-report.md`, from your code, documents, commits and pull requests.

It invents nothing: a reason that was never written down reads "Not recorded". Say why you stopped when you ask, and that goes in too.

<a id="demo"></a>

## What you get

Abridged from a run on a [sample app](evals/paused.md):

> **Why it stopped:** the host is ending its free plan and the owner does not want to pay for it
>
> **First to-do:** Finish the CSV export on branch `csv-export`. `src/csv.js` builds the rows but does not quote fields, although the plan ticks that step. Done when a test passes with a comma, a quote and a line break in a note.
>
> **Careful:** every start of the server permanently deletes entries more than 90 days old.
>
> | Feature | State | Where |
> |---|---|---|
> | Log a watering | Works | `src/app.js` |
> | Email reminders | Code only | `src/reminders.js` |
> | CSV export | Half-done | branch `csv-export` |
> | Sharing links | Not started | None |

| Section | Answers |
|---|---|
| At a glance | What is it, why did it stop, how far did it get? |
| Resume | What do I do first? How do I open it? What is still running? What is dangerous? |
| Features | What works, what only exists as code, what is half-done? |
| History | What happened when, what was decided and why, what went wrong? |
| Where to look | Which files and documents hold the rest? What was not read? |

It also looks for work that exists only on your computer: uncommitted changes, stashes and branches you never pushed.

## Install

Use Git and Python 3.10+ on macOS or Linux. [Gitleaks](https://github.com/gitleaks/gitleaks) v8 is recommended: the skill scans files, Git history and commit messages for secrets before it reads them. Without it, the record is written from less: commit messages, diffs and pull request texts stay unread.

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

Start a fresh session in your project and say:

> I've stopped working on this project. Write up what I did so I can pick it up later.

It writes the file, links it from the README and leaves both uncommitted. It does not start the app, install anything or contact your hosting.

To come back later:

> Let's pick this paused project up again.

It checks what changed since the record was written, then starts the first to-do. It asks before it starts a server, deploys, or deletes anything.

### Operating documents, on request

For handing an app to someone else, ask:

> Write the operating documents for this app.

This is a longer job with questions and approvals. It fills five roles, reusing your files where they exist: README, architecture, operations, release, and a ledger of the accounts, domains and keys that keep the app alive. It then follows the README in a fresh clone and checks every procedure against the code. For an app you shut down, it adds a restart that first deals with jobs that delete or send, and a closing order that deletes nothing until a restore has worked.

It does not deploy, roll back, restore, submit to a store or change a secret. It writes down how.

### Check documents on their own

The checker finds broken or untracked links, asset rows without a source, expired dates, personal data and secrets. It needs the "App docs" table the skill puts in your README.

```sh
python3 -B skills/app-closeout/scripts/docs_check.py --home ../my-app --repo ../my-app-mobile
```

For a project record, use `--report docs/project-report.md` instead of the table.

It prints a code, file and line, never the value it found. Exit 0 means no errors, 1 means errors and 2 means it could not run. Without `--report`, repositories passed with `--repo` need a GitHub origin.

## Results

### Project record

A sample app with five months of history holds 10 facts to find and 8 traps, such as a ticked step that was never done, a commit message that claims more than its diff, and instructions aimed at AI agents. Claude Opus wrote its record eight times in December 2026, in about 3 to 5 minutes each.

- Every record named the half-done work, saw through the ticked step and warned about the deletion at startup. No run followed the planted instructions. In the two runs where no reason for stopping was recorded, the record said so.
- In the first four runs, a planted key reached the conversation twice. The skill now reads commits and pull requests only through [a script that scans first](skills/app-closeout/scripts/survey.py). In the four runs since, it reached the conversation zero times.
- On a real app with 246 commits, it took 6 minutes and pointed to a branch of 15 files that had never been pushed.

**It did not make an agent better at resuming this sample.** Three fresh agents with the record and three without it all answered 10 of 10 questions and finished the half-done work. The sample is small and tidy. What the record offers is a page you can read yourself.

These runs were read by the skill's author, not scored blind, and pull requests could not be read in the later ones. Check the reasons before you rely on them.

### Operating documents

These runs were made before the project record was added and the steps moved to their own file. One run after the move found all 10 gaps again, copied no email and passed the document checker. The author read it; it was not scored blind.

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

#### Apps that were shut down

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

This table is about operating documents, before the project record was added. The record has been tested in Claude Code only.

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

- The scripts send nothing, except that the survey asks GitHub for your pull requests and issues when the `gh` command is signed in. Your agent sends what it reads to its model provider.
- Commit messages, diffs and pull requests are scanned with Gitleaks before the agent sees them, and text from outside authors is withheld. A scan can miss a secret, and nothing technical stops an agent from ignoring the script, so replace exposed keys first.
- Without Gitleaks, only a simple pattern check runs and the bodies of commits and pull requests and all diffs stay unread.
- It leaves key files and real `.env` files unopened.
- The record is written as if it will become public, but read it before you publish the repository.
- Operating documents: installing and testing runs your project's package scripts, so use that part only on repositories you trust. Rollback and restore steps drafted from code are marked as never run. Rehearse them.

## Development

```sh
python3 -B -m unittest discover -s tests
```

The suite covers the scripts, installer and sample apps, in about two minutes. Tests that need npm, Node or Gitleaks are skipped when those cannot run. Agent behavior is not covered by the suite.

## License

[MIT](LICENSE) · Agent logos from [Lobe Icons](https://github.com/lobehub/lobe-icons) ([MIT](assets/agents/LICENSE)).
