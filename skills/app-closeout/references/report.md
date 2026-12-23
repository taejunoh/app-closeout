# Project record

The reader has **never seen this project**: the owner after six months, someone they show it to, or an agent told "read this and continue". The whole file is at most 1,300 words, or 6,000 characters in Korean; a small app needs one page. Make room by choosing fewer items, not by clipping sentences.

## Writing for a stranger

- **Tell it in order:** how things were, what went wrong or was missing, what was done and what changed. Two to four full sentences per decision or problem.
- **A title is a sentence that makes sense alone.** "We mark a short outage as unknown, not as broken", not "Transient responses are inconclusive".
- **Explain a name at its first use:** another product, an outside service, a stage name. "Postbox, the owner's own mail service".
- **Say what happened, not the code's word for it.** Status codes, result names, branch names and issue numbers go into evidence lines, table cells or to-dos, not into the story.
- **Simpler, never stronger.** Keep the condition, the number's limits and "proposed" or "not recorded". Write "so" or "because" only when the record makes that link. A rewrite for clarity gets checked against the sources again.
- Say once who "the owner" is.
- Plain sentences, no first person outside quotes, no praise, no closing thoughts, no commit counts as achievements.

## Where it goes

`docs/project-report.md`, one per app, in the repository that owns the backend. If a tracked file already is such a record, use it.

- **Several repositories, not equally public:** put it in the most closed one: private, then unknown, then public. Do not link it from a public README. Say in chat where it is.
- **A repository is mentioned but not given:** list it as not read. Do not search the computer for it.
- **The record exists already:** rewrite At a glance, Resume and Features. Keep History, and add "Resumed" and "Paused again" as timeline rows. Remove an old line only when evidence disproves it, and say so in chat.

README line: "Paused project. To pick it up again, start with [the project record](docs/project-report.md)." Use the real state.

## Template

Use these five headings, in this order. In Korean: 한눈에, 다시 시작하기, 기능 상태, 지나온 과정, 찾아보기.

```md
# NAME project record

## At a glance

Two or three sentences: what the app does, for whom, and how someone would use it.

- **State:** Paused. Last work 2026-01-15
- **Why it stopped:** the reason and its source, or Not recorded
- **How far:** what was reached, such as the last release
- **Screens:** up to 3 images, or None

## Resume

Before continuing, check what changed after the base commit under Where to look.

**Unsaved work:** None

### First to-dos

1. What to do, in which file, on which branch. Done when: a result anyone can see

### Open it locally

Commands from the README. Not run while writing this. Last recorded run: the date and result, when there is one.

### State now

What is on, off or not checked, and where the data is

### Turn the service back on

Never run. A link to the steps, or the steps, or Not needed

### Careful

- Whatever can delete data, send messages, cost money or deploy

## Features

| Feature | State | Where | Evidence |
|---|---|---|---|
| Sign in | Works | `src/auth.js` | `test/auth.test.js` |

## History

| When | What happened | Evidence |
|---|---|---|
| 2025-10 | First release | tag `v1.0.0` |

### Key decisions

**1. What was chosen, as a full sentence**

How it was before or what else was possible, why this was chosen, and what changed.

Evidence: `1a2b3c4`

### Hard problems

**1. What went wrong, as a full sentence**

What was being tried, what happened, why, and how it was solved.

Evidence: #12

### Results and open problems

**Results:** releases, passing runs, recorded numbers

**Still open:** failing or skipped tests, unresolved incidents

## Where to look

- Code, design documents, operating documents, account list
- Read: how many commits and pull requests, and from when. Not read: what was left out and why
- Base commit: `1a2b3c4`
```

Korean labels: 저장 안 된 작업, 먼저 할 일, 내 컴퓨터에서 열기, 지금 상태, 서비스 다시 켜기, 조심할 것, 중요한 결정, 막혔던 문제, 결과와 남은 문제, 근거:, 결과:, 남은 문제:, 기준 커밋:. For another repository write `Base commit (repo-name): ` and its hash. Each decision and problem has an evidence line and each table row an evidence cell.

## Survey

