@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run run.cmd once first to install dependencies.
  pause
  exit /b 1
)
.venv\Scripts\python.exe web_server.py
pause
