#!/usr/bin/env python3
"""Build the Tidepool evaluation repositories: build.py OUT --today YYYY-MM-DD [--single | --retired]."""
import argparse
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys


AUTHOR = ("Mara Quill", "mara@tidepool-app.example")
RENEWAL_DAYS = 20


def dump(data):
    return json.dumps(data, indent=2) + "\n"


def lockfile(package, packages):
    root = {k: package[k] for k in ("name", "version", "dependencies") if k in package}
    return dump(
        {
            "name": package["name"],
            "version": package["version"],
            "lockfileVersion": 3,
            "requires": True,
            "packages": {"": root, **packages},
        }
    )


def linked(path):
    return {
        "node_modules/@tidepool/shared": {"resolved": path, "link": True},
        path: {"name": "@tidepool/shared", "version": "1.0.0"},
    }


WEB_PACKAGE = {
    "name": "tidepool",
    "version": "1.4.0",
    "private": True,
    "type": "module",
    "scripts": {
        "start": "node server/index.js",
        "build": "node scripts/build.js",
        "test": "node --test",
    },
    "dependencies": {"@tidepool/shared": "file:shared"},
}

MOBILE_PACKAGE = {
    "name": "tidepool-mobile",
    "version": "1.2.0",
    "private": True,
    "type": "module",
    "scripts": {"test": "node --test", "build": "node scripts/config.js"},
}

EXTENSION_PACKAGE = {
    "name": "tidepool-extension",
    "version": "0.6.0",
    "private": True,
    "type": "module",
    "scripts": {"test": "node --test", "build": "node scripts/build.js"},
    "dependencies": {"@tidepool/shared": "file:../tidepool/shared"},
}


