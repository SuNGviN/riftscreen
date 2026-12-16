@echo off
setlocal
cd /d "%~dp0"
set "VENV=%~dp0.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "RETRIED="
if exist "%VPY%" goto checkpip

:create
echo [RiftScreen] Creating a Python environment...
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython
%PY% -m venv "%VENV%" || goto fail

:checkpip
rem a broken or half-created .venv has no pip: repair it, or recreate it once
"%VPY%" -m pip --version >nul 2>&1 && goto deps
echo [RiftScreen] pip is missing in .venv - repairing...
"%VPY%" -m ensurepip --upgrade >nul 2>&1
"%VPY%" -m pip --version >nul 2>&1 && goto deps
if defined RETRIED goto fail
set "RETRIED=1"
echo [RiftScreen] Recreating the Python environment...
rmdir /s /q "%VENV%"
goto create

:deps
rem (re)install packages whenever requirements.txt has changed
fc /b requirements.txt "%VENV%\installed-requirements.txt" >nul 2>&1 && goto run
echo [RiftScreen] Installing / updating Python packages...
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto fail
rem the program window (WebView2); optional - without it the window opens in Edge
"%VPY%" -m pip install --disable-pip-version-check -q "pywebview>=5" >nul 2>&1 || echo [RiftScreen] pywebview could not be installed - the window will open in Edge instead.
copy /y requirements.txt "%VENV%\installed-requirements.txt" >nul

:run
if "%~1"=="--setup-only" exit /b 0
"%VPY%" server\riftscreen.py %*
echo.
pause
exit /b 0

:nopython
echo Python 3.9+ was not found. Install it with:
echo     winget install Python.Python.3.12
echo then run start.bat again.
pause
exit /b 1

:fail
echo Setup failed - see the messages above.
echo If it keeps failing, close all RiftScreen windows, delete the .venv folder and run start.bat again.
pause
exit /b 1
