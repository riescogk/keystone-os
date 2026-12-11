# Keystone — Word ↔ Excel Table Verification: Milestone 2

**Identity-only table matching (local development).** Compatible with Milestone 1.2's `.doc` / `.docx` extraction and `.xlsx` / `.xlsm` spreadsheets. This ZIP also includes the full original M1.2 code. No LibreOffice, Microsoft Word automation, PowerShell COM, network API, AI, or third-party Python packages.

**Scope:** ONLY tables present in Word that may have corresponding Excel sources. No narrative, appraisal methodology, grammar, calculation auditing or analysis of Excel tables not referenced by Word. This milestone **does not compare cells** and **cannot report discrepancies or PASS**.

## First test (Windows / VS Code)

1. Stay on your isolated `feature/table-verification` Git branch. Do not change `main` or deploy.
2. From the **Keystone repository root**, expand the new ZIP into the existing repo. It only adds/replaces `tools/table-verification/`.
3. Run tests:

```powershell
python .\tools\table-verification\test_extraction.py
python .\tools\table-verification\test_matching.py
```

4. Locate the Isaac source workbook (the actual filename may include `(2)`):

```powershell
Get-ChildItem "C:\Users\juanp\OneDrive\Documentos\Keystone\To Test" -Filter "25203*.xlsm"
```

5. Run a Word + Excel pair (edit the Excel path if it has a different filename):

```powershell
.\tools\table-verification\match.cmd "C:\Users\juanp\OneDrive\Documentos\Keystone\To Test\25203TheIsaac.doc" "C:\Users\juanp\OneDrive\Documentos\Keystone\To Test\25203TheIsaac.xlsm"
```

The runner *does not* require you to run Milestone 1.2 first. It invokes the existing Word extractor in memory. Any report `.doc` or `.docx` and its corresponding `.xlsm` or `.xlsx` are supported. It reads files without modifying them or executing Excel macros or formulas.

**Default output:** `%LOCALAPPDATA%\Keystone\TableVerification\output` (outside the repository).

### Output files

- `report.doc.vs.book.xlsm.matches.json`: Full table identity evidence, each Word occurrence, candidate worksheet/title cell, header evidence, reasons for ambiguity, unresolved Word image objects, named-range hints, document/workbook hashes.
- `report.doc.vs.book.xlsm.matches.csv`: Human-friendly table index with status, Excel sheet, exact **title anchor cell**, and a clearly marked **search window that is NOT an exact certified table range**.
- `report.doc.vs.book.xlsm.source-map-template.csv`: Optional manual reviewer template for confirming the **exact** source worksheet and range. This should never be prepopulated from a heuristic window.

### Matching statuses (NOT verification outcomes)

| Status | Meaning |
|---|---|
| `strong_identity_candidate` | Distinctive table title plus independent nonnumeric header evidence; a uniquely persuasive candidate, but **not** a certified source |
| `tentative_candidate` | Some source-title evidence, but insufficient structural differentiation |
| `ambiguous_candidates` | Two or more plausible sources; **do not** choose using financial values |
| `unmatched` | No sufficiently grounded Excel title source; **do not** silently exclude |
| `reviewer_confirmed_source` | Optional, independently reviewed Excel worksheet/range on **both hash-bound files**; still not cell verification |

A `strong_identity_candidate` is NOT a PASS, nor proof that every Word field comes from that Excel range. Its `search_window` is only a navigational search region. Exact Excel cell association and row/column correspondence belong to Milestone 3. Word page numbers remain unknown unless M1.2's separate page map has been confirmed.

### Optional manual source mapping

Open the generated `source-map-template.csv`. For a table you've **personally confirmed in Excel**, fill:

- `excel_sheet`: exact Excel tab name
- `excel_range`: exact table rectangle in A1 notation (example: `AZ73:BD105`)
- `evidence_note`: a meaningful description of how you independently confirmed the title, purpose, period/scenario and extent of this source (minimum 18 characters)
- `reviewer_confirmed`: `yes`

