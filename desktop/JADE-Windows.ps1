# Optional Windows PowerShell entry point. No elevation or execution policy changes.
[CmdletBinding()]
param(
    [string[]] $InputPath = @(),
    [switch] $Launch,
    [switch] $SelfTest
)
$ErrorActionPreference = 'Stop'

function Get-JadeAvailability([long] $Attributes) {
    # Offline, RecallOnOpen, RecallOnDataAccess. Do not read cloud file contents.
    if ($Attributes -band 0x441000) { return 'Download first' }
    if ($Attributes -band 0x400) { return 'Check provider or link' }
    return 'No recall flag'
}

if ($SelfTest) {
    foreach ($flag in @(0x1000, 0x40000, 0x400000, 0x401400)) {
        if ((Get-JadeAvailability $flag) -ne 'Download first') { throw 'Missing recall flag' }
    }
    if ((Get-JadeAvailability 32) -ne 'No recall flag') { throw 'Unexpected recall flag' }
    if ((Get-JadeAvailability 1024) -ne 'Check provider or link') { throw 'Link not flagged' }
    return
}

$ready = $true
foreach ($path in $InputPath) {
    $item = Get-Item -LiteralPath $path -Force
    if ($item.PSIsContainer) { throw 'Select individual files.' }
    $state = Get-JadeAvailability ([long]$item.Attributes)
    [pscustomobject]@{ File = $item.Name; Availability = $state; Bytes = $item.Length }
    if ($state -ne 'No recall flag') { $ready = $false }
}
if (-not $ready) { throw 'Check local availability with your sync provider before launching.' }
Write-Host 'Windows file flags cannot prove that every byte is local.'
Get-Command wsl.exe -ErrorAction Stop | Out-Null
wsl.exe --list --verbose
if ($LASTEXITCODE -ne 0) { throw 'Check your default WSL2 distribution.' }
wsl.exe -- bash -lc 'test -x ~/jade-1.3.0/run-oneclick.sh && ~/jade-1.3.0/venv/bin/jade --version && docker info > /dev/null'
if ($LASTEXITCODE -ne 0) { throw 'Check the JADE installation and Docker Desktop WSL integration.' }
if (-not $Launch) { return }

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Icon = [System.Drawing.SystemIcons]::Application
$tray.Text = 'JADE 1.3.0'
$tray.Visible = $true
$server = New-Object System.Diagnostics.Process
$server.StartInfo.FileName = 'wsl.exe'
$server.StartInfo.Arguments = '-- bash -lc "export JADE_TRAY=1 && exec ~/jade-1.3.0/run-oneclick.sh"'
$server.StartInfo.UseShellExecute = $false
$server.StartInfo.RedirectStandardOutput = $true
try {
    if (-not $server.Start()) { throw 'Unable to launch WSL.' }
    Write-Host 'Keep this window open. Minimize it while using JADE.'
    $line = $server.StandardOutput.ReadLineAsync()
    while ($true) {
        [System.Windows.Forms.Application]::DoEvents()
        if (-not $line.Wait(200)) { continue }
        if ($null -eq $line.Result) { break }
        if ($line.Result -cmatch '^JADE_JOB (COMPLETED|FAILED|CANCELLED|WARNING)$') {
            $tray.Text = 'JADE ' + $Matches[1]
            $tray.ShowBalloonTip(5000, 'JADE', $Matches[1], [System.Windows.Forms.ToolTipIcon]::Info)
        }
        $line = $server.StandardOutput.ReadLineAsync()
    }
    $server.WaitForExit()
    if ($server.ExitCode -ne 0) { throw 'JADE exited. Check WSL using the standard launcher.' }
} finally {
    $tray.Dispose()
    $server.Dispose()
}
