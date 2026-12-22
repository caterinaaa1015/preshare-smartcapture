@echo off
setlocal
cd /d "%~dp0"
title PreShare Smart Capture
if not exist ".venv\Scripts\python.exe" (
    py -3.12 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" launch.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo PreShare could not start. Check Python 3.12, Node.js 22 and the messages above.
pause
exit /b 1
