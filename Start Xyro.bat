@echo off
title Xyro
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Xyro's Python environment is missing. Ask Claude to set it up again.
  pause
  exit /b 1
)
start "" http://127.0.0.1:8800
".venv\Scripts\python.exe" -m xyro.server
pause
