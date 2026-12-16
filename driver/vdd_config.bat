@echo off
rem Wrapper so the PowerShell script runs regardless of the execution policy.
rem Examples:  vdd_config.bat -AddResolution 2360x1640    vdd_config.bat -Count 2
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0vdd_config.ps1" %*
if "%~1"=="" pause
