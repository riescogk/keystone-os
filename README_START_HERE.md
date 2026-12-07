# Keystone — Word table vs. Excel table review

## Exact scope

The review begins with **tables present in the Word file**, including native tables, embedded Excel vector graphics, and—when available—tables recovered from a temporary Microsoft Word rendering. It then finds the corresponding **Excel source table**, compares actual displayed Word values against original Excel worksheet/cell values, and reports individual differences and unverified table cells. **It never reviews narrative or appraiser prose.** No arbitrary number matching is used to select an Excel source.

**This is a working local application, not a claim of 100% coverage.** Borderless and raster-pasted tables need visual reading, which is an **optional** OpenAI vision path requiring explicit permission to transmit client pages. The new visual extraction path has passed synthetic tests, but could not be live-tested against Windows Word or the external OpenAI API in this environment. Unreadable/unmatched material is explicitly shown, never “Passed.”

## Install in VS Code (PowerShell)

Open your Keystone repository root in VS Code. Check that you are on your isolated branch:

```powershell
git branch --show-current
git status --short
```

Use the `feature/table-verification` branch. **Do not overwrite `main` or a branch with unrelated uncommitted changes.** Download `keystone-word-first-table-review.zip` to your Downloads folder, then:

```powershell
Expand-Archive -LiteralPath "$env:USERPROFILE\Downloads\keystone-word-first-table-review.zip" -DestinationPath . -Force
python -m pip install pymupdf
```

Microsoft Word desktop should be installed on Windows for automatic rendering of old `.doc` tables. No LibreOffice is used. If Word is unavailable, the tool still runs the older native/vector extraction and reports the visual coverage limitation. If you already have a PDF **exported from the identical Word report**, you may upload it in the optional PDF field.

Run the eight test files:

```powershell
python .\tools\table-verification\test_extraction.py
python .\tools\table-verification\test_matching.py
python .\tools\table-verification\test_verification.py
python .\tools\table-verification\test_extended_review.py
python .\tools\table-verification\test_smart_review.py
python .\tools\table-verification\test_forms_final.py
python .\tools\table-verification\test_word_first.py
python .\tools\table-verification\test_word_vision.py
```

Start the standalone local table review (no production deployment):

```powershell
.\tools\table-verification\run_smart_review.cmd
```

Open `http://127.0.0.1:8765`, upload one Word `.doc`/`.docx` and its source Excel `.xlsm`/`.xlsx`, leave **Read tables as they appear in Word** checked, and choose **Review Tables**. Stop the local service with `Ctrl+C`.

Optional CLI:

```powershell
python .\tools\table-verification\smart_review.py --word "C:\path\Report.doc" --excel "C:\path\Model.xlsm" --out "$env:LOCALAPPDATA\Keystone\TableVerification\review" --render-word
```

## Results (table-only)

The downloadable ZIP from the local review includes:

- `word_table_inventory.csv` — Word-first list of recoverable table candidates, matched Excel sheet (if any), Word page when independently rendered, and check status.
- `cell_comparisons.csv` — **every compared Word cell** side by side with its actual Excel sheet, cell, cached value and comparison status.
- `potential_differences.csv` — differences that need attention.
- `unclassified_word_objects.csv` — graphic objects that cannot yet be safely classified as table/photo/etc.
- `table_coverage.csv` — a per-table check count and reasons for gaps.
- `table_audit.html` — expandable table-by-table results with all matched cells.
- `table_audit.json` — detailed source-backed review evidence.

The first two pages in the report focus on Word tables, Excel source matching and value differences. **Do not use the tool to certify a report in full** when it identifies incomplete comparisons.

## Optional: read raster-pasted or borderless tables with OpenAI vision

Only when your client permits sending the Word report's page images and selected Excel table cells to OpenAI, configure `OPENAI_API_KEY` in your own environment, restart the local service and select **Use AI on difficult tables** plus **Visually identify tables on every Word page (AI)**. That path can be costly: each selected Word page is sent to an external API and there can be additional table-mapping requests. The model extracts table candidates from Word FIRST; Python then checks proposed table mappings against the actual source Excel cell values. Do not enable it without approval. No API call runs by default.

The external AI vision path has mocked automated tests but no live API/regression validation here; its results are **provisional**, not guaranteed recognition of every table. Printed Word page numbers are never guessed.

## Production safety

- This ZIP includes **only** `tools/table-verification/` and documentation. No original client documents, app source, Next.js routes, authentication, database, Rent Roll, or I&E code.
- It does **not** modify, merge, push, or deploy your Keystone production site.
- Originals are opened read-only; Word COM temporary PDF export disables macros/links, and the Excel reader never recalculates formulas or executes VBA.
- Excel formula **cached values** may be stale; the report flags their use.
- See `docs/TABLE_ONLY_VALIDATION.md` for real nine-report regression totals, the deliberately altered workbooks, and the untested paths.
