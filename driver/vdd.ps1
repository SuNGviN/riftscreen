# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
# RiftScreen — Virtual Display Driver helper.
#
#   vdd.ps1 install   [-Quiet]   install the driver without extra windows (asks for admin rights)
#   vdd.ps1 uninstall [-Quiet]   remove the virtual display device and the driver package
#   vdd.ps1 status               show whether the driver is installed
#
# install also creates two scheduled tasks, "RiftScreen Virtual Display On/Off", that only
# enable/disable the virtual display device. RiftScreen runs them (no UAC prompt) so that the
# virtual monitor exists only while RiftScreen serves: otherwise Windows can attach it again
# by itself when another monitor or a projector is connected.
#
# The driver is the open-source Virtual Display Driver (MIT) by VirtualDrivers:
# https://github.com/VirtualDrivers/Virtual-Display-Driver
# Release builds of RiftScreen carry the driver and nefcon (MIT, by Nefarius) in driver\files.
# When they are missing (running from source), they are downloaded from GitHub.
param(
    [Parameter(Position = 0)][ValidateSet('install', 'uninstall', 'status')][string]$Action = 'install',
    [switch]$Quiet
)
$ErrorActionPreference = 'Stop'
$DriverUrl  = 'https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/download/25.7.23/VirtualDisplayDriver-x86.Driver.Only.zip'
$NefconUrl  = 'https://github.com/nefarius/nefcon/releases/download/v1.14.0/nefcon_v1.14.0.zip'
$VcRedistUrl = 'https://aka.ms/vs/17/release/vc_redist.x64.exe'
$HardwareId = 'Root\MttVDD'
$SettingsDir = 'C:\VirtualDisplayDriver'
$Files = Join-Path $PSScriptRoot 'files'

function Say($text, $color = 'Gray') { Write-Host $text -ForegroundColor $color }
function Finish($code) {
    if (-not $Quiet) { Write-Host ''; Read-Host 'Press Enter to close' | Out-Null }
    exit $code
}
function Get-VddDevice([switch]$All) {
    Get-PnpDevice -Class Display -PresentOnly:(-not $All) -ErrorAction SilentlyContinue |
        Where-Object { $_.HardwareID -contains $HardwareId -or $_.InstanceId -match 'MttVDD' -or $_.FriendlyName -match 'Virtual Display Driver' }
}
$TaskOn  = 'RiftScreen Virtual Display On'
$TaskOff = 'RiftScreen Virtual Display Off'

function New-PowerTaskXml([bool]$On) {
    $verb = if ($On) { 'Enable' } else { 'Disable' }
    # Runs as SYSTEM, a fixed command only (no script file that a user could change).
    $cmd = "Get-PnpDevice -Class Display -ErrorAction SilentlyContinue | Where-Object { `$_.HardwareID -contains 'Root\MttVDD' -or `$_.InstanceId -match 'MttVDD' -or `$_.FriendlyName -match 'Virtual Display Driver' } | $verb-PnpDevice -Confirm:`$false"
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    $what = if ($On) { 'on' } else { 'off' }
    return @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Author>RiftScreen</Author>
    <Description>RiftScreen: switch the virtual display device $what (started by RiftScreen).</Description>
    <SecurityDescriptor>D:(A;;FA;;;SY)(A;;FA;;;BA)(A;;FRFX;;;AU)</SecurityDescriptor>
  </RegistrationInfo>
  <Principals>
    <Principal id="System">
      <UserId>S-1-5-18</UserId>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>Queue</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <AllowHardTerminate>true</AllowHardTerminate>
    <ExecutionTimeLimit>PT2M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="System">
    <Exec>
      <Command>powershell.exe</Command>
      <Arguments>-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -EncodedCommand $enc</Arguments>
    </Exec>
  </Actions>
</Task>
"@
}

