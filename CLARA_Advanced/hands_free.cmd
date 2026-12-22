@echo off
cd /d "%~dp0"
title CLARA
if not exist .venv\Scripts\python.exe echo Run run.cmd once first. && pause && exit /b 1
.venv\Scripts\python.exe main.py --wake
pause
