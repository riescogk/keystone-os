import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { Worker } from "node:worker_threads";
import { parseArgs } from "node:util";
import { createHash } from "node:crypto";
import { createInterface } from "node:readline/promises";
import ExcelJS from "exceljs";

const hash = (v) => createHash("sha256").update(v).digest("hex");
const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    "likely-only": { type: "boolean" },
    "all-folders": { type: "boolean" },
    fresh: { type: "boolean" },
    codes: { type: "string" },
    help: { type: "boolean" },
  },
});
if (values.help || positionals.length > 1) {
  console.log(
    'npm run discovery -- "LOCAL_FOLDER" [--likely-only] [--all-folders] [--fresh] [--codes rent,erent,subrent]',
  );
  process.exit(values.help ? 0 : 1);
}
const codes = (values.codes ?? "rent,erent,subrent")
  .split(",")
  .map((x) => x.trim().toLowerCase())
  .filter(Boolean);
const base = path.join(os.homedir(), ".keystone-discovery");
const inside = (a, b) => {
  const rel = path.relative(a, b);
  return (
    !rel ||
    (!path.isAbsolute(rel) && rel !== ".." && !rel.startsWith(".." + path.sep))
  );
};
const sorted = (dir) =>
  fs
    .readdirSync(dir)
    .sort()
    .map((n) => path.join(dir, n));
