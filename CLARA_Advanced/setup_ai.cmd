@echo off
where ollama >nul 2>&1
if errorlevel 1 goto missing
echo Downloading the free AI model. This is about 2 GB, please wait...
ollama pull llama3.2:3b
echo Finished. Now run run.cmd
pause
exit /b 0
:missing
echo First install Ollama from https://ollama.com then run this file again.
pause
