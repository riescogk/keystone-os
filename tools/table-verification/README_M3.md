# Keystone Table Verification — Milestone 3 (local code-only prototype)

**Scope:** ONLY compare tables appearing in Word `.doc` or `.docx` against the corresponding Excel `.xlsm` or `.xlsx` workbook. Everything is **read-only** and **offline**. This ZIP includes Milestones 1.2, 2, and 3. It requires **Python 3.10+ standard library only**: no LibreOffice, Microsoft Office automation, AI, external APIs, OCR or additional Python packages.

**Important: No table is certified PASS.** The legacy DOC graphical table grids are provisional, Excel formulas are not recalculated (only cached values are read), some tables/images remain unidentified, and exact Word physical pages are not automatically known. This is a safe development/test tool, not a client-release feature.

## VS Code / Windows: run the new milestone

From the **existing Keystone repository root**, on your isolated `feature/table-verification` branch:

```powershell
# Extract the ZIP downloaded into Windows Downloads (this updates ONLY tools/table-verification/)
Expand-Archive -Path "$env:USERPROFILE\Downloads\keystone-table-verification-m3-no-libreoffice.zip" -DestinationPath . -Force

# Run all three isolated synthetic test suites
python .\tools\table-verification\test_extraction.py
python .\tools\table-verification\test_matching.py
python .\tools\table-verification\test_verification.py

# Run the report against its corresponding original Excel workbook
$folder = "C:\Users\juanp\OneDrive\Documentos\Keystone\To Test"
$word = Join-Path $folder "25203TheIsaac.doc"
$excel = Join-Path $folder "25203TheIsaac.xlsm"
.\tools\table-verification\verify.cmd "$word" "$excel"
```

If the Excel workbook has a different filename, substitute the exact file path. For example, `Get-ChildItem "$folder" -Filter "25203*.xlsm"` will show available choices. You do **not** need to run `run.cmd` or `match.cmd` first; the new `verify.cmd` runs both stages internally. The old commands continue working unchanged.

Default output folder (outside repository):

```powershell
explorer "$env:LOCALAPPDATA\Keystone\TableVerification\output"
```

## Three new outputs

| File ending | Description |
| --- | --- |
| `.verification.json` | Full source-selection and comparison evidence per Word occurrence, exact Excel addresses for mapped candidate cells, Word table row/column, period/scenario gates, unverified reasons, worksheet cache/formula flags |
| `.potential-differences.csv` | **Only potential discrepancies**: Word displayed value, exact Excel sheet/cell and cached value, Word row/column and an explicit `word_page_UNVERIFIED` field |
| `.coverage.csv` | Each Word table, matching/verification status, verified header column block or specifically mapped noncontiguous columns, bounded candidate region (NOT a certified drawn table border), compared/skipped totals and review blockers |

If a difference CSV contains only headers, no difference was found **among the cells checked**. That does **not** mean the report passed: review the `.coverage.csv` for unmatched/ambiguous tables and excluded cells. Every source Word table occurrence remains separately identified, including duplicated exhibits.

### Status meanings

- `potential_differences_found`: At least one **candidate** Word-to-Excel cell mismatch with exact Excel sheet/cell address, but still requires original-visual and formula-cache review.
- `compared_subset_no_differences_UNVERIFIED`: Some cells were compared and appeared to agree at displayed Word precision; the table is not fully verified.
- `unverified`: Insufficient identity, conflicting/missing periods or scenario, incomplete Word grid, ambiguous header span, unmappable/duplicate row identity, or no supported comparable cells. It is **not** a PASS and not a discrepancy.

## What Milestone 3 specifically checks

