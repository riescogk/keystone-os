# Implementation notes: Keystone Smart Table Review

## Scope

The engine is a narrowly bounded Word **table** versus Excel **table** reviewer.
The website does not inspect narrative paragraphs for claims, grammar, internal
consistency, citation accuracy or appraisal assumptions. Only table data is
in scope. Word tables can be native table runs, legacy OfficeArt EMF drawings,
or `.docx` grid tables. Raster images that cannot be read do not count as
verified tables. The report exposes unresolved source items rather than
asserting a clean result.

## Pipeline

1. **Read-only Word extraction.** `extract_word_tables.py` and helper modules
   read `.doc/.docx`, reconstruct native or vector table candidates, retain
   raw fragment IDs, provisional grid geometry, source stream offsets, and
   text-search hints. They explicitly do not infer true physical pages.
2. **Excel source indexing.** `excel_inventory_m2.py` reads `.xlsx/.xlsm`
   cells, text labels, named ranges, cached values and formula flags; never
   executes macros, formulas or external links.
3. **Table identification.** `table_matcher_m2.py` uses identity evidence and
   scenario/period/header qualifiers to avoid confusing adjacent rent tables,
   similarly named analysis blocks or duplicated headings.
4. **Original deterministic cell checks.** `table_verify_m3.py` compares
   unique rows and independently aligned columns with printed display
   precision, preserving original Excel cell references.
5. **Extended deterministic mapping.** `strict_vector_review.py` separately
   handles compact RCS rental tables (including As Is vs As Complete) and
   `matrix_grid_review.py` handles column-labelled appraisal grids. These
   never match a table merely because numeric amounts agree; row and column
   identities are required. They skip ambiguous alignments.
6. **Optional AI evidence mapping.** `smart_ai_review.py` invokes the OpenAI
   Responses API if explicitly enabled and a key is present. The model gets
   source-tagged Word fragments, shortlisted Excel regions and optional visual
   crops. It must return original Word fragment IDs and actual Excel cell
   addresses. Python rejects unknown or duplicate IDs, nonexistent cells,
   unsupported sheets, wrong scenarios, inconsistent periods and missing
   title/header evidence. Python, not the model, calculates differences.
   A model's reported page is accepted only if that numbered image was
   actually supplied; no global PASS is ever emitted.
7. **Findings and coverage.** `smart_review.py` creates HTML, JSON, CSV and ZIP
   audits with Word value, Word row/fragment, Excel sheet/cell/cached value,
   formula flag, review method and all unchecked table candidates. Repeated
   Word occurrences are preserved in per-table coverage while unique
   discrepancies in the overview record occurrence IDs and counts.
8. **Standalone local website.** `smart_web.py` serves a local upload/review/
   download UI. It binds to `127.0.0.1`, uses a session token and Origin
   check, limits uploads to 210 MB, keeps results in process memory, and
   deletes temporary input files after processing. It has no dependency on
   production Vercel/Supabase services.

## Known limitations and safe output semantics

- **Not complete**: The 8-report offline sample compares at least some cells
  in 59 out of 296 extracted table candidates. This is a subset, not the
  universe of all true tables. Objects classified as Word graphics or
  tentative candidates may include additional tables.
- **AI isn't independently production validated**: the API request format
  and validation logic pass mocked unit tests; no live API key was available
  in the build environment to establish AI hit rate on difficult tables.
- **No raster OCR guarantee**: Bitmap/scanned table images that do not have
  extractable text may remain unverified. Optional Word-to-PDF visual crops
  improve evidence but do not guarantee recognition of every pasted drawing.
- **No exact Word page guarantee**: Drawing stream offsets and text-search
  hints are not physical pages; page numbers must have independent visual
  evidence. Even Word-exported PDF layouts can differ from a recipient's
  display/printer configuration.
- **Cached Excel formulas**: Formula results may be out of date, and formulas
  are not recalculated. These comparisons are candidates, not certified.
- **No silent matching**: Ambiguous sheets, scenarios, periods, duplicate
  headings, multiple plausible row identifiers and missing values stay
  explicitly NOT_COMPARED or PARTIAL_UNVERIFIED.
- **Original files protected**: No `.doc/.docx/.xlsm/.xlsx` source is changed.
- **No client-facing deployment**: Nothing was merged, pushed or deployed.
  To integrate with the original Next.js/Vercel website later, the service
  needs a secure job worker or storage-backed architecture for large files;
  this ZIP does not pretend to be such a deployment.

## Validation performed

- Five unit suites: `test_extraction.py`, `test_matching.py`,
  `test_verification.py`, `test_extended_review.py`, `test_smart_review.py`
  (72 unit tests).
- Real local HTTP upload of Parker House Word+Excel, job status polling,
  generated HTML preview and ZIP download (the file names and result counts
  were verified). No external HTTP service was used for the review.
- Eight paired Word/Excel property regressions and both deliberately changed
  source controls (10 runs). No original source was modified.
- Highland As Complete source evidence was flagged as two distinct possible
  differences; three Word occurrences each were grouped, not hidden.

## Isolated branch install

After downloading/extracting from the Keystone repository root, check your
current branch with `git branch --show-current` and verify it is
`feature/table-verification`. The ZIP includes only additive/updated paths
under `tools/table-verification/` and `docs/`; it contains no application
`src/`, `app/`, `pages/`, API routes, environment secrets or deployment files.
Do not commit upload artifacts from `%LOCALAPPDATA%` or send protected client
content to the optional API without authorization.
