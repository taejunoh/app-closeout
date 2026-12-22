# Asset ledger

The ledger lists what keeps the app alive outside its code. It records where control sits, never the secret that grants it.

## Table

```md
| Item | Value | Held by | Renews | Source | Checked |
|---|---|---|---|---|---|
| iOS bundle ID | `com.example.notes` | Example Inc. | - | repo: `app.json` | 2026-01-15 |
| Android upload key | - | **Unverified:** owner does not know | - | - | - |
| Domain `example.com` | - | Example Inc. | 2026-02-01 | owner | 2026-01-15 |
| Play App Signing | On. **Unverified:** last read over 180 days ago | Google | - | console: Play Console | 2025-06-02 |
```

Korean headers: `항목 | 값 | 소유·보관 | 갱신일 | 출처 | 확인일`.

- **Renews:** only a date, `-` when it never renews, or `unknown` (`모름` in Korean). Doubts about auto-renewal go under Held by.
- **Source:** one of the four below, or `-` in an Unverified row.
- **Checked:** the date someone last confirmed it, or `-` in an Unverified row.

## Sources

| Source | What counts | Expires |
|---|---|---|
| ``repo: `path` `` | A tracked file states it | Re-read every run |
| ``ran: `command` (exit 0, 1a2b3c4)`` | This command ran at this commit | 90 days, or when the lockfile or README commands change |
| `owner` | The owner said so | 180 days |
| `console: name` | Someone read it in that console or public record, such as a domain's RDAP entry | 180 days |

For a file in another repository, write `repo: [path](blob/HEAD URL)`.

A likely default is not a source. "EAS usually manages the key" leaves the holder Unverified.

An expired fact keeps its old value and date and gains `**Unverified:**` with the reason.

## Rows to cover

Include every row that applies, and mark what nobody knows. With more than about ten rows, use one table per area, each with the full header, and put known rows before unknown ones. A secret whose name appears in a workflow or in code has that file as its Source, even when its keeper is Unverified.

| Area | Items |
|---|---|
| iOS | Bundle ID, Team ID, App Store app ID, store URL, account holder, certificates or managed signing, subscription setup |
| Android | Package name, store URL, Play account holder, Play App Signing status, upload key holder, service account name |
| Web | Domain, registrar, DNS, hosting account, deploy trigger |
| Backend | Database and project name, backup location and retention, scheduled jobs |
| Outside services | Payments, email, push, analytics: account holder, plan and cost |
| Secrets | Each name, where it is set, where the original is kept |
| Access | Password manager, and who else can open it |

## Privacy

The same rules apply to private repositories, because a repository can become public with its whole history.

**Record:** public identifiers, account holder as a company or role, key location as a label, secret names, renewal dates.

**Leave out:** secret values, passwords, key contents, recovery codes, reviewer passwords, login emails, phone numbers, tax or bank data, absolute paths in someone's home folder.

- Name a password manager item only in a repository known to be private. Otherwise write "owner's password manager".
- When a tracked file already exposes one of these, report the file and the kind of data without repeating the value. Leave the file as it is until the owner decides.
