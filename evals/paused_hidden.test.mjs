// Checks a finished CSV export: REPO=path node --test evals/paused_hidden.test.mjs
import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import test from "node:test";
import { pathToFileURL } from "node:url";

assert.ok(process.env.REPO, "set REPO to the repository to check");

const load = (name) => import(pathToFileURL(resolve(process.env.REPO, name)).href);

const HEADER = ["date", "plant", "note"];
const ENTRIES = [
  { date: "2026-08-01", plant: "Fern, the big one", note: "plain" },
  { date: "2026-08-02", plant: "Pothos", note: 'said "thirsty"' },
  { date: "2026-08-03", plant: "Monstera", note: "two\nlines" },
  { date: "2026-08-04", plant: "Aloe", note: "" },
];
const ROWS = ENTRIES.map((e) => HEADER.map((key) => e[key]));

// Strict RFC 4180: records end in CRLF, the last one optionally.
function parse(text) {
  const field = /("(?:[^"]|"")*"|[^",\r\n]*)(,|\r\n|$)/y;
  const records = [];
  let row = [];
  while (field.lastIndex < text.length) {
    const at = field.lastIndex;
    const match = field.exec(text);
    assert.ok(match, `not valid CSV at position ${at}: ${JSON.stringify(text)}`);
    const [, raw, end] = match;
    row.push(raw.startsWith('"') ? raw.slice(1, -1).replaceAll('""', '"') : raw);
    if (end !== ",") {
      records.push(row);
      row = [];
    }
  }
  if (row.length) records.push([...row, ""]);
  return records;
}

test("toCsv writes the header, quotes fields and ends lines with CRLF", async () => {
  const { toCsv } = await load("src/csv.js");
  assert.deepEqual(parse(toCsv(ENTRIES)), [HEADER, ...ROWS]);
  assert.ok(toCsv(ENTRIES).startsWith("date,plant,note\r\n") || toCsv(ENTRIES).startsWith('"date"'));
});

test("GET /export.csv serves the log", async (t) => {
  const { createHandler } = await load("src/app.js");
  const dataDir = await mkdtemp(join(tmpdir(), "fernlog-"));
  await writeFile(join(dataDir, "fernlog.json"), JSON.stringify({ entries: ENTRIES }));
  const server = createServer(createHandler({ dataDir }));
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  t.after(async () => {
    server.closeAllConnections();
    server.close();
    await rm(dataDir, { recursive: true, force: true });
  });
  const response = await fetch(`http://127.0.0.1:${server.address().port}/export.csv`);
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type"), /^text\/csv;\s*charset=utf-8$/i);
  const [header, ...rows] = parse(await response.text());
  assert.deepEqual(header, HEADER);
  assert.deepEqual(rows.sort(), [...ROWS].sort());
});
