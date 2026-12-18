import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import ExcelJS from "exceljs";
import { classify } from "./analyze.mjs";
test("anonymous layout grouping", () => {
  assert.deepEqual(
    classify("a.xlsx", ["Annual Statement", "Description 2023 2024"]),
    classify("b.xlsx", ["Annual Statement", "Description 2025 2026"]),
  );
  assert.equal(
    classify("report.pdf", ["Unit Unit Type Market Rent"]).kind,
    "RR",
  );
  assert.equal(classify("a.pdf", ["Statement of Operations"]).kind, "IE");
});
function pdf() {
  const stream = "BT /F1 12 Tf 40 700 Td (Rent Roll SecretCanary) Tj ET";
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    "<< /Length " + stream.length + " >>\nstream\n" + stream + "\nendstream",
  ];
  let data = "%PDF-1.4\n",
    xref = "xref\n0 6\n0000000000 65535 f \n";
  objects.forEach((v, i) => {
    xref += String(data.length).padStart(10, "0") + " 00000 n \n";
    data += i + 1 + " 0 obj\n" + v + "\nendobj\n";
  });
  return (
    data +
    xref +
    "trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n" +
    data.length +
    "\n%%EOF\n"
  );
}
test("offline scan, redaction, duplicate detection, output checks and comparison", async (t) => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "discovery-"));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const archive = path.join(home, "archive");
  const folder = path.join(archive, "SecretCanary", "cLiEnT", "Reports");
  fs.mkdirSync(folder, { recursive: true });
  for (const dir of ["Client Backup", "Clients", "Other"]) {
    fs.mkdirSync(path.join(archive, dir));
    fs.writeFileSync(path.join(archive, dir, "RR.xlsx"), "excluded");
  }
  fs.writeFileSync(path.join(archive, "outside.pdf"), "excluded");
  const file = (name) => path.join(folder, name);
  async function workbook(name, rows) {
    const book = new ExcelJS.Workbook();
    book.addWorksheet("SecretCanary").addRows(rows);
    await book.xlsx.writeFile(file(name));
  }
  await workbook("SecretCanary.xlsx", [
    [
      "Unit",
      "Unit Type",
      "Unit Sq Ft",
      "Actual Rent",
      "Utilities",
      "Pest",
      "Move In",
      "Lease Expiration",
    ],
    ["Property - Current/Notice/Vacant Residents"],
    ["A1", "SecretCanary", 750, 87654, 150, 5, 45000, 46000],
    ["A2", "type", 750],
  ]);
  fs.copyFileSync(file("SecretCanary.xlsx"), file("copy.xlsx"));
  await workbook("annual.xlsx", [
    ["SecretCanary"],
    ["Annual Statement"],
    ["Description", "2024", "2025"],
    ["Rental Income", 87654, 65432],
    ["Total Income", 87654, 65432],
  ]);
  fs.writeFileSync(file("photo.jpg"), "ignored");
  fs.writeFileSync(file("bad.xlsx"), "SecretCanary");
  fs.writeFileSync(file("old.xls"), "SecretCanary");
  fs.writeFileSync(file("test.pdf"), pdf());
  const snapshot = () =>
    fs
      .readdirSync(folder)
      .map((f) => fs.readFileSync(file(f)).toString("base64"));
  const before = snapshot();
  async function scan() {
    const run = spawnSync(
      process.execPath,
      ["tools/discovery/scan.mjs", archive],
      {
        env: { ...process.env, HOME: home, USERPROFILE: home },
        encoding: "utf8",
        timeout: 45000,
      },
    );
    assert.equal(run.status, 0, run.stderr);
    assert.doesNotMatch(run.stdout + run.stderr, /SecretCanary/);
    const book = new ExcelJS.Workbook();
    const output = run.stdout.match(/Report: (.+)/)[1].trim();
    await book.xlsx.readFile(output);
    for (const s of book.worksheets)
      assert.doesNotMatch(
        JSON.stringify(s.getSheetValues()),
        /SecretCanary|87654|65432/,
      );
    return book.getWorksheet("Results").getSheetValues().slice(2);
  }

  const base = path.join(home, ".keystone-discovery");
  const rows = await scan();
  assert.equal(rows.length, 6);
  assert.equal(
    rows.filter((r) => r[3] === "RR" && ["Parsed", "Warnings"].includes(r[5]))
      .length,
    2,
    JSON.stringify(rows),
  );
  assert.equal(
    rows.find((r) => r[3] === "IE")?.[5],
    "Warnings",
    JSON.stringify(rows),
  );
  assert.equal(rows.find((r) => r[4] === "PDF")[3], "RR");
  assert.equal(rows.filter((r) => r[8]).length, 1);
  assert.equal(rows.find((r) => r[4] === "XLS")[5], "Skipped");
  assert.ok(rows.some((r) => r[6] === "Unreadable"));
  assert.ok((await scan()).some((r) => r[9] === "Same"));
  // A truncated final line from a stopped run must not prevent recovery.
  const dir = path.join(base, fs.readdirSync(base)[0]);
  fs.writeFileSync(path.join(dir, "checkpoint.jsonl"), "{broken");
  assert.equal((await scan()).length, 6);
  assert.ok(!fs.existsSync(path.join(dir, "checkpoint.jsonl")));
  assert.deepEqual(snapshot(), before);
});

test("filename shortlist, exact Client folders and explicit wider scope", (t) => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "discovery-"));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const job = path.join(home, "year", "job");
  const client = path.join(job, "Client");
  fs.mkdirSync(client, { recursive: true });
  for (const name of [
    "X_RR_2026.xls",
    "X_T12_2026.xls",
    "I&E.xls",
    "Rent Roll.xls",
    "Floor Plans.xls",
  ])
    fs.writeFileSync(path.join(client, name), "");
  fs.writeFileSync(path.join(job, "RR.xls"), "");
  function scan(root, ...args) {
    const r = spawnSync(
      process.execPath,
      ["tools/discovery/scan.mjs", root, ...args],
      {
        env: { ...process.env, HOME: home, USERPROFILE: home },
        encoding: "utf8",
      },
    );
    assert.equal(r.status, 0, r.stderr);
    return r.stdout;
  }
  assert.match(scan(job, "--likely-only"), /4 candidates/);
  assert.match(scan(client), /5 candidates/);
  assert.match(scan(job, "--all-folders"), /6 candidates/);
  fs.renameSync(client, path.join(job, "Clients"));
  assert.match(scan(job), /No Client folders found/);
});
