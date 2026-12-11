# Keystone Word ↔ Excel TABLES ONLY

See `../../README_START_HERE.md` for installation and tests. `smart_web.py` is the local UI, `smart_review.py` is the table-only workflow. `rendered_word_tables.py` reads the Word-rendered PDF table geometry (PyMuPDF); `word_first_grid_compare.py` independently selects an Excel header block and row identifiers before comparing actual cells. `word_vision_inventory.py` is an explicitly opt-in visual table discovery path for raster/borderless grids and requires privacy approval; its external API flow has not been live tested in this environment. The extracted Word-table inventory, cell-by-cell review and unclassified objects are all preserved in downloads.

No full-report PASS is ever issued. Never infer Excel source identity from agreeing numbers. No LibreOffice, and original files are not modified.