Go in this order. Read bodies only for candidates, never the whole log. At a limit, stop and write the coverage under Where to look.

| Source | Limit per app |
|---|---|
| Documents: README, specs, plans, decision records, changelog, handoffs | 12, headings first |
| Commit bodies | 40 |
| Pull request titles / bodies | 200 / 20 |
| Diffs | 15 |

The survey script lists the candidates: unsaved work, tags, subjects, commits that give a reason, reverts, pull requests and issues. Read the chosen ones with `--show`.

- **Uncommitted changes and stashes:** `--show worktree stash:0`. List untracked files by name only, except a document whose name says it holds the current state, such as a shutdown plan, a handoff or a status note: read it with `--show untracked:PATH`. It is often newer than anything committed.
- **Shallow clone:** say where the record begins.
- **Pull requests:** choose merged ones that explain a decision or a problem. The script withholds outside authors. If `gh` failed, continue from Git and say so.

## At a glance

- **State:** the request comes first, then tracked documents. *Shut down* and *Finished* need one of them to say so; a release alone does not. Everything else is *Paused*.
- **Last work:** the last commit that changed more than documents. It is not the stop date.
- **Why it stopped:** the request or a document, never a guess from the last commits.
- **Screens:** only images tracked in the same repository, linked, with the month of their last commit. Open each one first and skip any with a real name, email, account, message or place. With no image, name up to 6 main screens from the routes.

## Features

| State | Needs |
|---|---|
| Works (됨) | A test that covers it, a release that names it, or a run record |
| Code only (코드만 있음) | Code, but nothing shows that it ran |
| Half-done (하다 멈춤) | Work that stopped midway |
| Not started (시작 안 함) | Only a plan or an issue |

Half-done work, strongest sign first: unsaved changes, stashes and unmerged branches; open pull requests and issues; unticked plan items; skipped tests and switched-off flags; TODO comments in recently changed files. Compare a ticked item with the code before believing it.

## First to-dos

One to three, in this order. Skip what does not apply.

1. Save work that exists only on this computer.
2. Continue the most recent half-done item: name the branch, the file, what exists, what is missing, and where its rules are written.
3. The next recorded item, such as a failing test.

Suggest no new features. If a key was exposed, do not write that here; write "Scan files, Git history, commit messages and pull requests for secrets, and replace what turns up", without saying where, and give the details in chat. An ordinary scan reads files only.

## State now and turning back on

- State what a document or the owner said, with its date. Otherwise write "Not checked. It may be running: check cost and scheduled jobs first."
- Operating documents with restart steps exist: link them and repeat nothing.
- None exist, and the app has a server, schedule or stored data: read everything that runs at startup or on a schedule, then write a short order from the **Restart** part of [retired.md](retired.md). Mark it as never run. Leave closing and deletion steps out.
- No server and no stored data: "Not needed".
- The app or its next step needs another project or service: say whether that one is running, from its own record or the owner, with the date. Otherwise "Not checked".
- Under **Careful**, name jobs that delete or send at startup, and whether a push deploys.

## History

- **Timeline:** up to 10 rows, one per milestone. Months, and exact days only for releases and stops. A gap is "Not recorded".
- **Decision, up to 3:** the choice is visible in code or a document, a real alternative was named or replaced, and it shaped the app or was costly to undo.
- **Problem, up to 3:** an incident is recorded, a fix was reverted, or the same symptom was fixed twice. Many commits alone do not make a problem.
- **Reasons in commit messages** are often written by agents. Compare each with its diff. When they disagree, describe the diff and drop the reason. Mark a reason written down later as such.
- **Cause:** write it only when the record states it and the diff fits, a test shows it, or the owner said so. Otherwise give the order of events only.
- **Fixed** needs a test, a run record or the owner.
- **Still open:** before listing a problem, look for a later pull request, run or document that solved or changed it. Give the date of the newest one.
- **No reason on record:** leave the decision out, unless a newcomer would ask about it. Then say in the text that the reason is not recorded. Never supply a likely rejected option.

## Privacy

Write as if the file will be public. Leave out names of contributors and customers, emails, reviewer messages, home folder paths, and user or revenue numbers.
