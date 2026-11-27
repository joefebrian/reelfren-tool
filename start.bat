@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing .venv. From this folder run:
  echo   py -3 -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -e .
  echo   .venv\Scripts\python.exe -m playwright install chromium
  exit /b 1
)
".venv\Scripts\python.exe" -m reelfren_tool.gui