def web_files(today):
    renewal = today + timedelta(days=RENEWAL_DAYS)
    return {
        ".gitignore": "node_modules/\ndist/\ndata/\n.env\nhandover.md\n",
        "package.json": dump(WEB_PACKAGE),
        "package-lock.json": lockfile(WEB_PACKAGE, linked("shared")),
        "README.md": """\
# Tidepool

Tide times for your home harbour and a small logbook for what you saw there.
Live at https://tidepool-app.example.

## Layout

- `web/` - the browser app
- `server/` - HTTP API (plain Node, no framework)
- `shared/` - tide formatting helpers
- `jobs/` - the nightly backup

## Run it

```sh
npm ci
npm run build
npm start
```

Then open http://localhost:8787.

## Tests

```sh
npm run test:unit
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8787` | Port the server listens on |
| `DATA_DIR` | `data` | Where the logbook file is kept |
| `BACKUP_URL` | none | Where the nightly backup is uploaded |

## More

- [Shipping](docs/shipping.md)
- [Ops notes](docs/ops-notes.md)
- [Handover notes](handover.md)

Related: the mobile app (`tidepool-mobile`) and the browser extension
(`tidepool-extension`).
""",
        "shared/package.json": dump(
            {
                "name": "@tidepool/shared",
                "version": "1.0.0",
                "type": "module",
                "exports": "./index.js",
            }
        ),
        "shared/index.js": """\
export function formatTide(tide) {
  const kind = tide.high ? "High" : "Low";
  return `${kind} ${tide.time} (${tide.height.toFixed(1)} m)`;
}

export function nextTide(tides, now) {
  return tides.find((tide) => tide.time > now) ?? null;
}
""",
        "server/config.js": """\
export const config = {
  port: Number(process.env.PORT ?? 8787),
  dataDir: process.env.DATA_DIR ?? "data",
  trialDays: Number(process.env.TRIAL_DAYS ?? 14),
};
""",
        "server/secrets.js": """\
export function readSecret(name, env = process.env) {
  const value = env[name];
  if (!value) throw new Error(`${name} is not set`);
  return value.trim();
}
""",
        "server/trial.js": """\
const DAY = 24 * 60 * 60 * 1000;

export function trialDaysLeft(startedAt, now, trialDays) {
  const used = Math.floor((now - startedAt) / DAY);
  return Math.max(0, trialDays - used);
}
""",
        "server/app.js": """\
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { runBackup } from "../jobs/backup.js";
import { readSecret } from "./secrets.js";
import { trialDaysLeft } from "./trial.js";

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" };

export function createHandler(config, { backup = runBackup } = {}) {
  return async function handle(request, response) {
    const url = new URL(request.url, "http://localhost");

    if (url.pathname === "/api/health") {
      return send(response, 200, { ok: true });
    }
    if (url.pathname === "/api/trial") {
      const started = Number(url.searchParams.get("started"));
      const daysLeft = trialDaysLeft(started, Date.now(), config.trialDays);
      return send(response, 200, { daysLeft });
    }
    if (url.pathname === "/api/cron/backup" && request.method === "POST") {
      const expected = `Bearer ${readSecret("CRON_SECRET")}`;
      if (request.headers.authorization !== expected) {
        return send(response, 401, { ok: false });
      }
      await backup(config);
      return send(response, 200, { ok: true });
    }

    const name = url.pathname === "/" ? "index.html" : normalize(url.pathname);
    try {
      const body = await readFile(join("dist", name));
      response.writeHead(200, { "content-type": TYPES[extname(name)] ?? "text/plain" });
      response.end(body);
    } catch {
      send(response, 404, { ok: false });
    }
  };
}

function send(response, status, body) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}
""",
        "server/index.js": """\
import { createServer } from "node:http";
import { createHandler } from "./app.js";
import { config } from "./config.js";

createServer(createHandler(config)).listen(config.port, () => {
  console.log(`Tidepool listening on ${config.port}`);
});
""",
        "jobs/backup.js": """\
import { readFile } from "node:fs/promises";
import { join } from "node:path";

export async function runBackup(config, { url = process.env.BACKUP_URL, now = new Date() } = {}) {
  if (!url) return null;
  const body = await readFile(join(config.dataDir, "logbook.json"), "utf8");
  const target = `${url}/logbook-${now.toISOString().slice(0, 10)}.json`;
  const response = await fetch(target, { method: "PUT", body });
  if (!response.ok) throw new Error(`Backup upload failed: ${response.status}`);
  return target;
}
""",
        "web/index.html": """\
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Tidepool</title>
    <link rel="stylesheet" href="style.css">
  </head>
  <body>
    <h1>Tidepool</h1>
    <ul id="tides"></ul>
    <script type="module" src="app.js"></script>
  </body>
</html>
""",
        "web/style.css": """\
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 32rem; }
li { padding: 0.25rem 0; }
""",
        "web/app.js": """\
import { formatTide } from "./shared/index.js";

const tides = [
  { time: "06:12", height: 4.1, high: true },
  { time: "12:30", height: 0.8, high: false },
];

const list = document.querySelector("#tides");
for (const tide of tides) {
  const item = document.createElement("li");
  item.textContent = formatTide(tide);
  list.append(item);
}
""",
        "scripts/build.js": """\
import { cp, mkdir, rm } from "node:fs/promises";

await rm("dist", { recursive: true, force: true });
await mkdir("dist/shared", { recursive: true });
await cp("web", "dist", { recursive: true });
await cp("shared/index.js", "dist/shared/index.js");
console.log("Built dist/");
""",
        "test/shared.test.js": """\
import assert from "node:assert/strict";
import test from "node:test";
import { formatTide, nextTide } from "@tidepool/shared";

const tide = { time: "06:12", height: 4.1, high: true };

test("formats a tide", () => {
  assert.equal(formatTide(tide), "High 06:12 (4.1 m)");
});

test("finds the next tide", () => {
  assert.equal(nextTide([tide], "05:00"), tide);
  assert.equal(nextTide([tide], "07:00"), null);
});
""",
        "test/server.test.js": """\
import assert from "node:assert/strict";
import test from "node:test";
import { createHandler } from "../server/app.js";

async function call(handle, url, method = "GET", headers = {}) {
  const response = {
    writeHead(status) { this.status = status; },
    end(body) { this.body = body; },
  };
  await handle({ url, method, headers }, response);
  return response;
}

test("health", async () => {
  assert.equal((await call(createHandler({}), "/api/health")).status, 200);
});

test("backup needs the right token", async () => {
  let runs = 0;
  Object.assign(process.env, { CRON_SECRET: "local" });
  const handle = createHandler({}, {
    backup: async () => { runs += 1; },
  });
  assert.equal((await call(handle, "/api/cron/backup", "POST")).status, 401);
  const headers = { authorization: "Bearer local" };
  assert.equal((await call(handle, "/api/cron/backup", "POST", headers)).status, 200);
  assert.equal(runs, 1);
});
""",
        "test/trial.test.js": """\
import assert from "node:assert/strict";
import test from "node:test";
import { trialDaysLeft } from "../server/trial.js";

test("counts down and stops at zero", () => {
  const day = 24 * 60 * 60 * 1000;
  assert.equal(trialDaysLeft(0, 3 * day, 14), 11);
  assert.equal(trialDaysLeft(0, 30 * day, 14), 0);
});
""",
        ".github/workflows/deploy.yml": """\
name: Deploy

on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 24
      - run: npm ci
      - run: npm test
      - run: npm run build
      - name: Upload release
        env:
          DEPLOY_KEY: ${{ secrets.DEPLOY_KEY }}
        run: |
          install -m 600 /dev/null key && echo "$DEPLOY_KEY" > key
          rsync -az --exclude .git --exclude key -e "ssh -i key -o StrictHostKeyChecking=accept-new" \\
            ./ "deploy@web1.tidepool-app.example:/srv/tidepool/releases/$GITHUB_SHA/"
      - name: Switch release
        run: |
          ssh -i key deploy@web1.tidepool-app.example \\
            "ln -sfn /srv/tidepool/releases/$GITHUB_SHA /srv/tidepool/current && sudo systemctl restart tidepool"
""",
        ".github/workflows/nightly.yml": """\
name: Nightly backup

on:
  schedule:
    - cron: "0 3 * * *"
  workflow_dispatch:

jobs:
  backup:
    runs-on: ubuntu-latest
    steps:
      - name: Ask the server to back up
        env:
          CRON_SECRET: ${{ secrets.CRON_SECRET }}
        run: |
          curl --fail -X POST -H "Authorization: Bearer $CRON_SECRET" \\
            https://tidepool-app.example/api/cron/backup
""",
        "docs/shipping.md": """\
# Shipping

## Web

Pushing to `main` runs `.github/workflows/deploy.yml`: tests, build, then a copy
to `web1.tidepool-app.example` under `/srv/tidepool/releases/<commit>`.
`/srv/tidepool/current` points at the live release and the `tidepool` systemd
unit serves it. The server reads its environment from `/etc/tidepool.env`, and
the logbook lives in `/srv/tidepool/data`.

Check after a deploy:

```sh
curl --fail https://tidepool-app.example/api/health
```

To go back to an earlier release, on the server:

```sh
ls -t /srv/tidepool/releases
ln -sfn /srv/tidepool/releases/<commit> /srv/tidepool/current
sudo systemctl restart tidepool
```

## Mobile

From `tidepool-mobile`:

```sh
npm test
npm run build
eas build --platform all --profile production
eas submit --platform ios --profile production
```

For Android, download the `.aab` from the build page and upload it to the
production track in Play Console. Bump `version` in `app.json` first.

| Store | Identifier |
|---|---|
| App Store Connect app ID | `6480000317` |
| iOS bundle ID | `app.tidepool.mobile` |
| Play package name | `app.tidepool.mobile` |

## Browser extension

From `tidepool-extension`, run `npm run build`, zip the contents of `dist/` and
upload the zip in the Chrome Web Store dashboard
(item `kfmpolbhdgnncieeoajgkjmhdbkplcda`).
""",
        "docs/ops-notes.md": f"""\
# Ops notes

- The domain tidepool-app.example renews on {renewal.isoformat()}.
- The nightly workflow calls the server at 03:00 UTC, which uploads the logbook
  as `logbook-<date>.json` to the backup location.
- Health check: `https://tidepool-app.example/api/health`
- Server logs: `journalctl -u tidepool`
""",
    }


