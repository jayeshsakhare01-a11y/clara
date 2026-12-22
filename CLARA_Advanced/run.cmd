@echo off
cd /d "%~dp0"
title CLARA
.venv\Scripts\python.exe -c "import sounddevice, speech_recognition, dotenv, pytest, anthropic, edge_tts, winrt.windows.media.control, winrt.windows.foundation.collections, pycaw" >nul 2>&1
if not errorlevel 1 goto start
echo First run: setting up JARVIS. This needs internet, please wait...
py -3.13 -m venv --clear .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
:start
if not exist .env copy .env.example .env >nul
.venv\Scripts\python.exe main.py
if errorlevel 1 goto failed
pause
exit /b 0
:failed
echo.
echo Something failed. Send a screenshot of this window.
pause
