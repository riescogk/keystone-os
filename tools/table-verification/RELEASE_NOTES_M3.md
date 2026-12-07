# Milestone 3 — release notes

Read-only local table verification candidate engine on top of the exact M2/1.2 sources.

- Added `table_verify_m3.py` with staged source identity → column headers → period/scenario → unique data-row mapping → display-sensitive comparison.
- Added strict contiguous header-block matching and conservative noncontiguous mappings for expense/TTM/fiscal year, historical pro-forma Total/per-Unit period groups, and three-column pro-forma statements.
- Added `verify_word_excel.py`/`verify.cmd`: `.verification.json`, `.potential-differences.csv`, `.coverage.csv` outputs. Word page always null unless confirmed evidence; all discrepancies preliminary.
- Added 20 synthetic tests (`test_verification.py`) and real-fixture `regression_m3.py` (client documents never included).
- No changes outside `tools/table-verification/`; no LibreOffice, AI, third-party packages, macros, network requests, or production integration.
- Nine original documents and workbooks: 2,657 candidate cells compared in total (0 differences in the checked subset). Both altered controls detected five intended changed cells in total with unchanged source mapping/covered cells.
- Known blockers: 0 candidate cells Tonganoxie; 4 Highlands; unresolved Word graphic and native tables, uncertain Word page numbers, possible stale Excel formula caches, and incomplete true table-boundary certification.
- Explicitly **not** a PASS engine or client-ready deployment.
