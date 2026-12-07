# Table-only validation — actual results and boundaries

All tests use the real Word/Excel report pairs available in this conversation; only the code is shipped. This summary explicitly distinguishes the **tested offline path** from the **new Windows Word-rendering/AI path** that cannot be live-validated in this Linux environment.

| Original report | Word table candidates | Candidates with at least one comparison | Compared cells | Potential differences |
|---|---:|---:|---:|---:|
| Tonganoxie | 9 | 6 | 172 | 0 |
| Parker House | 38 | 16 | 245 | 0 |
| The Isaac | 58 | 31 | 1,776 | 0 |
| Country Acres | 43 | 16 | 507 | 0 |
| The Highlands | 28 | 12 | 130 | 2 |
| Creekside | 47 | 21 | 886 | 0 |
| Waterford Place | 45 | 21 | 979 | 0 |
| Harbor | 39 | 13 | 324 | 0 |
| Highpointe | 36 | 19 | 724 | 0 |
| **Total** | **343** | **155** | **5,743** | **2** |

Highlands **potential** findings: `Rent Roll!BH87` (Word 572 SF vs cached Excel 590 SF), `Rent Roll!BJ87` (Word $1.77/SF vs cached Excel about $1.71/SF). These must be checked visually, not automatically pronounced definitive errors.

Deliberately altered workbooks: **Highpointe** detects 3 changed unit counts (`Rent Roll!AV57`, `BA57`, `BG57`). **Harbor** detects 4 affected cells (`Rent Roll!AV59`, `AX59`, `BG59`, `BK59`), including the 2 primary altered Unit Summary cells. The changes do not alter table identity selection.

**Regressions and safety:** 88 automated tests pass, and a local browser-style multipart upload/status/ZIP/report flow succeeded against Tonganoxie with 172 checked cells. The additional Word-first grid matcher initially produced false positives when applied to raw EMF text fragments; this path was **disabled for EMF** and restricted to tables whose visible grid has actually been recovered from a Word-rendered PDF or an explicitly opt-in vision pass. The corrected nine-report offline regression has no new differences beyond Highlands. Existing matchers remain responsible for EMF graphics.

**New capabilities with narrower testing:** Table extraction from a *Word-rendered PDF* uses `PyMuPDF.Page.find_tables()`; a synthetic 4-column table extraction test passed. The new Word-grid/Excel matcher tests demonstrate correct side-by-side cell comparisons, a changed-value detection, and prevention of mixing Market versus Quoted Rental Rates despite identical column headings. Five additional mocked tests cover AI visual-table schema, extraction gating, page evidence, duplicate handling and source-backed changed-cell detection. **Neither Windows Microsoft Word COM rendering nor the external OpenAI API was available to run on the original nine reports here.** No verified coverage-increase estimate is claimed for those modes.

**Do not interpret** 155/343 as the percentage of all true Word tables: these are heuristic *table candidates* from binary parsing and many non-Excel-linked tables may appear among them. Pasted raster objects remain unclassified absent the opt-in visual scan. Even tables with checks may have unchecked headers, rows or totals. This feature does **not** certify comprehensive coverage and never returns a full-report PASS.