function revision() {
  const h = createHash("sha256");
  for (const p of [
    "src/lib/automation/ie",
    "src/lib/automation/rent-roll",
    "src/lib/automation/ie/reference",
    "src/lib/extraction",
  ]) {
    for (const f of sorted(p))
      if (/\.(ts|mjs|xlsx)$/.test(f)) h.update(fs.readFileSync(f));
  }
  for (const f of [
    "tools/discovery/analyze.mjs",
    "package-lock.json",
    "src/lib/automation/yardiStandardPdf.ts",
  ])
    h.update(fs.readFileSync(f));
  return h.digest("hex");
}
// Original CLI hashed the entire tool directory. Accept LF/CRLF checkpoints
// only for the corresponding unchanged parser build.
const legacyKeys = new Map([
  [
    "e63c4decd022fd0c850b3633364801f44ce032a2ef5cf507a455e1c63d39bd84",
    "54b9457b7a4ba24c0577636bc5336f5701949ff5a02e202b753ad48d64d66eaa",
  ],
  [
    "f4f19c3eb4c77330f35b79025851cbd1f6946688191f1bb3a9a35a5f126c1c01",
    "96016dc5210a7383ef74b5f2025309e5144aaab2e58b5989320d9efaf2536569",
  ],
]);
const allFolders = values["all-folders"] === true;
const likelyOnly = values["likely-only"] === true;
function likelyReport(name) {
  const stem = path
    .parse(name)
    .name.toLowerCase()
    .replace(/[^a-z0-9&]+/g, " ");
  return /rent\s*roll|\b(rr\d*|tt?\s*12|trailing\s*(twelve|12)|i\s*&?\s*e|p\s*&?\s*l|ytd|noi|budget|financials?|income|expenses?|op\s*(stmt|statement)|operating\s*(stmt|statement)|statement of operations|annual statement|profit (and |& )?loss|cash flow)\b/.test(
    stem,
  );
}
function inventory(root) {
  const jobs = [],
    stack = [{ dir: root, included: allFolders }];
  let clients = 0;
  let ignored = 0,
    unreadable = 0;
  while (stack.length) {
    const { dir, included } = stack.pop();
    const isClient = path.basename(dir).toLowerCase() === "client";
    if (isClient) clients++;
    const inScope = included || isClient;
    let paths;
    try {
      paths = fs
        .readdirSync(dir, { withFileTypes: true })
        .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    } catch {
      unreadable++;
      continue;
    }
    for (const entry of paths) {
      try {
        if (entry.isSymbolicLink() || entry.name.startsWith("~$")) {
          ignored++;
          continue;
        }
        const file = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          stack.push({ dir: file, included: inScope });
          continue;
        }
        if (
          !inScope ||
          !entry.isFile() ||
          (likelyOnly && !likelyReport(entry.name)) ||
          !/\.(xlsx|pdf|xls|xlsm|xlsb|csv)$/i.test(entry.name)
        ) {
          ignored++;
          continue;
        }
        const st = fs.lstatSync(file);
        if (!st.isFile()) {
          ignored++;
          continue;
        }
        const format = path.extname(file).slice(1).toUpperCase();
        jobs.push({
          file,
          format,
          key: hash(path.relative(root, file)),
          stamp: [st.size, st.mtimeMs, st.ctimeMs].join("-"),
          skip: !["XLSX", "PDF"].includes(format)
            ? "Unsupported type"
            : st.size > 64 * 1024 ** 2
              ? "Over 64 MiB"
              : null,
        });
      } catch {
        unreadable++;
      }
    }
  }
  return { jobs, ignored, unreadable, clients };
}
let worker;
async function stop() {
  const w = worker;
  worker = null;
  await w?.terminate();
}
async function run(file) {
  worker ??= new Worker(new URL("./analyze.mjs", import.meta.url), {
    stdout: true,
    stderr: true,
    resourceLimits: { maxOldGenerationSizeMb: 1024 },
  });
  const w = worker;
  w.stdout.resume();
  w.stderr.resume();
  return new Promise((resolve) => {
    const timeout = setTimeout(() => finish(null, "Timed out"), 120000);
    const exit = () => finish(null, "Worker stopped");
    const error = () => finish(null, "Worker error");
    const message = (data) => finish(data);
    function finish(data, issue) {
      clearTimeout(timeout);
      w.off("message", message);
      w.off("exit", exit);
      w.off("error", error);
      resolve(data || { status: "Failed", reason: issue });
    }
    w.once("message", message);
    w.once("exit", exit);
    w.once("error", error);
    w.postMessage({ file, codes });
  });
}
function save(file, obj) {
  fs.writeFileSync(file + ".tmp", JSON.stringify(obj), { mode: 0o600 });
  fs.renameSync(file + ".tmp", file);
}
function sheet(book, title, header, rows, widths) {
  const s = book.addWorksheet(title, {
    views: [{ state: "frozen", ySplit: 1 }],
  });
  s.addRow(header);
  s.addRows(rows);
  s.columns.forEach((c, i) => (c.width = widths[i] || 16));
  s.getRow(1).eachCell((c) => {
    c.font = { bold: true, color: { argb: "FFFFFFFF" } };
    c.fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: "FF165365" },
    };
  });
  s.autoFilter = {
    from: { row: 1, column: 1 },
    to: { row: 1, column: header.length },
  };
}
async function report(dir, records, ignored, unreadable, index) {
  const book = new ExcelJS.Workbook(),
    groups = new Map(),
    seen = new Map(),
    detail = [];
  const statuses = ["Parsed", "Warnings", "Failed", "Review", "Skipped"];
  const count = (s) => records.filter((r) => r.status === s).length;
  const attempted = count("Parsed") + count("Warnings") + count("Failed");
  for (const r of records) {
    const fingerprint = [r.kind, r.format, r.vendor, r.layout].join("|");
    const id =
      r.layout === "Unresolved"
        ? "Unresolved"
        : "T-" + hash(fingerprint).slice(0, 12);
    if (!groups.has(fingerprint))
      groups.set(fingerprint, [
        id,
        r.kind,
        r.format,
        r.vendor,
        r.layout,
        0,
        0,
        0,
        0,
        0,
        0,
      ]);
    const group = groups.get(fingerprint);
    group[5]++;
    group[6 + statuses.indexOf(r.status)]++;
    const duplicate = r.digest && seen.get(r.digest);
    if (r.digest && !duplicate) seen.set(r.digest, r.id);
    detail.push([
      r.id,
      id,
      r.kind,
      r.format,
      r.status,
      r.reason,
      r.warnings ?? "",
      duplicate || "",
      r.change,
    ]);
  }
  sheet(
    book,
    "Summary",
    ["Metric", "Value"],
    [
      [
        "Folder scope",
        allFolders ? "All folders" : "Client folders and descendants",
      ],
      [
        "Filename filter",
        likelyOnly ? "Likely reports only" : "All candidate names",
      ],
      ["Candidate files", records.length],
      ["Other entries ignored", ignored],
      ["Inaccessible entries", unreadable],
      ...statuses.map((s) => [s, count(s)]),
      [
        "Successful incl. warnings",
        attempted
          ? ((1 - count("Failed") / attempted) * 100).toFixed(1) + "%"
          : "N/A",
      ],
      [
        "Failed incl. read errors",
        attempted
          ? ((count("Failed") / attempted) * 100).toFixed(1) + "%"
          : "N/A",
      ],
      [
        "Rate denominator",
        "Parsed + Warnings + Failed, including duplicate files",
      ],
      [
        "Output check",
        "Reopened workbook, checked row counts and numeric data.",
      ],
      [
        "Limits",
        "Single-file parsing only. Financial accuracy requires separate review.",
      ],
      ["Templates", "Heuristic groups. Unresolved means no recognized header."],
      ["Previous run", "Compared only for identical files and charge codes."],
    ],
    [32, 83],
  );
  sheet(
    book,
    "Layouts",
    [
      "Group",
      "Type",
      "Format",
      "Vendor hint",
      "Recognized fields",
      "Files",
      ...statuses,
    ],
    [...groups.values()].sort((a, b) => b[5] - a[5]),
    [18, 14, 12, 17, 78],
  );
  sheet(
    book,
    "Results",
    [
      "File ID",
      "Group",
      "Type",
      "Format",
      "Status",
      "Reason",
      "Warnings",
      "Duplicate of",
      "Previous run",
    ],
    detail,
    [16, 18, 14, 12, 14, 24, 14, 16, 23],
  );
  const file = path.join(
    dir,
    "keystone-discovery-" +
      new Date().toISOString().replace(/[:.]/g, "-") +
      ".xlsx",
  );
  save(file.replace(".xlsx", ".private-index.json"), index);
  await book.xlsx.writeFile(file);
  console.log("Report:", file);
}
async function main() {
  let input = positionals[0];
  if (!input) {
    const prompt = createInterface({
      input: process.stdin,
      output: process.stdout,
    });
    try {
      input = await prompt.question("Paste the local archive folder path: ");
    } finally {
      prompt.close();
    }
  }
  input = input.trim().replace(/^"(.*)"$/, "$1");
  if (!input || !codes.length) throw Error();
  const root = fs.realpathSync(input);
  if (
    !fs.statSync(root).isDirectory() ||
    inside(root, base) ||
    inside(base, root) ||
    inside(process.cwd(), base)
  )
    throw Error();
  const dir = path.join(base, hash(JSON.stringify([root, codes])).slice(0, 16));
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  if (
    inside(root, fs.realpathSync(dir)) ||
    inside(process.cwd(), fs.realpathSync(dir))
  )
    throw Error();
  console.log(
    allFolders
      ? "Inventorying all folders..."
      : "Finding Client folders and their subfolders...",
  );
  if (likelyOnly)
    console.log("Filename filter enabled. Unusual report names may be missed.");
  const { jobs, ignored, unreadable, clients } = inventory(root);
  if (!allFolders) {
    console.log(clients, "Client folders found.");
    if (!clients) {
      console.log(
        "No Client folders found. Check the selected path. No documents opened.",
      );
      return;
    }
  }
  console.log(
    jobs.length,
    "candidates,",
    ignored,
    "ignored,",
    unreadable,
    "inaccessible.",
  );
  if (!jobs.length) return;
  const journal = path.join(dir, "checkpoint.jsonl"),
    baseline = path.join(dir, "previous.json");
  const previous = fs.existsSync(baseline)
    ? JSON.parse(fs.readFileSync(baseline, "utf8"))
    : {};
  const rev = revision(),
    cache = new Map();
  if (!values.fresh && fs.existsSync(journal)) {
    for (const line of fs.readFileSync(journal, "utf8").split("\n")) {
      try {
        const row = JSON.parse(line);
        if (row.rev === rev || (row.rev && row.rev === legacyKeys.get(rev)))
          cache.set(row.key, row);
      } catch {
        /* incomplete last write */
      }
    }
  }
  const results = [],
    start = Date.now();
  let processed = 0,
    resumed = 0;
  for (const job of jobs) {
    let row = cache.get(job.key);
    if (row?.stamp === job.stamp) resumed++;
    else {
      const result = job.skip
        ? { status: "Skipped", reason: job.skip }
        : await run(job.file);
      if (/^Worker|Timed out/.test(result.reason)) {
        await stop();
        if (!processed && result.reason === "Worker error") throw Error();
      }
      row = {
        rev,
        key: job.key,
        stamp: job.stamp,
        format: job.format,
        kind: "Unknown",
        vendor: "Other",
        layout: "Unresolved",
        ...result,
      };
      fs.appendFileSync(journal, "\n" + JSON.stringify(row), { mode: 0o600 });
      processed++;
    }
    const prev = previous[job.key];
    const change = !prev
      ? "New"
      : !row.digest
        ? "Unchecked"
        : row.digest !== prev.digest
          ? "Input changed"
          : prev.output && !row.output
            ? "Lost output"
            : prev.status !== row.status
              ? "Status changed"
              : prev.output !== row.output
                ? "Output changed"
                : prev.warnings !== row.warnings
                  ? "Warnings changed"
                  : "Same";
    results.push({
      ...row,
      id: "F" + String(results.length + 1).padStart(6, "0"),
      change,
    });
    const n = results.length,
      p = n / jobs.length;
    if (process.stdout.isTTY || n % 100 === 0 || n === jobs.length) {
      const eta = processed
        ? Math.ceil(
            (((Date.now() - start) / processed) * (jobs.length - n)) / 60000,
          )
        : "?";
      process.stdout.write(
        "\r[" +
          "=".repeat(Math.floor(20 * p)).padEnd(20, " ") +
          "] " +
          n +
          "/" +
          jobs.length +
          " | resumed " +
          resumed +
          " | ~" +
          eta +
          " min left    ",
      );
    }
  }
  await stop();
  console.log();
  const index = Object.fromEntries(
    results.map((r, i) => [r.id, path.relative(root, jobs[i].file)]),
  );
  await report(dir, results, ignored, unreadable, index);
  save(
    baseline,
    Object.fromEntries(
      results.map(({ key, digest, output, status, warnings }) => [
        key,
        { digest, output, status, warnings },
      ]),
    ),
  );
  fs.unlinkSync(journal);
  console.log("Keep all *.private-index.json files and previous.json local.");
}
main()
  .catch(() => {
    console.error(
      "Scan stopped. Check the folder path, free space, permissions and installed dependencies.",
    );
    process.exitCode = 1;
  })
  .finally(stop);
