@echo off
setlocal
if "%~1"=="" (
  echo Usage: run.cmd "C:\path\report.doc" ["C:\path\results"] ["C:\path\checked-page-map.csv"]
  echo Alternatively pass a folder containing .doc or .docx reports.
  exit /b 2
)
set "OUT=%~2"
if not defined OUT set "OUT=%LOCALAPPDATA%\Keystone\TableVerification\output"
set "PAGEMAP=%~3"
set "PAGEARG="
if defined PAGEMAP set PAGEARG=--page-map "%PAGEMAP%"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0extract_word_tables.py" "%~1" --out "%OUT%" %PAGEARG%
) else (
  python "%~dp0extract_word_tables.py" "%~1" --out "%OUT%" %PAGEARG%
)
if errorlevel 1 exit /b 1
echo Results: %OUT%
exit /b 0
