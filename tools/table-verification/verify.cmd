@echo off
setlocal
if "%~2"=="" (
 echo Usage: verify.cmd "C:\path\report.doc" "C:\path\source.xlsm" ["C:\path\output"] ["C:\path\confirmed-source-map.csv"]
 echo This checks conservatively aligned cells. All differences are preliminary; no PASS.
 exit /b 2
)
set "OUT=%~3"
if not defined OUT set "OUT=%LOCALAPPDATA%\Keystone\TableVerification\output"
set "MANUALMAP=%~4"
set "MAPARG="
if defined MANUALMAP set MAPARG=--manual-map "%MANUALMAP%"
where py >nul 2>&1
if not errorlevel 1 (
 py -3 "%~dp0verify_word_excel.py" --word "%~1" --excel "%~2" --out "%OUT%" %MAPARG%
) else (
 python "%~dp0verify_word_excel.py" --word "%~1" --excel "%~2" --out "%OUT%" %MAPARG%
)
if errorlevel 1 exit /b 1
echo Results: %OUT%
exit /b 0
