@echo off
rem Opens the RiftScreen viewer full screen on a second Windows PC (Edge or Chrome).
rem The page is treated as a secure origin, so smooth H.264 video works without HTTPS.
setlocal
cd /d "%~dp0"
set "ADDR="
set "PROFILE=%LOCALAPPDATA%\RiftScreenClient"
if not exist "%PROFILE%" mkdir "%PROFILE%"
if exist "%PROFILE%\address.txt" set /p ADDR=<"%PROFILE%\address.txt"
set /p "ADDR=Server address, e.g. 192.168.1.23:8765 [%ADDR%]: "
if not defined ADDR goto noaddr
rem a pasted link is fine too: drop http(s)://, the path and ?pin=...
set "ADDR=%ADDR:https://=%"
set "ADDR=%ADDR:http://=%"
for /f "tokens=1 delims=/?" %%a in ("%ADDR%") do set "ADDR=%%a"
echo %ADDR%| findstr ":" >nul || set "ADDR=%ADDR%:8765"
>"%PROFILE%\address.txt" echo %ADDR%

set "ORIGIN=http://%ADDR%"
set "FLAGS=--app=%ORIGIN%/ --start-fullscreen --user-data-dir="%PROFILE%" --unsafely-treat-insecure-origin-as-secure=%ORIGIN%"
start "" msedge %FLAGS% 2>nul || start "" chrome %FLAGS%
exit /b 0

:noaddr
echo The address is shown in the server window on the main PC.
pause
exit /b 1