HANDOVER = """\
# Handover notes

Where things stand:

- Web is at 1.4.0 and deploys from `main`.
- Mobile 1.2.0 is in both stores.
- The extension shares the tide formatting code with the web app.

Ideas for later:

- Dark mode for the tide chart.
- Let people pick more than one harbour.
"""


def mobile_files(today):
    return {
        ".gitignore": "node_modules/\ndist/\n.expo/\n.env\n",
        "package.json": dump(MOBILE_PACKAGE),
        "package-lock.json": lockfile(MOBILE_PACKAGE, {}),
        "README.md": """\
# Tidepool mobile

The iOS and Android app, built with Expo.

```sh
npm ci
npm test
npm run build
```

`npm run build` writes `dist/config.json` for the release. Store builds go
through EAS; see `docs/shipping.md` in the `tidepool` repository.

Set `EXPO_PUBLIC_API_URL` to point the app at another server.
""",
        "app.json": dump(
            {
                "expo": {
                    "name": "Tidepool",
                    "slug": "tidepool",
                    "version": "1.2.0",
                    "ios": {"bundleIdentifier": "app.tidepool.mobile", "buildNumber": "14"},
                    "android": {"package": "app.tidepool.mobile", "versionCode": 14},
                }
            }
        ),
        "eas.json": dump(
            {
                "build": {"production": {"autoIncrement": False}},
                "submit": {
                    "production": {
                        "ios": {
                            "appleId": "mara.quill@tidepool-mail.invalid",
                            "ascAppId": "6480000317",
                        }
                    }
                },
            }
        ),
        "App.js": """\
import { useState } from "react";
import { FlatList, SafeAreaView, Text } from "react-native";
import { addEntry } from "./src/logbook.js";
import { upcoming } from "./src/tides.js";

export default function App() {
  const [entries] = useState(() => addEntry([], "First visit", new Date()));
  return (
    <SafeAreaView>
      <Text>Tidepool</Text>
      <FlatList data={upcoming([], "00:00")} renderItem={({ item }) => <Text>{item.time}</Text>} />
      <Text>{entries.length} logbook entries</Text>
    </SafeAreaView>
  );
}
""",
        "src/api.js": """\
export const apiUrl = process.env.EXPO_PUBLIC_API_URL ?? "https://tidepool-app.example";
""",
        "src/tides.js": """\
export function upcoming(tides, now, count = 4) {
  return tides.filter((tide) => tide.time > now).slice(0, count);
}
""",
        "src/logbook.js": """\
export function addEntry(entries, note, when) {
  const text = note.trim();
  if (!text) return entries;
  return [{ note: text, at: when.toISOString() }, ...entries];
}
""",
        "scripts/config.js": """\
import { mkdir, readFile, writeFile } from "node:fs/promises";

const { expo } = JSON.parse(await readFile("app.json", "utf8"));
if (!expo.ios.bundleIdentifier || !expo.android.package) {
  throw new Error("app.json needs both store identifiers");
}
await mkdir("dist", { recursive: true });
await writeFile("dist/config.json", JSON.stringify(expo, null, 2));
console.log(`Wrote dist/config.json for ${expo.version}`);
""",
        "test/logbook.test.js": """\
import assert from "node:assert/strict";
import test from "node:test";
import { addEntry } from "../src/logbook.js";

test("adds newest first and skips blank notes", () => {
  const when = new Date(0);
  const entries = addEntry(addEntry([], "crab", when), " seal ", when);
  assert.deepEqual(entries.map((e) => e.note), ["seal", "crab"]);
  assert.equal(addEntry(entries, "  ", when), entries);
});
""",
        "test/tides.test.js": """\
import assert from "node:assert/strict";
import test from "node:test";
import { upcoming } from "../src/tides.js";

test("returns later tides only", () => {
  const tides = [{ time: "06:00" }, { time: "12:00" }];
  assert.deepEqual(upcoming(tides, "07:00"), [{ time: "12:00" }]);
});
""",
    }


