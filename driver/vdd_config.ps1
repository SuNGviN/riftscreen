# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
<#
.SYNOPSIS
  Virtual Display Driver settings: modes (resolutions), number of virtual displays, restart.

.EXAMPLE
  .\vdd_config.ps1                                   # show the current settings
  .\vdd_config.ps1 -AddResolution 2360x1640          # add a mode for a tablet
  .\vdd_config.ps1 -AddResolution 2560x1600,1600x2560
  .\vdd_config.ps1 -Count 2                          # two virtual displays
  .\vdd_config.ps1 -Restart                          # restart the driver

  If PowerShell refuses to run the script:
  powershell -ExecutionPolicy Bypass -File .\vdd_config.ps1 -AddResolution 2360x1640
#>
param(
    [string[]]$AddResolution,
    [int]$Refresh = 60,
    [ValidateRange(0, 16)][int]$Count = 0,
    [switch]$Restart,
    [switch]$Show,
    [string]$SettingsPath = 'C:\VirtualDisplayDriver\vdd_settings.xml'
)
$ErrorActionPreference = 'Stop'

# "-AddResolution a,b" arrives as one string when the script is started with -File
$AddResolution = @($AddResolution | ForEach-Object { $_ -split '[,; ]+' } | Where-Object { $_ })

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-VddDevice {
    Get-PnpDevice -Class Display -ErrorAction SilentlyContinue |
        Where-Object { $_.FriendlyName -match 'Virtual Display' -or $_.InstanceId -match 'MttVDD' }
}

$needAdmin = ($AddResolution.Count -gt 0) -or ($Count -gt 0) -or $Restart
if ($needAdmin -and -not (Test-Admin)) {
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit', '-File', "`"$PSCommandPath`"")
    if ($AddResolution.Count) { $a += '-AddResolution'; $a += ($AddResolution -join ',') }
    if ($Refresh -ne 60) { $a += '-Refresh'; $a += "$Refresh" }
    if ($Count -gt 0) { $a += '-Count'; $a += "$Count" }
    if ($Restart) { $a += '-Restart' }
    if ($Show) { $a += '-Show' }
    $a += '-SettingsPath'; $a += "`"$SettingsPath`""
    Write-Host 'Administrator rights are needed - opening an elevated PowerShell window...'
    Start-Process powershell.exe -Verb RunAs -ArgumentList $a
    exit
}

if (-not (Test-Path $SettingsPath)) {
    Write-Host "$SettingsPath not found. Is the driver installed? Run driver\install_driver.bat" -ForegroundColor Red
    exit 1
}

$xml = New-Object System.Xml.XmlDocument
$xml.PreserveWhitespace = $true
$xml.Load($SettingsPath)
$root = $xml.DocumentElement
$changed = $false

function Get-OrCreate($parent, [string]$name) {
    $node = $parent.SelectSingleNode($name)
    if (-not $node) {
        $node = $xml.CreateElement($name)
        [void]$parent.AppendChild($node)
    }
    return $node
}

function Add-Child($parent, $node) {
    # keep the file readable: put the new element on its own line before the closing tag
    $last = $parent.LastChild
    $indent = $xml.CreateWhitespace("`n        ")
    if ($last -and $last.NodeType -eq [System.Xml.XmlNodeType]::Whitespace) {
        [void]$parent.InsertBefore($indent, $last)
        [void]$parent.InsertBefore($node, $last)
    } else {
        [void]$parent.AppendChild($indent)
        [void]$parent.AppendChild($node)
    }
}

if ($Count -gt 0) {
    $monitors = Get-OrCreate $root 'monitors'
    (Get-OrCreate $monitors 'count').InnerText = "$Count"
    $changed = $true
    Write-Host "Virtual displays: $Count" -ForegroundColor Green
}

foreach ($res in $AddResolution) {
    if ($res -notmatch '^\s*(\d{3,5})\s*[xXхХ×*]\s*(\d{3,5})\s*$') {
        Write-Host "Skipping '$res': use the format 2360x1640" -ForegroundColor Yellow
        continue
    }
    $w = [int]$Matches[1]; $h = [int]$Matches[2]
    $resolutions = Get-OrCreate $root 'resolutions'
    $exists = $resolutions.SelectNodes('resolution') | Where-Object {
        $_.SelectSingleNode('width').InnerText.Trim() -eq "$w" -and
        $_.SelectSingleNode('height').InnerText.Trim() -eq "$h"
    }
    if ($exists) { Write-Host "Mode ${w}x${h} is already there"; continue }
    $r = $xml.CreateElement('resolution')
    foreach ($pair in @(@('width', $w), @('height', $h), @('refresh_rate', $Refresh))) {
        $e = $xml.CreateElement($pair[0])
        $e.InnerText = "$($pair[1])"
        [void]$r.AppendChild($e)
    }
    Add-Child $resolutions $r
    $changed = $true
    Write-Host "Added mode ${w}x${h} @ $Refresh Hz" -ForegroundColor Green
}

if ($changed) {
    $backup = "$SettingsPath.$(Get-Date -Format 'yyyyMMdd-HHmmss').bak"
    Copy-Item $SettingsPath $backup
    $ws = New-Object System.Xml.XmlWriterSettings
    $ws.Encoding = New-Object System.Text.UTF8Encoding($false)
    $writer = [System.Xml.XmlWriter]::Create($SettingsPath, $ws)
    try { $xml.Save($writer) } finally { $writer.Close() }
    Write-Host "Saved. Backup: $backup"
    $Restart = $true
}

if ($Restart) {
    $dev = Get-VddDevice
    if (-not $dev) {
        Write-Host 'The "Virtual Display Driver" device is not in Device Manager' -ForegroundColor Red
    } else {
        Write-Host 'Restarting the driver (screens may blink)...'
        $dev | Disable-PnpDevice -Confirm:$false
        Start-Sleep -Seconds 2
        $dev | Enable-PnpDevice -Confirm:$false
        Write-Host 'Done. If the virtual display does not appear, press Win+P -> Extend.' -ForegroundColor Green
    }
}

if ($Show -or -not $needAdmin) {
    Write-Host ""
    Write-Host "Settings file: $SettingsPath"
    $countNode = $root.SelectSingleNode('monitors/count')
    Write-Host "Virtual displays: $(if ($countNode) { $countNode.InnerText } else { '?' })"
    Write-Host 'Modes:'
    foreach ($r in $root.SelectNodes('resolutions/resolution')) {
        $rw = $r.SelectSingleNode('width').InnerText.Trim()
        $rh = $r.SelectSingleNode('height').InnerText.Trim()
        $rr = $r.SelectSingleNode('refresh_rate')
        Write-Host ("  {0}x{1} @ {2} Hz" -f $rw, $rh, $(if ($rr) { $rr.InnerText.Trim() } else { '?' }))
    }
    $dev = Get-VddDevice
    if ($dev) { $dev | Format-Table -AutoSize Status, FriendlyName, InstanceId | Out-String | Write-Host }
    else { Write-Host 'The "Virtual Display Driver" device was not found' -ForegroundColor Yellow }
}
