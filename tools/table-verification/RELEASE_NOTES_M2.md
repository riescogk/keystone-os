# Milestone 2 — release notes (offline review prototype)

- Adds stdlib-only, read-only Excel OOXML index for `.xlsm` and `.xlsx`, including title cells, header labels and simple defined range hints. Macros and formulas never execute.
- Matches **Word tables only** using table title/purpose/period/scenario and nonnumeric header evidence. Duplicate, similar-purpose, and generic-title sources remain tentative or ambiguous. Values are **never used to choose a source**.
- Preserves every Word table occurrence, original hashes, unknown Word page locations, unresolved raster items, native Word grid concerns, EMF clipping/alignment warnings.
- Writes structured `*.matches.json`, `*.matches.csv`, optional SHA-bound `*.source-map-template.csv`. A proposed title-cell address is accurate for that Excel label, but adjacent-cell search windows are **NOT certified source table ranges**.
- Adds `match.cmd`, `match_word_excel.py`, `excel_inventory_m2.py`, `table_matcher_m2.py`, `test_matching.py`, `regression_m2.py`.
- M1.2 files are included **unchanged**, allowing the update to be extracted over the existing prototype. No production files are part of the package.

## Internal test evidence

- 19 synthetic unit tests passed (including identity vs value, adjacent columns, stale hashes, generic titles, duplicate titles, formula caches, and OOXML extraction).
- All **nine** original report/workbook pairs completed source-identity matching.
- Both planted Highpointe and Harbor corrupted workbooks yielded the same identity status and worksheet/title-anchor choices as their clean originals.
- Across the nine examples, the engine proposed many sources but left a substantial number **ambiguous or unmatched**. This is intentional; incomplete coverage is not a successful verification.

## Explicitly NOT included

- Any numeric/value comparison or detection of intentionally modified workbooks.
- Independently certified mapping of Word rows/columns to exact Excel cells.
- Verified Word physical or printed page numbers.
- Full raster-image table OCR, perfect vector cropping, or final native DOC layout reconstruction.
- Next.js UI, API endpoints, production deployment.

Proceed to Milestone 3 only after reviewing the source mapping output and preserving all uncertainty. Nothing should be committed/pushed/deployed without explicit approval.
