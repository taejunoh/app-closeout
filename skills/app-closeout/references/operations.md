# Operating documents

Write these when the owner asks for operating documents, a runbook or an asset ledger, or says yes to them. The goal: a **stranger** holding only fresh clones can deploy the app, fix it and roll it back. This path asks questions and waits for approvals, unlike the project record.

Every fact without evidence is written as `**Unverified:** reason`. An honest gap is a good result, and a confident guess is the worst one.

Deploys, rollbacks, restores, store submissions, secret changes, and stopping or deleting services and data are the owner's to run. Record their steps. Look outside the repositories only as step 4 allows, or as retired.md allows when the owner asks you to stop the app. A README command runs only in step 6, after approval.

## 1. Scope

Run the survey script in SKILL.md first. If Gitleaks was missing or failed, say so before reading, and ask whether any file or commit message holds a password or key. Leave out what they name. Wait for the answer.

If the app or one of its environments is stopped or about to be, also read [retired.md](retired.md) and follow it through every step.

Read [roles.md](roles.md). List every repository with its remote (strip any credentials from the URL), visibility and current commit. Look for siblings the code refers to, such as `file:../name` dependencies, and ask about any you were not given. Look at remote branches as well: backups and live data sometimes sit outside the default branch. Pick the home repository as roles.md defines it. If none or several fit, propose one.

Done when each repository was surveyed or the owner answered instead, each has all three facts or "unknown", and the owner has confirmed the home repository or will in step 4.

## 2. Inspect

Read [ledger.md](ledger.md). For each role question and ledger row, find the evidence in tracked files: manifests, app and build configuration, CI workflows, migrations, scheduled jobs, existing documents.

- **Environment variables:** search with `git grep`, then follow every helper that reads one by name. Include CI and hosting configuration. Compare the list with what the documents mention.
- **Documented commands:** compare each with the manifest that defines it.
- **Links:** compare each target with `git ls-files`. A gitignored target is missing for a stranger.
- **Dates:** note every renewal or expiry. One within 60 days is a to-do.
- **Exposed data:** note personal or secret data in tracked files by path and kind. Include what the survey found in the Git history. A removed key still counts until someone confirms it was replaced. Commit author emails and data on other branches become public with the repository, so note them once as a kind.
- **Command flags:** check a flag against the tool's own `--help` when that needs no sign-in. Two documents that disagree are not evidence for either.

Done when every question and row has evidence or sits on the ask list, and every variable name found is listed.

## 3. Map

Show the owner one table: role, file, what will be added. Keep it proportionate: a small app may need one or two new files, and a short Architecture section fits in the README. Under it, list existing lines that are wrong, each with evidence and the proposed replacement.

Above the table, put anything that could hurt users, money or data now, including risks in the code. Say whether you verified or inferred each. Fixing code is separate work: record the risk and leave the code alone.

Done when every role has a file and every wrong line has evidence. Approval comes in step 4.

## 4. Ask

In the same message, ask at most 10 questions, only those the repositories cannot answer. Rank by what would hurt most if the owner disappeared: who holds the signing keys, how a backup is restored, who else can open the password manager, who holds each account, what renews when. Always ask who else can open the password manager. Gaps beyond the ten become Unverified. Number the questions and let each be answered in a word or two. Leave out blanks and reply templates, because they come back unfilled.

When a hosting service's own state would settle a question, such as whether it runs or when it last backed up, list the exact commands that only read it and ask to run them. Leave out any that print variables or connection strings, and any request to the app or its database that could wake it. Record the answers as `console: name`. Then stop and wait.

Done when the owner has approved the map and line fixes, and answered. If a reply leaves the most damaging question unanswered or its choices unpicked, ask that one again, alone, once. "I don't know" becomes Unverified. Write that the owner does not know only about what you asked. For a question left open write "asked DATE, no answer yet", and for the rest "not found in the repositories".

## 5. Write

Fill the gaps in the mapped files, following the formats in both references. Add; change existing lines only where approved. When steps move to another file, replace them with a link, so each step lives in one place. Create the App docs table in the home README and the link home from every other repository. Record exposed data among the risks in Architecture, by path and kind. For every rollback, name the oldest version that is still safe: going back past a security fix, a paywall or a migration can undo it. Leave all changes uncommitted.

Done when every role question and applicable ledger row is answered, linked or Unverified.

## 6. Verify

Test the README as a stranger, only in repositories the owner trusts. Ask for two separate approvals, showing the exact commands for each: **install, test and build** (uses the network and runs package scripts), and **start the app** (opens a local port and runs until stopped). Run a command only when its own group was approved.

1. For each repository, make a separate temporary parent folder and clone the local repository into it at the commit from step 1, keeping the original folder name so `file:../name` paths work. Add a sibling to that parent only when the README says to.
2. Copy the new and changed documents into the clones.
3. Run only what the README says, including commands you added in step 5, with a temporary `HOME` and a minimal environment. Keep proxy variables and `PATH`. When the sandbox or network blocks a check, report it as blocked, not failed, and give the owner the command.
4. If a README command is wrong, show the owner the correction and the new command. After a yes, fix it and restart from a new clone. If the code itself fails, leave it, record the failure and report the level reached.

Report the highest level each repository reached:

| Level | Reached when | Does not show |
|---|---|---|
| L1 | Install succeeds | That the code works |
| L2 | Tests and build pass | That the app starts or reaches real services |
| L3 | The app starts and its first screen or health check responds | That each feature works |

Try L3 when starting was approved and needs no real secrets, then stop what you started. Otherwise give the owner the start command and what they should see. Native device builds stay with the owner unless they ask; without one, report "install, tests and type check" instead of L2. An app without a build step reaches L2 on tests alone; say so. An empty or error state reached without real data is not L3: name what was on the screen.

Then check the documents. `S` is the folder SKILL.md is in. Add one `--repo` for each repository other than the home one.

```sh
python3 -B "$S/scripts/docs_check.py" --home HOME_REPO --repo OTHER_REPO
```

It needs Python 3.10+ and Git, and uses Gitleaks when installed. Exit 0 means no errors, 1 means errors, 2 means it could not run. Repositories passed with `--repo` need a GitHub origin. If one has none, or the run exits 2, fix the cause or leave that repository out, and report what went unchecked. The checker prints a code, file and line, never the value. Fix each error with the truth: find the evidence, or mark the row or line Unverified. A source, date or `Last run` is written only when it happened. Existing lines still need approval. Report what stays, including `GITLEAKS_NOT_RUN`, and mention warnings.

Then **fact-check** every procedure, command, date and cause-and-effect sentence you wrote or changed against the code and scripts, as if someone else had written it. Use a fresh agent when one is available. Rank by the harm of following a wrong line, and look for steps that run in the wrong order, undo a later fix, hard-code the production project, overwrite live data without saving it first, or change a setting without the restart that loads it. This check is reading: running the app or its server, even from a short script or by a helper agent, needs the start approval.

Finally, reread every changed document once for what the script cannot see: plain passwords, and statements without evidence.

Done when each repository has a level or a reason it has none, the checker exits 0 or every remaining error is in the report with its reason, and every fact-check finding is fixed or reported.

## 7. Report

Give three short lists that match the documents: **confirmed**, **unverified**, and **owner to-dos** with the most damaging gap first. If nobody else can open the password manager, that comes first. Include each verification level with what it does not show, exposed data by path and kind, renewals within 60 days, and the next renewal date.

Apply the push rule in SKILL.md.
