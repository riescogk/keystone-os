@echo off
setlocal
cd /d "%~dp0"
where python >NUL 2>NUL
if errorlevel 1 (
 echo Python 3.10 or newer is required. Install it, then rerun this file.
 pause
 exit /b 1
)
start "" "http://127.0.0.1:8765"
python smart_web.py --port 8765
if errorlevel 1 pause