1. **Source identity before any value check** — reuses the unchanged M2 engine; unrelated/similarly named tables cannot be selected by numerical agreement. Excel source hashes are preserved.
2. **Narrow header-bounded columns, not overlapping search windows** — for the Isaac `Rent Roll` sheet, separate column blocks for Unit Summary, Quoted Rental Rates, Market Rental Rates. Each returned cell has a real A1 reference; drawn table borders and exact end rows are still estimates.
3. **Specific operating periods / fiscal scenario** — multi-period group columns are mapped using explicit `2024`, `TTM June 2025`, `Budget`, `Projection`, `Total`, `per Unit` headings, even when Excel has additional years or spacing columns. Expense and Pro Forma tables also use header-name mapping. Period conflicts block comparison rather than letting a similarly named, wrong-period table pass.
4. **Safe row identity** — unit type + unique size, or an independently unique text row label; the count/rent cells under test are never used to select a row. Ambiguous duplicate rows are skipped.
5. **Display-sensitive comparisons** — Word `$2.44` can agree with a cached Excel 2.44444; percentages and parenthesized negatives handled conservatively. Dash/N/A versus zero is **unverified**, not forced to equality. Formula caches are clearly marked and may be stale.
6. **Precise candidate discrepancy reference** — the Word table occurrence ID and row/column index, plus exact Excel sheet/cell and values. **Word pages are still unknown without separately confirmed page evidence**. No false Word page numbers.

**Manual map:** The M2 SHA-bound `--manual-map` source confirmation can be passed as the fourth argument to `verify.cmd`, after an explicit output directory. The map must include actual header rows and a properly evidenced exact worksheet/range. This does not certify Word cell geometry, guarantee source formulas are current, or override period/scenario blockers.

```powershell
.\tools\table-verification\verify.cmd "C:\path\report.doc" "C:\path\source.xlsm" "$env:LOCALAPPDATA\Keystone\TableVerification\output" "C:\path\confirmed-source-map.csv"
```

### Optional nine-pair regression

If your local directory contains each report number (`25124`, `25181`, `25203`, `25211`, `26112`, `26177`, `26186`, `26196`, `26221`) with exactly one original Word and one clean workbook per number, plus the two bad variants, run:

```powershell
python .\tools\table-verification\regression_m3.py --folder "C:\path\to\all-nine-test-files" --out "$env:LOCALAPPDATA\Keystone\TableVerification\regression"
```

The regression checks that swapping clean workbook values for the altered Highpointe/Harbor variants **does not** change table identity or the exact mapped cell set. It also requires candidate detection of Highpointe (`Rent Roll!AV57`, `BA57`, `BG57`) and Harbor (`Rent Roll!AV59`, `AX59`). The test files are **not** included in this ZIP.

## Test evidence from development (not a certification benchmark)

The full nine-pair run processed every report without exceptions, comparing **2,657 candidate cells** in the clean workbooks with **0 candidate differences among those checked cells**. Both controls were caught: Highpointe had **three** targeted potential differences, Harbor had **two**. The matched cell-address sets and table identities stayed invariant across both altered controls.

Coverage varied widely: Tonganoxie 0 candidate cells, Parker House 8, Isaac 873, Country Acres 135, Highlands 4, Creekside 547, Waterford 589, Harbor 32 and Highpointe 469. These counts **do not** imply that other Word tables were safe or correctly ignored. In particular, Tonganoxie and Highlands still require matching/alignment improvements, not a claim of zero issues.

Automated tests: 15 extraction + 19 matching + 20 verification = **54 passing** tests.

## Not yet achieved / do not ship to client

- Automatically verified Word page numbers; only Word find hints or optional independently confirmed page mapping.
- Independently certified original Word vector clipping, raster image table classification, true native DOC table boundaries, exact printed/physical row heights, or merged cell geometry.
- Comprehensive comparison of *all* Word tables; only a conservative subset of confidently mapped cells is checked. Unmatched and ambiguous objects remain visible in coverage.
- Recalculation of formulas, fresh Excel calculations or external links; only cached results. No macros execute.
- Guaranteed pixel-level or style comparison; no guarantee that the Word display is legible or that a graphic hasn't been clipped.
- Production Next.js/Vercel integration, accounts, permissions, storage, deployment. All existing Keystone operations remain untouched.

Do not merge, commit, push or deploy without an explicit later review. Do not upload test reports or output JSON/CSVs to Git.
