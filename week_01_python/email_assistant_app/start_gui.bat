@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m email_assistant_app.gui
if errorlevel 1 pause
