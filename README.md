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

<p align="center"><a href="#results">Test results</a> · <a href="#privacy-and-limits">Privacy and limits</a></p>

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
>
> **Key decision: entries are kept in one file, not a database**
> The alternative was SQLite, a small database, but it could not be installed on the server the app would run on. One person logging a few plants does not need a database either.

| Section | Answers |
|---|---|
| At a glance | What is it, why did it stop, how far did it get? |
| Resume | What do I do first? How do I open it? What is still running? What is dangerous? |
| Features | What works, what only exists as code, what is half-done? |
| History | What happened when, what was decided and why, what went wrong? Told so that someone new to the project can follow. |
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

This is a longer job with questions and approvals. It covers setup, architecture, deploy and rollback, releases, and a ledger of the accounts, domains and keys that keep the app alive. Then it follows the README in a fresh clone and checks every procedure against the code. It writes the steps down; it does not deploy, restore, submit or change a secret.

### Check a record on its own

```sh
python3 -B skills/app-closeout/scripts/docs_check.py --home ../my-app --report docs/project-report.md
```

It finds missing sections and evidence, unknown commits, broken links, personal data and secrets, and prints a code, file and line, never the value. Without `--report`, it checks the operating documents listed in the README's "App docs" table.

## Results

- **Real projects.** On two stopped apps of 246 and 312 commits, it found the reason for stopping, the half-done work and what was still running. On one it pointed to a branch of 15 files that had never been pushed. Checking against the sources still turned up mistakes, such as a test failure that a later run no longer showed.
- **Secrets.** In four early runs, a planted key reached the conversation twice. Since the skill reads history only through [a script that scans first](skills/app-closeout/scripts/survey.py), it was one of six: that agent printed the full log in the same command that opened the skill, before it had read the rule.
- **What it did not show.** On a small sample app, agents resumed equally well with and without the record. Its value is a page you can read yourself.

The author read these runs; they were not scored blind. [All results, methods and limits](docs/results.md).

**Agents.** The project record is tested in Claude Code. The operating documents were also run in Codex, Grok Build and Antigravity CLI. The installer supports Gemini CLI too, but no run was possible there.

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
