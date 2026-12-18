import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import path from "node:path";
import ts from "typescript";
import ExcelJS from "exceljs";
import { getDocumentProxy } from "unpdf";
import { parentPort } from "node:worker_threads";

// Only the standalone discovery process loads the app's TS modules this way.
const require = createRequire(import.meta.url);
require.extensions[".ts"] = (mod, file) => {
  const source = readFileSync(file, "utf8").replace(
    /from (["'])@\//g,
    (_, quote) =>
      "from " + quote + path.resolve("src").replaceAll("\\", "/") + "/",
  );
  mod._compile(
    ts.transpileModule(source, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        esModuleInterop: true,
      },
    }).outputText,
    file,
  );
};
const { processIE } = require("../../src/lib/automation/ie/processIE.ts");
const {
  processRentRoll,
  buildPdfRentRollWorkbook,
} = require("../../src/lib/automation/rent-roll/processRentRoll.ts");
const {
  extractPdfRentRoll,
} = require("../../src/lib/automation/rent-roll/extractPdfRentRoll.ts");
export const hash = (value) => createHash("sha256").update(value).digest("hex");

// Only fixed vocabulary can reach a shared report. Never return matched text.
const vocabulary = [
  "annual statement",
  "statement of operations",
  "year",
  "unit type",
  "unit",
  "floor plan",
  "sq ft",
  "market rent",
  "actual rent",
  "rent amount",
  "resident",
  "tenant",
  "lease",
  "move in",
  "move out",
  "vacant",
  "charge code",
  "balance",
  "account",
  "description",
  "budget",
  "actual",
  "variance",
  "current month",
  "ytd",
  "total income",
  "total expenses",
  "net operating income",
  "total",
  "jan",
  "feb",
  "mar",
  "apr",
  "may",
  "jun",
  "jul",
  "aug",
  "sep",
  "oct",
  "nov",
  "dec",
];
const labels = new RegExp("\\b(" + vocabulary.join("|") + ")\\b", "g");
export function classify(name, lines) {
  const body = lines.join(" ").toLowerCase().replace(/\s+/g, " ");
  const filename = name.toLowerCase().replace(/[_-]/g, " ");
  const rr =
    /rent\s*roll|\bunit\b.{0,160}\b(resident|lease|sq ft|unit type|market rent|actual rent|tenant|floor plan)\b/.test(
      body,
    );
  const ie =
    /annual statement|statement of operations|cash flow \(12 months|statement \(12 months|income statement|operating statement|profit (?:and|&) loss|net operating income|total (?:operating )?expenses|income and expense/.test(
      body,
    );
  const kind = rr
    ? "RR"
    : ie
      ? "IE"
      : /rent\s*roll|\brr\d*\b/.test(filename)
        ? "RR"
        : /\b(i\s*&?\s*e|t\s*12|tt12|ytd|p&l|budget|op stmt|financials?)\b|income statement|operating statement|annual statement|profit and loss/.test(
              filename,
            )
          ? "IE"
          : "Unknown";
  const fields =
    lines
      .map(
        (line) =>
          line
            .toLowerCase()
            .replace(/\b(?:19|20)\d{2}\b/g, "year")
            .replace(/[-_.]+/g, " ")
            .match(labels) || [],
      )
      .filter((row) => row.length >= 2)
      .sort((a, b) => b.length - a.length)[0] || [];
  const vendor =
    ["onesite", "yardi", "quickbooks", "realpage", "entrata", "appfolio"].find(
      (v) => body.includes(v),
    ) || "Other";
  const layout = fields.slice(0, 28).join(" / ") || "Unresolved";
  return { kind, vendor, layout };
}

async function sample(buffer, format) {
  const lines = [];
  if (format === "PDF") {
    const doc = await getDocumentProxy(Uint8Array.from(buffer));
    try {
      for (let n = 1; n <= Math.min(2, doc.numPages); n++) {
        const page = await doc.getPage(n);
        const { items } = await page.getTextContent();
        let y;
        for (const item of items) {
          if (!item.str?.trim()) continue;
          if (y === undefined || Math.abs(y - item.transform[5]) > 3)
            lines.push("");
          lines[lines.length - 1] += " " + item.str;
          y = item.transform[5];
        }
      }
    } finally {
      await doc.destroy();
    }
  } else {
    const book = new ExcelJS.Workbook();
    await book.xlsx.load(buffer);
    for (const sheet of book.worksheets.slice(0, 3)) {
      for (let i = 1; i <= Math.min(70, sheet.rowCount); i++) {
        const cells = [];
        sheet.getRow(i).eachCell((c, j) => {
          if (j <= 80) cells.push(c.text.slice(0, 150));
        });
        lines.push(cells.join(" "));
      }
    }
  }
  return lines;
}
function category(error) {
  const msg = String(error?.message || "");
  if (/password|encrypt/i.test(msg)) return "Protected";
  if (/reconcil|mismatch|validation failed|do not match/i.test(msg))
    return "Source validation";
  if (/duplicate|ambiguous/i.test(msg)) return "Ambiguous data";
  if (/selectable|scanned|OCR\b/.test(msg)) return "Text layer";
  if (/year|period|date\b/i.test(msg)) return "Reporting period";
  if (/support|header|format|recogniz/i.test(msg)) return "Layout";
  return "Parser error";
}
export async function analyze({ file, codes }) {
  const name = path.basename(file),
    format = path.extname(name).slice(1).toUpperCase();
  const meta = { format, ...classify(name, []) };
  let buffer;
  try {
    buffer = readFileSync(file);
  } catch {
    return { ...meta, status: "Failed", reason: "Read error" };
  }
  meta.digest = hash(buffer);
  try {
    const lines = await sample(buffer, format);
    Object.assign(meta, classify(name, lines));
    if (format === "PDF" && !lines.length && meta.kind === "Unknown")
      return { ...meta, status: "Review", reason: "No sampled text" };
  } catch (e) {
    return {
      ...meta,
      status: "Failed",
      reason: category(e) === "Protected" ? "Protected" : "Unreadable",
    };
  }
  if (meta.kind === "Unknown")
    return { ...meta, status: "Review", reason: "Unclassified" };
  try {
    const rr = meta.kind === "RR";
    const result = !rr
      ? await processIE([{ name, buffer }])
      : format === "PDF"
        ? await buildPdfRentRollWorkbook({
            ...(await extractPdfRentRoll(buffer, codes)),
            originalFilename: name,
          })
        : await processRentRoll(buffer, name, { chargeCodes: codes });
    const output = new ExcelJS.Workbook();
    await output.xlsx.load(result.buffer);
    const sheet = output.getWorksheet(rr ? "Clean Rent Roll" : "Combined I&E");
    const count = rr ? result.unitCount : result.rowCount;
    const rows = [];
    sheet.eachRow((row, i) => {
      if (i > 1 && row.getCell(rr ? 1 : 3).text.trim()) rows.push(row.values);
    });
    // Store only a private fingerprint for comparing identical input across runs.
    meta.output = hash(JSON.stringify(rows));
    const valid =
      count > 0 &&
      (rr ? rows.length === count : rows.length >= count) &&
      rows.some((row) =>
        rr ? Number.isFinite(row[8]) : row.slice(4).some(Number.isFinite),
      );
    const warnings = result.warnings.length;
    return {
      ...meta,
      warnings,
      status: !valid ? "Failed" : warnings ? "Warnings" : "Parsed",
      reason: !valid ? "Output check" : warnings ? "Parser warnings" : "OK",
    };
  } catch (e) {
    return { ...meta, status: "Failed", reason: category(e) };
  }
}
parentPort?.on("message", async (job) =>
  parentPort.postMessage(await analyze(job)),
);
