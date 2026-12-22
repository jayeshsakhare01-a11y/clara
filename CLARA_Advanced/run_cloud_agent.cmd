@echo off
cd /d "%~dp0"
title CLARA Cloud Desktop Agent
if not exist .venv\Scripts\python.exe (
  echo First run: creating the CLARA Python environment...
  python -m venv .venv
  if errorlevel 1 goto failed
  .venv\Scripts\python.exe -m pip install --upgrade pip
  if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
if not exist .env copy .env.example .env >nul
.venv\Scripts\python.exe cloud_agent.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo CLARA Cloud Agent could not start. Send this terminal output for help.
pause
