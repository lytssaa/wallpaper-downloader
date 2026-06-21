@echo off
cd /d "%~dp0"
taskkill /f /im pythonw.exe 2>nul
echo Stopped.
timeout /t 2 /nobreak >nul
