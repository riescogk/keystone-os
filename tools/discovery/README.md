# Local archive discovery

Run from the Keystone repository root with Node 22 LTS or 24 LTS and development dependencies installed. No .env file, Box account, Supabase connection, or AI key is needed. The scan uses the project's installed ExcelJS, unpdf and TypeScript packages. Dependency installation needs internet access.

## Windows quick start

```powershell
npm.cmd ci
npm.cmd run discovery
```

Paste the path of a **completed local copy** of the archive at the prompt. In Explorer, select the folder and press Ctrl+Shift+C to copy its path. Keep reports and client files outside version control. Reading files in a cloud-backed folder can cause downloads and access logs. Run only one scan per archive at a time.

By default the scanner searches for folders named exactly **Client** (case insensitive) and checks documents inside them and all descendants. Select the archive year, a job, or a Client folder itself. It lists directories to locate Client folders but does not open documents outside them. If none are found it stops. Use --all-folders to include the entire selected tree.

For a faster first pass run `npm.cmd run discovery -- --likely-only`. This filters filenames before opening files, including common RR, Rent Roll, T12, TT12, I&E, income, operating statement, budget and P&L labels. Nonstandard names may be missed. Omit this flag for a broader scan. Each completed run replaces the comparison baseline for the same archive and charge codes, so use consistent flags for comparisons.

To supply the path directly or change the default rent codes, use

```powershell
npm run discovery -- "D:\Local archive" --codes rent,erent,subrent
```

Stop with Ctrl+C and repeat the same command to resume. An incomplete run reuses finished entries when relative path, size, modification and change times, code signature and charge codes still match. Use --fresh to bypass that checkpoint. After completion, running again reprocesses files and compares with the last completed scan of this folder and code selection. Keep the archive unchanged while scanning.

## Reading the results

The final line with the report path points to an Excel workbook under `%USERPROFILE%\.keystone-discovery`. Each archive and charge code combination has its own folder.

- **Summary** counts candidate files, skipped entries, failures, and successes including warnings. Review the denominator before quoting rates. These measure processing, not accounting accuracy.
- **Layouts** groups likely templates by type, format, vendor hint and a controlled list of field names. Unresolved means there was no usable header signature. Distinct layouts can share an ID.
- **Results** lists anonymous file IDs, duplicates by SHA-256 of file bytes, parser status, issue category and previous-run comparison. Filter for Lost output, Output changed, Status changed or Warnings changed to investigate possible regressions. Same means matching tracked values only. Removed files are absent. Warning comparisons use counts.
- **Keep JSON files private.** The matching .private-index.json maps run-specific IDs to relative paths. The checkpoint and previous.json store local fingerprints and scan state. Only consider sharing the Excel report after reviewing it and confirming authorization. It excludes filenames, raw errors, cell values and extracted text. Retain local files according to your data policy.

## Scope and limits

The scanner ignores symlinks, Office lock files and unrelated extensions. XLS, XLSB, XLSM and CSV are counted as unsupported. PDF and XLSX candidates up to 64 MiB are sampled (first two PDF pages or first 70 rows on up to three worksheets). Files are processed one at a time, with a two-minute worker timeout per document. Scans do not perform OCR. Review unclassified items and unexpected failures locally.

The CLI calls the same rent roll workbook builders, PDF extractor and processIE function as Keystone. Each I&E file is tested independently, so missing companion statements may cause warnings. Multi-file combinations and web upload limits are outside this test. Output workbooks stay in memory. The tool reopens each output and checks populated rows against reported counts and looks for numeric data. It retains built-in parser validations but does not independently reconcile source totals or verify every row. Confirm representative examples before release.

Run `npm run test:discovery` to exercise synthetic inputs and private-report separation.
