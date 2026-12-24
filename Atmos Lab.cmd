@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python server.py --open-lab --port 0
) else (
  py -3 server.py --open-lab --port 0
)
if errorlevel 1 pause