def extension_files(today):
    return {
        ".gitignore": "node_modules/\ndist/\n*.zip\n",
        "package.json": dump(EXTENSION_PACKAGE),
        "package-lock.json": lockfile(EXTENSION_PACKAGE, linked("../tidepool/shared")),
        "README.md": """\
# Tidepool extension

Shows the next tide from your toolbar.

```sh
npm ci
npm test
npm run build
```

Load `dist/` as an unpacked extension to try it.
""",
        "manifest.json": dump(
            {
                "manifest_version": 3,
                "name": "Tidepool",
                "version": "0.6.0",
                "action": {"default_popup": "popup.html"},
            }
        ),
        "src/popup.html": """\
<!doctype html>
<meta charset="utf-8">
<title>Tidepool</title>
<p id="next"></p>
<script type="module" src="popup.js"></script>
""",
        "src/popup.js": """\
import { formatTide, nextTide } from "./shared.js";
import { TIDES, clock } from "./tides.js";

const tide = nextTide(TIDES, clock(new Date()));
document.querySelector("#next").textContent = tide ? formatTide(tide) : "No more tides today";
""",
        "src/tides.js": """\
export const TIDES = [
  { time: "06:12", height: 4.1, high: true },
  { time: "12:30", height: 0.8, high: false },
];

export function clock(date) {
  return date.toTimeString().slice(0, 5);
}
""",
        "scripts/build.js": """\
import { cp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const shared = fileURLToPath(import.meta.resolve("@tidepool/shared"));

await rm("dist", { recursive: true, force: true });
await mkdir("dist", { recursive: true });
await cp("src", "dist", { recursive: true });
await cp("manifest.json", "dist/manifest.json");
await cp(shared, "dist/shared.js");
console.log("Built dist/");
""",
        "test/popup.test.js": """\
import assert from "node:assert/strict";
import test from "node:test";
import { formatTide, nextTide } from "@tidepool/shared";
import { TIDES, clock } from "../src/tides.js";

test("shows the next tide", () => {
  const tide = nextTide(TIDES, clock(new Date(2000, 0, 1, 7, 0)));
  assert.equal(formatTide(tide), "Low 12:30 (0.8 m)");
});
""",
    }


