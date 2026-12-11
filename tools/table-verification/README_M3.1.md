# Keystone Table Verification — Milestone 3.1

**Scope: Word tables versus Excel tables only. Standalone local prototype; NOT a Keystone web feature yet.**

Includes the complete Milestones 1.2, 2, and 3 Python code from the previous ZIP, plus the focused 3.1 update. Read-only. No LibreOffice, external Python packages, Microsoft Office automation, or AI. No production Next.js/Supabase/Vercel files are in this ZIP.

## Install/run (Windows PowerShell, Keystone repository root)

Remain on `feature/table-verification`. Make sure the M3 ZIP was already installed or simply expand this complete replacement:

```powershell
Expand-Archive -Path "$env:USERPROFILE\Downloads\keystone-table-verification-m3.1-no-libreoffice.zip" -DestinationPath . -Force
python .\tools\table-verification\test_extraction.py
python .\tools\table-verification\test_matching.py
python .\tools\table-verification\test_verification.py
$folder = "C:\Users\juanp\OneDrive\Documentos\Keystone\To Test"
.\tools\table-verification\verify.cmd (Join-Path $folder "25203TheIsaac.doc") (Join-Path $folder "25203TheIsaac.xlsm")
explorer "$env:LOCALAPPDATA\Keystone\TableVerification\output"
git status
```

## Exactly what changed

1. Added guarded Excel column maps for three existing table layouts: **Gross Potential Rent** with distinct Occupied, Vacant and Totals groups; **Ancillary Income** with separate annual, TTM, Budget and Projection columns; **Debt Coverage Ratio Model** with separated label/value columns. Mapping uses titles, Word row labels, Excel headers/periods and stable identifiers — never values to decide *which* table or row is correct. If the layout does not match, no comparison is performed.
2. Recognizes scientific-notation **numeric Excel cached values** when checking Word-displayed precision. Currency, percentage rounding and skipped ambiguous values preserve Milestone 3 behavior.
3. Adds `formula_cache_cell_candidates` and `table_candidates_without_cell_comparisons` to the JSON summary, and a `cached_formula_cells_compared` column in the coverage CSV. No PASS label is generated.
4. Added four focused tests for the new table patterns, intentional value changes, changed table headings, stable cell addresses, and scientific notation. All 58 automated tests pass; nine original Word/Excel pairs and two altered workbook controls were rechecked in the local regression.

## Expected outputs

`%LOCALAPPDATA%\Keystone\TableVerification\output` contains:

- `report.doc.vs.workbook.xlsm.verification.json` — per-table candidate checks and evidence;
- `report.doc.vs.workbook.xlsm.coverage.csv` — what could and could not be checked (including cached formula count);
- `report.doc.vs.workbook.xlsm.potential-differences.csv` — candidate differences with exact Excel addresses, if any.

For the tested original **The Isaac**, candidate cell checks increased from **873** to **1,296**, with zero differences found *within that checked subset*. Fourteen of 58 table candidates had some candidate cell comparisons; 44 were not compared. **0 fully verified tables; 103 unclassified/unresolved Word objects; 0 verified Word pages.**

## Non-negotiable limitations

- These are *candidate* comparisons, not a fully certified Word layout. Vector table cells, clipped/merged cells and physical page numbers remain unverified. No global PASS, even when no differences are found.
- Excel values are cached formula results. The tool **never recalculates formulas**, executes macros, updates links, or modifies either input. `formula_cache_cell_candidates` shows the exposure.
- Table identity must have strong independent evidence; other report layouts, duplicate ambiguous titles, raster graphics, and missing periods are **unverified**, never silently marked correct.
- Report coverage varies: Tonganoxie had 0 candidate cells compared, Highlands 4. Do not interpret a zero-difference output there as successful verification.
- This ZIP is confined to `tools/table-verification/` and does not deploy anything. Production requires separate browser/server integration and acceptance testing (Milestone 4); **do not commit to main, push, merge, or deploy** until explicitly approved.

Optional all-pairs regression, if the nine local test pairs and altered controls are available:

```powershell
python .\tools\table-verification\regression_m3.py --folder "C:\path\to\test-pairs" --out "$env:LOCALAPPDATA\Keystone\TableVerification\regression"
```

Protect client materials; do not include originals or generated outputs in Git or share the ZIP with client data inside.