function Install-PowerTasks {
    Say 'Scheduled tasks that switch the virtual display on/off for RiftScreen'
    $svc = New-Object -ComObject Schedule.Service
    $svc.Connect()
    $root = $svc.GetFolder('\')
    foreach ($t in @(@{ Name = $TaskOn; On = $true }, @{ Name = $TaskOff; On = $false })) {
        # 6 = create or update; 5 = run as the service account given in the XML (SYSTEM)
        $task = $root.RegisterTask($t.Name, (New-PowerTaskXml $t.On), 6, 'SYSTEM', $null, 5)
        # any signed-in user may read and start these two tasks (but not change them)
        $task.SetSecurityDescriptor('D:(A;;FA;;;SY)(A;;FA;;;BA)(A;;FRFX;;;AU)', 0)
    }
}

function Remove-PowerTasks {
    foreach ($name in @($TaskOn, $TaskOff)) {
        schtasks.exe /delete /tn $name /f 2>$null | Out-Null
    }
}

# RiftScreen 1.3 matches the device's screen (up to 144 Hz). The driver's own settings file
# offers 60-244 Hz for every mode, but older or edited ones may not: add what is missing.
$NeededRates = @(60, 90, 120, 144)
function Update-RefreshRates([string]$Path) {
    if (-not (Test-Path $Path)) { return $false }
    $xml = New-Object System.Xml.XmlDocument
    $xml.PreserveWhitespace = $true
    $xml.Load($Path)
    $root = $xml.DocumentElement
    $global = $root.SelectSingleNode('global')
    if (-not $global) {
        $global = $xml.CreateElement('global')
        [void]$global.AppendChild($xml.CreateWhitespace("`n    "))
        [void]$root.PrependChild($global)
        [void]$root.PrependChild($xml.CreateWhitespace("`n    "))
    }
    $have = @($global.SelectNodes('g_refresh_rate') | ForEach-Object { [int]($_.InnerText.Trim()) })
    $added = @()
    foreach ($hz in $NeededRates) {
        if ($have -contains $hz) { continue }
        $e = $xml.CreateElement('g_refresh_rate')
        $e.InnerText = "$hz"
        $last = $global.LastChild
        if ($last -and $last.NodeType -eq [System.Xml.XmlNodeType]::Whitespace) {
            [void]$global.InsertBefore($xml.CreateWhitespace("`n        "), $last)
            [void]$global.InsertBefore($e, $last)
        } else {
            [void]$global.AppendChild($xml.CreateWhitespace("`n        "))
            [void]$global.AppendChild($e)
        }
        $added += $hz
    }
    if (-not $added.Count) { Say "Refresh rates: $($NeededRates -join ', ') Hz are already there"; return $false }
    Copy-Item $Path "$Path.$(Get-Date -Format 'yyyyMMdd-HHmmss').bak"
    $ws = New-Object System.Xml.XmlWriterSettings
    $ws.Encoding = New-Object System.Text.UTF8Encoding($false)
    $writer = [System.Xml.XmlWriter]::Create($Path, $ws)
    try { $xml.Save($writer) } finally { $writer.Close() }
    Say "Refresh rates added: $($added -join ', ') Hz" Green
    return $true
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if ($Action -eq 'status') {
    $d = Get-VddDevice
    if ($d) { Say "Virtual Display Driver is installed: $($d.Status) — $($d.FriendlyName)" Green; exit 0 }
    Say 'Virtual Display Driver is not installed.' Yellow; exit 1
}

# everything else needs administrator rights: restart elevated
if (-not (Test-Admin)) {
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", $Action)
    if ($Quiet) { $argList += '-Quiet' }
    try {
        $p = Start-Process powershell.exe -ArgumentList $argList -Verb RunAs -PassThru -Wait
        exit $p.ExitCode
    } catch {
        Say 'Administrator rights are needed to install a driver.' Red
        exit 2
    }
}

function Get-Download($url, $name) {
    $tmp = Join-Path $env:TEMP 'RiftScreen-driver'
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $out = Join-Path $tmp $name
    Say "Downloading $url"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
    return $out
}

function Find-DriverFiles {
    $inf = Join-Path $Files 'VirtualDisplayDriver\MttVDD.inf'
    $nef = Join-Path $Files 'nefcon\x64\nefconw.exe'
    if ((Test-Path $inf) -and (Test-Path $nef)) { return @{ Inf = $inf; Nefcon = $nef } }
    Say 'The driver is not bundled here — downloading it from GitHub.' Yellow
    $tmp = Join-Path $env:TEMP 'RiftScreen-driver'
    Expand-Archive -Force -Path (Get-Download $DriverUrl 'driver.zip') -DestinationPath (Join-Path $tmp 'drv')
    Expand-Archive -Force -Path (Get-Download $NefconUrl 'nefcon.zip') -DestinationPath (Join-Path $tmp 'nefcon')
    return @{ Inf = (Join-Path $tmp 'drv\VirtualDisplayDriver\MttVDD.inf'); Nefcon = (Join-Path $tmp 'nefcon\x64\nefconw.exe') }
}

function Install-VcRedist {
    $key = 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64'
    $have = Get-ItemProperty -Path $key -ErrorAction SilentlyContinue
    if ($have -and $have.Installed -eq 1) { return }
    Say '[1/4] Microsoft Visual C++ Redistributable (the driver needs it)'
    $exe = Join-Path $Files 'vc_redist.x64.exe'
    if (-not (Test-Path $exe)) { $exe = Get-Download $VcRedistUrl 'vc_redist.x64.exe' }
    $p = Start-Process -FilePath $exe -ArgumentList '/install', '/quiet', '/norestart' -Wait -PassThru
    if ($p.ExitCode -notin 0, 1638, 3010) { Say "  vc_redist exit code $($p.ExitCode)" Yellow }
}

if ($Action -eq 'install') {
    try {
        if (Get-VddDevice) {
            Install-PowerTasks
            if (Update-RefreshRates (Join-Path $SettingsDir 'vdd_settings.xml')) {
                # the driver reads its settings when it starts: restart it if it is on now
                $on = @(Get-VddDevice | Where-Object { $_.Status -eq 'OK' })
                if ($on.Count) {
                    Say 'Restarting the driver (screens may blink)...'
                    $on | Disable-PnpDevice -Confirm:$false
                    Start-Sleep -Seconds 2
                    $on | Enable-PnpDevice -Confirm:$false
                }
            }
            Say 'Virtual Display Driver is already installed. RiftScreen can now switch it on and off by itself.' Green
            Finish 0
        }
        Install-VcRedist
        $f = Find-DriverFiles

        # The driver is signed through SignPath; trusting its publisher avoids Windows'
        # "Would you like to install this device software?" prompt (same as the upstream installer).
        Say '[2/4] Trusting the driver publisher certificate'
        $cat = Join-Path (Split-Path $f.Inf) 'mttvdd.cat'
        $certs = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2Collection
        $certs.Import([IO.File]::ReadAllBytes($cat))
        $store = New-Object System.Security.Cryptography.X509Certificates.X509Store('TrustedPublisher', 'LocalMachine')
        $store.Open('ReadWrite')
        foreach ($c in $certs) { $store.Add($c) }
        $store.Close()

        Say '[3/4] Settings file (C:\VirtualDisplayDriver\vdd_settings.xml)'
        New-Item -ItemType Directory -Force -Path $SettingsDir | Out-Null
        $settings = Join-Path $SettingsDir 'vdd_settings.xml'
        if (-not (Test-Path $settings)) { Copy-Item (Join-Path (Split-Path $f.Inf) 'vdd_settings.xml') $settings }
        [void](Update-RefreshRates $settings)

        Install-PowerTasks

        Say '[4/4] Installing the driver'
        Push-Location (Split-Path $f.Inf)
        & $f.Nefcon install (Split-Path $f.Inf -Leaf) $HardwareId
        $code = $LASTEXITCODE
        Pop-Location
        for ($i = 0; $i -lt 20 -and -not (Get-VddDevice); $i++) { Start-Sleep -Milliseconds 500 }
        if (Get-VddDevice) {
            # no virtual monitor until RiftScreen starts serving
            Start-Sleep -Seconds 2
            Get-VddDevice | Disable-PnpDevice -Confirm:$false -ErrorAction SilentlyContinue
            Say 'Done: Virtual Display Driver is installed. RiftScreen switches the virtual display on while it runs.' Green
            Finish 0
        }
        Say "The device did not appear (nefcon exit code $code). Try again, or install it with Virtual Driver Control: https://github.com/VirtualDrivers/Virtual-Display-Driver/releases" Red
        Finish 1
    } catch {
        Say "Error: $($_.Exception.Message)" Red
        Finish 1
    }
}

if ($Action -eq 'uninstall') {
    try {
        Remove-PowerTasks
        foreach ($d in @(Get-VddDevice -All)) {
            Say "Removing device $($d.InstanceId)"
            pnputil /remove-device "$($d.InstanceId)" | Out-Null
        }
        $pkgs = Get-WindowsDriver -Online -ErrorAction SilentlyContinue | Where-Object { $_.OriginalFileName -match 'mttvdd\.inf$' }
        foreach ($p in $pkgs) {
            Say "Removing driver package $($p.Driver)"
            pnputil /delete-driver $p.Driver /uninstall /force | Out-Null
        }
        if (Get-VddDevice) {
            Say 'The device is still there. Remove it in Device Manager → Display adapters → Virtual Display Driver → Uninstall device.' Yellow
            Finish 1
        }
        Say 'Virtual Display Driver removed. Settings stay in C:\VirtualDisplayDriver.' Green
        Finish 0
    } catch {
        Say "Error: $($_.Exception.Message)" Red
        Finish 1
    }
}
