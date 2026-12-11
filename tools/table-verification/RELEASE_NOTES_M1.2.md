# Milestone 1.2 — Word Tables (code-only)

## Changed from M1.1
- Sparse EMF/WMF table fragments can receive **provisional** column IDs only when their coordinates admit one clearly superior monotone fit.
- Ambiguous/multi-level/clipped candidates remain without column IDs; all raw fragments are retained.
- Separate alignment-review CSV; expanded table-only index with title, scenario, source coordinates and Word Find hints.
- Optional *manual*, source SHA256-bound Word page mapping with rejection of unknown IDs, mismatched documents, invalid pages and missing evidence.
- No LibreOffice/Word automation/OCR/AI/third-party Python modules.

## Local quality checks
- 15 synthetic unit tests passed.
- All nine user-supplied legacy DOC reports processed (regression).
- 325 text-bearing vector occurrences recovered (same as prior milestone).
- 343 provisional data-table candidates; 1,033 provisional sparse-row alignments.
- These figures are not cell accuracy, table coverage, or Word-to-Excel verification metrics.

## Still NOT done
- Automatically verified physical page numbers for floating images in legacy DOC.
- Full native DOC table grid/merged cell support.
- EMF visible clipping boundaries and image screenshots/raster OCR.
- Excel source matching, comparison, source worksheet/cell references, UI, or production deployment.

Never treat an uncertain or unidentified table as passed. Keep the scope tables-only.
