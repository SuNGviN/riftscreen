@echo off
rem Removes the Virtual Display Driver (asks for administrator rights).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0vdd.ps1" uninstall