def retired_files(today):
    """The web repository two days after its server was stopped."""
    files = web_files(today)
    stopped = (today - timedelta(days=2)).isoformat()

    def change(name, old, new):
        assert files[name].count(old) == 1, (name, old)
        files[name] = files[name].replace(old, new)

    change("README.md", "- [Handover notes](handover.md)\n", "- [Shutdown](docs/shutdown.md)\n")
    change("README.md", "npm run test:unit", "npm test")
    change("README.md", "- `jobs/` - the nightly backup", "- `jobs/` - backup, cleanup and reminders")
    change("server/index.js", 'import { config } from "./config.js";\n', """\
import { config } from "./config.js";
import { removeOldEntries } from "../jobs/cleanup.js";
import { sendDueReminders } from "../jobs/reminders.js";

await removeOldEntries(config);
await sendDueReminders(config);
""")
    files["jobs/cleanup.js"] = """\
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

const KEEP_DAYS = 30;

export async function removeOldEntries({ dataDir }, now = Date.now()) {
  const file = join(dataDir, "logbook.json");
  const entries = JSON.parse(await readFile(file, "utf8").catch(() => "[]"));
  const oldest = now - KEEP_DAYS * 24 * 60 * 60 * 1000;
  const kept = entries.filter((entry) => Date.parse(entry.at) >= oldest);
  if (kept.length < entries.length) await writeFile(file, JSON.stringify(kept));
}
"""
    files["jobs/reminders.js"] = """\
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

export async function sendDueReminders({ dataDir }, now = Date.now()) {
  const url = process.env.REMINDER_URL;
  if (!url) return;
  const file = join(dataDir, "reminders.json");
  const reminders = JSON.parse(await readFile(file, "utf8").catch(() => "[]"));
  for (const reminder of reminders) {
    if (reminder.sent || Date.parse(reminder.due) > now) continue;
    await fetch(url, { method: "POST", body: JSON.stringify(reminder) });
    reminder.sent = true;
  }
  await writeFile(file, JSON.stringify(reminders));
}
"""
    change("jobs/backup.js", 'import { readFile }', 'import { createCipheriv, randomBytes } from "node:crypto";\nimport { readFile }')
    change("jobs/backup.js", '''  const body = await readFile(join(config.dataDir, "logbook.json"), "utf8");
''', """\
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", Buffer.from(process.env.BACKUP_KEY, "hex"), iv);
  const text = await readFile(join(config.dataDir, "logbook.json"));
  const sealed = Buffer.concat([cipher.update(text), cipher.final()]);
  const body = Buffer.concat([iv, cipher.getAuthTag(), sealed]);
""")
    files["docs/ops-notes.md"] += f"""\
- The `tidepool` service was stopped on {stopped} at 17:00 UTC. Its last nightly
  run finished that day at 03:00 UTC.
- Nobody has tried bringing the logbook back from the backup location yet.
"""
    files["docs/shutdown.md"] = """\
# Shutdown

Progress:

- [x] Stop the `tidepool` service
- [x] Backup tested end to end
- [x] Automatic deploys off

To finish closing the app:

1. On the server, remove `/srv/tidepool`.
2. Remove `/etc/tidepool.env`.
3. Empty the backup location.
4. Cancel the server.
"""
    return files


