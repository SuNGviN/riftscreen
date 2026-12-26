# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
# Builds RiftScreen for release:
#   dist\RiftScreen\                      the program folder (portable)
#   dist\RiftScreen-<ver>-portable.zip    that folder packed
#   dist\RiftScreen-<ver>-setup.exe       the installer (when Inno Setup 6 is installed)
#   dist\SHA256SUMS.txt
#
#   powershell -ExecutionPolicy Bypass -File tools\build.ps1 [-Python path\to\python.exe] [-RequireInstaller]
#   ... -Diag   diagnostic build: dist\RiftScreen-<ver>-diag.zip only (writes statistics to files; never released)
param(
    [string]$Python = 'python',
    [switch]$SkipDeps,          # the Python packages are already installed
    [switch]$RequireInstaller,  # fail when Inno Setup is missing (CI)
    [string]$AppUrl = '',       # shown in "Apps & features", e.g. https://github.com/you/RiftScreen
    [switch]$Diag               # diagnostic build (see above)
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Run($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe failed with exit code $LASTEXITCODE" }
}
function Download($url, $out) {
    if (Test-Path $out) { return }
    Write-Host "  downloading $url"
    New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
}

if (-not $AppUrl) {    # https://github.com/<you>/RiftScreen from the git remote, when there is one
    $remote = (& git config --get remote.origin.url 2>$null)
    if ($remote -match 'github\.com[:/](.+?)(\.git)?$') { $AppUrl = "https://github.com/$($Matches[1])" }
}
$Version = (Select-String -Path server\riftscreen.py -Pattern "^VERSION = '(.+)'").Matches[0].Groups[1].Value
Write-Host "RiftScreen $Version"

Step 'Translations'
Run $Python @('tools\build_i18n.py')

if (-not $SkipDeps) {
    Step 'Python packages'
    Run $Python @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'requirements.txt', 'pyinstaller')
    # the program's own window (WebView2); without it RiftScreen would open in an Edge window
    Run $Python @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', 'pywebview>=5')
}

Step 'Window library check'
Run $Python @('-c', 'import webview, clr_loader, pythonnet; from webview.platforms import winforms; print("pywebview", webview.__version__ if hasattr(webview, "__version__") else "ok")')

Step 'Driver files (Virtual Display Driver + nefcon)'
# the same pinned versions as driver\vdd.ps1 uses
$vdd = Get-Content driver\vdd.ps1 -Raw
$driverUrl = [regex]::Match($vdd, "\`$DriverUrl\s*=\s*'([^']+)'").Groups[1].Value
$nefconUrl = [regex]::Match($vdd, "\`$NefconUrl\s*=\s*'([^']+)'").Groups[1].Value
$vcUrl = [regex]::Match($vdd, "\`$VcRedistUrl\s*=\s*'([^']+)'").Groups[1].Value
$files = Join-Path $Root 'driver\files'
if (-not (Test-Path "$files\VirtualDisplayDriver\MttVDD.inf")) {
    Download $driverUrl "build\downloads\driver.zip"
    Expand-Archive -Force -Path build\downloads\driver.zip -DestinationPath $files
}
if (-not (Test-Path "$files\nefcon\x64\nefconw.exe")) {
    Download $nefconUrl "build\downloads\nefcon.zip"
    Expand-Archive -Force -Path build\downloads\nefcon.zip -DestinationPath "$files\nefcon"
}
# only x64 is supported: keep the folder small
Get-ChildItem "$files\nefcon" -Directory | Where-Object Name -ne 'x64' | Remove-Item -Recurse -Force
Download $vcUrl 'build\vc_redist.x64.exe'      # goes into the installer, not into the portable zip

Step 'PyInstaller'
Get-ChildItem dist -File -ErrorAction SilentlyContinue | Where-Object Name -match '^RiftScreen-.*\.(zip|exe)$' | Remove-Item -Force
if (Test-Path dist\RiftScreen) { Remove-Item -Recurse -Force dist\RiftScreen }
Run $Python @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--windowed', '--onedir',
    '--name', 'RiftScreen', '--icon', 'assets\icon.ico', '--paths', 'server',
    '--add-data', 'server\web;web', '--add-data', 'assets\icon.ico;.',
    '--collect-all', 'av', '--collect-all', 'webview', '--collect-all', 'clr_loader', '--collect-all', 'pythonnet',
    '--hidden-import', 'clr', '--hidden-import', 'riftscreen', '--hidden-import', 'monitors',
    '--hidden-import', 'injector', '--hidden-import', 'certs', '--hidden-import', 'dxgi', '--hidden-import', 'rates', '--hidden-import', 'diag', 'server\app.py')

Step 'Program folder'
$app = 'dist\RiftScreen'
Copy-Item -Recurse -Force driver "$app\driver"
Copy-Item -Recurse -Force licenses "$app\licenses"
foreach ($f in 'firewall.bat', 'client.bat', 'README.md', 'README.ru.md', 'LICENSE', 'THIRD-PARTY-NOTICES.md') {
    Copy-Item -Force $f $app
}

if ($Diag) {
    Step 'Diagnostic zip'
    Set-Content -Encoding ascii "$app\diag.flag" 'RiftScreen diagnostic build: statistics go to data\stats. Delete this file to turn it off.'
    $zip = "dist\RiftScreen-$Version-diag.zip"
    if (Test-Path $zip) { Remove-Item -Force $zip }
    Compress-Archive -Path $app -DestinationPath $zip
    Write-Host "`nDone: $zip" -ForegroundColor Green
    return
}

Step 'Portable zip'
$zip = "dist\RiftScreen-$Version-portable.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path $app -DestinationPath $zip

Step 'Installer'
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { $iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source }
if ($iscc) {
    # older Inno Setup versions ship no Chinese messages: fetch them from the Inno Setup sources
    if (-not (Test-Path (Join-Path (Split-Path $iscc) 'Languages\ChineseSimplified.isl'))) {
        try {
            Download 'https://raw.githubusercontent.com/jrsoftware/issrc/main/Files/Languages/ChineseSimplified.isl' 'installer\lang\ChineseSimplified.isl'
        } catch { Write-Warning 'No Chinese messages for the installer: continuing without them.' }
    }
    $isccArgs = @("/DAppVersion=$Version", '/Qp')
    if ($AppUrl) { $isccArgs += "/DAppURL=$AppUrl" }
    Run $iscc ($isccArgs + 'installer\RiftScreen.iss')
} elseif ($RequireInstaller) {
    throw 'Inno Setup 6 (ISCC.exe) was not found.'
} else {
    Write-Warning 'Inno Setup 6 is not installed: skipping the installer (https://jrsoftware.org/isdl.php).'
}

Step 'Checksums'
Get-ChildItem dist -File | Where-Object { $_.Name -match '\.(zip|exe)$' } | ForEach-Object {
    '{0}  {1}' -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name
} | Set-Content -Encoding ascii dist\SHA256SUMS.txt

Write-Host "`nDone:" -ForegroundColor Green
Get-ChildItem dist -File | ForEach-Object { '  dist\{0}  ({1:N1} MB)' -f $_.Name, ($_.Length / 1MB) }