Keep `word_sha256`, `excel_sha256`, `extraction_id` and `word_title` unchanged. Do not fill an Excel range by copying the `search_window`: that window may contain neighboring tables. Unconfirmed rows stay blank.

Run with mapping:

```powershell
.\tools\table-verification\match.cmd "C:\path\report.doc" "C:\path\source.xlsm" "$env:LOCALAPPDATA\Keystone\TableVerification\output" "C:\path\reviewed-source-map.csv"
```

Stale hashes, nonexistent sheet/range, blank source range, duplicated table ID, and insufficient reviewer evidence are rejected. `reviewer_confirmed_source` does not imply Excel values match Word values. If Word or Excel changes, an old map won't be reused.

### Optional full regression of all nine local report/workbook pairs

Only run if the local test folder contains **one** clean workbook and one Word file per report, with filenames starting with appraisal numbers `25124`, `25181`, `25203`, `25211`, `26112`, `26177`, `26186`, `26196`, `26221`. Bad variants named `-bad` or `_BAD_TEST` are detected as controls.

```powershell
python .\tools\table-verification\regression_m2.py --folder "C:\path\to\all-nine-test-pairs" --out "$env:LOCALAPPDATA\Keystone\TableVerification\regression"
```

This writes a **summary only** of how many candidates were strong/tentative/ambiguous/unmatched, plus whether the identity and selected Excel anchors remain invariant when using the deliberately altered Harbor and Highpointe workbooks. **It does not detect those planted discrepancies yet**; that will be required in Milestone 3.

## Why we don't match tables by numbers

Three different Isaac tables share unit names, counts, areas and nearby worksheet positions:

- `UNIT SUMMARY` — `Rent Roll!AU73`
- `QUOTED RENTAL RATES` — `Rent Roll!AZ73`
- `MARKET RENTAL RATES` — `Rent Roll!BF73`

`GROSS POTENTIAL RENT` is both a complete rent-analysis table at `Rent Roll!BM72` **and** a separate income line at `IREM!B18`; the latter has none of the Word table's multi-column header evidence. The parser must not choose it by numeric value.

In Highlands and RCS reports, `MARKET RENTAL RATES — AS COMPLETE` may appear multiple times. Each Word appearance retains its own `extraction_id`; plausible duplicate Excel titles remain **ambiguous**. Titles `Comparable 1` etc. are inherently generic; they never receive an automatic strong status based on title alone.

`HISTORICAL & PRO FORMA OPERATING ANALYSIS` includes distinct 2024, TTM June 2025, Budget and Projection columns, including paired Total/per-Unit columns. This milestone identifies the correct sheet/title area; it does **not** force Word/Excel columns into the same numerical order or assert exact cell ranges. Complex header and clipped vector data remain provisional.

## What the nine-report tests do and don't prove

The real test corpus includes 9 original Word/Excel pairs (different appraisal purposes and templates), plus two deliberate corruption variants for Highpointe and Harbor. They all processed successfully and changing numeric data **did not change the matching status or chosen source anchor**. That is a useful *negative-control property*, not proof that all matches are correct. It is *not* a sensitivity or accuracy benchmark. The legacy Word extractor still leaves unknown raster/table objects, complex row alignment, page numbers, and ambiguous sources. No false PASS claims are permitted.

## Security / integration

Everything is local and read-only. The script ignores XLSM macros and external links; formula caches are read as textual cell contents, not evaluated or compared. It does not extract/sync unreferenced Excel tables as deliverables. No client files or test results are included in this ZIP.

**Vercel compatibility is not established.** The prototype runs via Windows VS Code as an isolated Python utility. It has not been wired to the Next.js UI, authentication, APIs, Supabase or production. Keep the current Keystone tools running unchanged until later explicit review and deployment approval.
