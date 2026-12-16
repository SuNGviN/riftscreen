@echo off
rem Builds RiftScreen: dist\RiftScreen (portable folder), dist\RiftScreen-<version>-portable.zip
rem and, if Inno Setup 6 is installed, dist\RiftScreen-<version>-setup.exe.
setlocal
cd /d "%~dp0"
call "%~dp0start.bat" --setup-only || goto fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\build.ps1" -Python "%~dp0.venv\Scripts\python.exe" || goto fail
start "" explorer "dist"
pause
exit /b 0

:fail
echo Build failed - see the messages above.
pause
exit /b 1
