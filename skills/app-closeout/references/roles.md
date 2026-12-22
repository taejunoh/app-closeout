# Document roles

An app needs five roles filled, not five particular files. Each role is a list of questions. Every question ends as an answer, a link to the answer, or `**Unverified:** reason`.

## Questions

**README**, one per repository
- What does the app do, and for whom?
- Which commands install, run, test and build it on a new computer?
- Which environment variables does it read, and what is each for?
- Which other repositories must sit beside it, and where?
- Where are the other documents?

**Architecture**, home repository, default `docs/architecture.md`
- How do the clients, server, database and outside services connect? One diagram at container level is enough.
- What are the main kinds of data, and where does each live?
- What are the known risks and technical debts?
- Where are important decisions recorded?

**Operations**, home repository, default `docs/runbook.md`
- How is each part deployed, and what triggers it?
- How is each part rolled back?
- Where are backups, how long are they kept, and how is one restored?
- Where do logs, health checks and alerts appear, and who receives alerts?
- What breaks when each outside service is down, and what should be done?
- How is each secret rotated, what must be updated with it, and what must restart to load it?
- When people pay: who the customers are and where that list lives, how they get what they bought, and how cancellations, refunds and failed payments are handled?
- When the app is stopped: the questions in [retired.md](retired.md).

**Release**, one per repository that ships to a store or registry, or has a manual release, default `docs/release.md`
- How is the version raised?
- Which steps build, sign and submit it?
- How is a bad release paused, replaced or rolled back?
- What has blocked review before, or is likely to?

**Assets**, home repository, default `docs/assets.md`
- Which accounts, domains, keys, store listings and paid services keep the app alive?
- Who holds each one, and when does it renew?

Fields and privacy rules for Assets are in [ledger.md](ledger.md).

## Mapping roles to files

- A tracked file that already answers most of a role's questions **is** that role's file, whatever its name. Add the missing answers there. Create the default file only when no tracked file fits.
- One file may fill several roles. When it does, list it in each row.
- An untracked or gitignored file does not exist for a new reader. Leave it unopened, list links to it as wrong lines, and find its facts in tracked files or ask the owner.
- Progress logs and session handoffs are linked, not extended.
- State each fact once and link to it from elsewhere.
- Keep existing sentences.

With several repositories, the **home repository** is the one that owns the backend. It holds Architecture, Operations and Assets for the whole app. Every other repository keeps its own README and Release file, plus one line linking to the home README.

## App docs table

Put this in the home README. The heading contains `App docs` and the table comes first under it.

```md
## App docs

| Role | Files |
|---|---|
| README | [Web](README.md), [Mobile](https://github.com/acme/notes-mobile/blob/HEAD/README.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
| Operations | [docs/runbook.md](docs/runbook.md) |
| Release | [Mobile](https://github.com/acme/notes-mobile/blob/HEAD/docs/releasing.md) |
| Assets | [docs/assets.md](docs/assets.md) |
```

- One row per role. In Korean documents use README, 구조, 운영, 출시, 자산.
- Every role needs a file, except Release when no repository has anything to release. Its row then says `Not needed: reason` (`필요 없음: 이유`) and has no link, for example "Not needed: deploys on push, no store or registry".
- Relative links point into the home repository. Other repositories use `blob/HEAD/` URLs.
- The first link per repository in a row is its primary file for that role.

## Marker lines

Write markers in English in every language, each on its own line with a blank line around it.

```md
Last checked: 2026-01-15, commit `1a2b3c4`

Last run: never recorded
```

- `Last checked` appears once near the top of each primary Architecture, Operations and Release file.
- `Last run` appears under every deploy, rollback, restore, restart and closing procedure. Write `Last run: never recorded`, or a date with an optional note, such as `Last run: 2026-01-15, note`. Use a date only when a record of that run exists.
- `**Unverified:** reason` marks an exception where it occurs, written exactly like that with the reason on the same line. Unmarked sentences claim to be checked. A checked absence, such as "no decision records exist in the repositories", is a fact and needs no marker.
- `Last run: never recorded` already says there is no record. Add no second sentence for it.
- When no procedure exists for a rollback, restore or bad release, draft one from the code instead of leaving the section empty.
- A procedure pieced together from code that nobody has run is `**Unverified:** written from code, never run`.
