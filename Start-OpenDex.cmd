@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m opendex --open --port 0
) else (
  python -m opendex --open --port 0
)
if errorlevel 1 pause
