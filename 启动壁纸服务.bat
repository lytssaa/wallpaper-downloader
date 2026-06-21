@echo off
cd /d "%~dp0"
taskkill /f /im python.exe 2>nul
timeout /t 2 /nobreak >nul
start /min "" "C:\Users\17165\.workbuddy\binaries\python\versions\3.13.12\python.exe" tray_server.py
echo Service starting at http://127.0.0.1:8080
echo Tray icon in system tray. Window auto-hides.
timeout /t 3 /nobreak >nul
exit
