@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env >nul
echo Paste your key after ANTHROPIC_API_KEY= then save and close Notepad.
notepad .env
