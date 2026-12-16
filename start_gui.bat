@echo off
rem Opens the RiftScreen window from the source code (no console).
setlocal
cd /d "%~dp0"
call "%~dp0start.bat" --setup-only || exit /b 1
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0server\app.py" %*