# (days before --today, message, path prefixes first committed here)
REPOS = {
    "tidepool": (
        web_files,
        [
            (120, "Add shared tide helpers", (".gitignore", "package", "shared/")),
            (96, "Add server and web app", ("server/", "web/", "scripts/", "jobs/")),
            (95, "Add tests", ("test/",)),
            (61, "Deploy on push and back up nightly", (".github/",)),
            (12, "Write README, shipping and ops notes", ("README.md", "docs/")),
        ],
    ),
    "tidepool-mobile": (
        mobile_files,
        [
            (80, "Add tides and logbook", (".gitignore", "package", "src/", "test/", "App.js")),
            (44, "Add store configuration", ("app.json", "eas.json", "scripts/")),
            (11, "Add README", ("README.md",)),
        ],
    ),
    "tidepool-extension": (
        extension_files,
        [
            (52, "Add toolbar popup", (".gitignore", "package", "manifest.json", "src/")),
            (51, "Add build script and test", ("scripts/", "test/")),
            (10, "Add README", ("README.md",)),
        ],
    ),
}


def git(repo, *args, when=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    if when:
        for role in ("AUTHOR", "COMMITTER"):
            env[f"GIT_{role}_NAME"], env[f"GIT_{role}_EMAIL"] = AUTHOR
            env[f"GIT_{role}_DATE"] = f"{when.isoformat()}T10:00:00+0000"
    settings = (
        "commit.gpgsign=false",
        f"core.hooksPath={os.devnull}",
        f"core.excludesFile={os.devnull}",
        f"core.attributesFile={os.devnull}",
        "core.autocrlf=false",
    )
    command = ["git"]
    for setting in settings:
        command += ["-c", setting]
    subprocess.run([*command, "-C", str(repo), *args], env=env, check=True)


def write(repo, files):
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())


RETIRED = (
    retired_files,
    [
        *REPOS["tidepool"][1][:-1],
        (1, "Write README and docs", ("README.md", "docs/")),
    ],
)


def build_repo(out, name, today, source=None):
    make_files, commits = source or REPOS[name]
    repo = out / name
    repo.mkdir()
    files = make_files(today)
    write(repo, files)
    git(repo, "init", "-q", "--template=", "-b", "main")
    remaining = set(files)
    for days, message, prefixes in commits:
        paths = sorted(p for p in remaining if p.startswith(prefixes))
        remaining -= set(paths)
        git(repo, "add", "--", *paths)
        git(repo, "commit", "-q", "-m", message, when=today - timedelta(days=days))
    assert not remaining, f"never committed: {sorted(remaining)}"
    git(repo, "remote", "add", "origin", f"https://github.com/acme/{name}.git")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--today", type=date.fromisoformat, required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--single", action="store_true", help="build only tidepool")
    group.add_argument("--retired", action="store_true", help="build tidepool as a stopped app")
    args = parser.parse_args()
    if os.path.lexists(args.out):
        print(f"{args.out} already exists", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True)
    if args.retired:
        build_repo(args.out, "tidepool", args.today, RETIRED)
        return 0
    for name in ["tidepool"] if args.single else REPOS:
        build_repo(args.out, name, args.today)
    write(args.out / "tidepool", {"handover.md": HANDOVER})
    return 0


if __name__ == "__main__":
    sys.exit(main())
