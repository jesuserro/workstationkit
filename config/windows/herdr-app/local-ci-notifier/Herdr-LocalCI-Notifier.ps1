<#
.SYNOPSIS
Native Windows toasts for WorkstationKit Local CI events.

.DESCRIPTION
Polls the read-only WSL collector (`collect.py notify`). The collector owns detection,
persistent dedup, baseline suppression of historical events and preferences; this host
script only displays what it returns. It does not depend on Herdr being open or on any
AI agent. Toast text contains no commands, logs, secrets or paths. Sound is off unless
the collector preferences enable it. Toasts carry no activation target, so clicking one
only dismisses it. At-most-once: the collector claims an event before it is shown, so a
crash between claim and display drops that toast instead of repeating it.

Windows Focus Assist / Do Not Disturb can still suppress toasts. They then appear only in
Action Center, or not at all, depending on the user's Windows settings.

.PARAMETER ConfigPath
JSON written by `herdr_app_profile.py`: distro, collector (WSL path), interval_seconds.

.PARAMETER Once
Poll one time and exit (no single-instance lock).

.PARAMETER DryRun
Print what would be shown. Passes --dry-run so no event is claimed.

.PARAMETER TestToast
Show one clearly labelled synthetic toast (no CI event, no collector call) to verify that
Windows displays notifications for this script. Use it for native acceptance.
#>
[CmdletBinding()]
param(
    [string]$ConfigPath,
    [switch]$Once,
    [switch]$DryRun,
    [switch]$TestToast
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# The Windows PowerShell AppUserModelID needs no registry registration.
$AppId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$ToastGroup = 'WorkstationKit.LocalCI'
$FailuresBeforeAlert = 6

function Remove-Control([string]$Text, [int]$Limit) {
    if ($null -eq $Text) { return '' }
    $clean = [regex]::Replace($Text, '[\x00-\x1f\x7f-\x9f\u2028\u2029]', ' ').Trim()
    if ($clean.Length -gt $Limit) { $clean = $clean.Substring(0, $Limit) }
    return $clean
}

function Read-Config([string]$Path) {
    $config = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($config.distro -notmatch '^[A-Za-z0-9._-]{1,64}$') { throw 'config_distro' }
    if ($config.collector -notmatch '^/[^"\x00-\x1f]{1,400}collect\.py$') { throw 'config_collector' }
    $interval = 10
    if ($config.PSObject.Properties.Name -contains 'interval_seconds') { $interval = [int]$config.interval_seconds }
    return [pscustomobject]@{
        Distro = [string]$config.distro
        Collector = [string]$config.collector
        Interval = [Math]::Min(120, [Math]::Max(5, $interval))
    }
}

function Invoke-Collector($Config, [bool]$Preview) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = 'wsl.exe'
    $suffix = ''
    if ($Preview) { $suffix = ' --dry-run' }
    # wsl.exe keeps quotes around -d, so the distro (validated to [A-Za-z0-9._-]) goes unquoted.
    $info.Arguments = ('-d {0} --exec python3 "{1}" notify{2}' -f $Config.Distro, $Config.Collector, $suffix)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $process = [System.Diagnostics.Process]::Start($info)
    try {
        $output = $process.StandardOutput.ReadToEndAsync()
        $null = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(40000)) {
            if (-not $process.HasExited) { $process.Kill() }
            throw 'collector_timeout'
        }
        $text = ([string]$output.Result).Trim()
        if (-not $text.StartsWith('{')) {
            # wsl.exe's own diagnostics (for example an unknown distribution) are not collector output.
            throw ('collector_exit_{0}' -f $process.ExitCode)
        }
        try { $result = $text | ConvertFrom-Json } catch { throw 'collector_invalid_json' }
        if ($result.PSObject.Properties.Name -contains 'error') {
            throw ('collector_{0}' -f (Remove-Control ([string]$result.error) 40))
        }
        if ($result.schema -ne 1) { throw 'collector_schema' }
        return $result
    } finally {
        $process.Dispose()
    }
}

function Show-Toast([string]$Tag, [string]$Title, [string[]]$Lines, [bool]$Sound) {
    $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
    $null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
    $texts = @([System.Security.SecurityElement]::Escape((Remove-Control $Title 80)))
    foreach ($line in ($Lines | Select-Object -First 2)) {
        $texts += [System.Security.SecurityElement]::Escape((Remove-Control $line 160))
    }
    $body = ($texts | ForEach-Object { '<text>{0}</text>' -f $_ }) -join ''
    $audio = '<audio silent="true"/>'
    if ($Sound) { $audio = '<audio src="ms-winsoundevent:Notification.Default"/>' }
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml(('<toast><visual><binding template="ToastGeneric">{0}</binding></visual>{1}</toast>' -f $body, $audio))
    $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
    $toast.Tag = (Remove-Control $Tag 16)
    $toast.Group = $ToastGroup
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($AppId).Show($toast)
}

function Invoke-Poll($Config, [bool]$Preview) {
    $result = Invoke-Collector $Config $Preview
    $sound = ($result.sound -eq $true)
    foreach ($item in @($result.notifications)) {
        if ($Preview) {
            Write-Output ('{0} | {1}' -f (Remove-Control $item.title 80), ((@($item.lines) | ForEach-Object { Remove-Control $_ 160 }) -join ' | '))
        } else {
            Show-Toast ([string]$item.id) ([string]$item.title) ([string[]]@($item.lines)) $sound
        }
    }
}

if ($TestToast) {
    Show-Toast 'test' 'Local CI notifier test' @('Synthetic notification. No CI event occurred.', 'Safe to dismiss.') $false
    exit 0
}

# Resolve defaults in the script body, not the parameter binder (Windows
# PowerShell 5.1 can leave PSScriptRoot empty while binding from WSL).
if ([string]::IsNullOrWhiteSpace($ConfigPath)) {
    $root = $PSScriptRoot
    if ([string]::IsNullOrWhiteSpace($root)) {
        $root = Split-Path -Parent $MyInvocation.MyCommand.Path
    }
    $ConfigPath = Join-Path $root 'notifier.json'
}
$config = Read-Config $ConfigPath
if ($Once -or $DryRun) {
    Invoke-Poll $config ([bool]$DryRun)
    exit 0
}

$mutex = New-Object System.Threading.Mutex($false, 'Local\WorkstationKit.HerdrLocalCI.Notifier')
if (-not $mutex.WaitOne(0)) { exit 0 }
try {
    $failures = 0
    $alerted = $false
    while ($true) {
        $delay = $config.Interval
        try {
            Invoke-Poll $config $false
            $failures = 0
            $alerted = $false
        } catch {
            $failures++
            $code = Remove-Control $_.Exception.Message 60
            $delay = [Math]::Min(60, $config.Interval * [Math]::Pow(2, [Math]::Min($failures, 4)))
            if ($failures -ge $FailuresBeforeAlert -and -not $alerted) {
                $alerted = $true
                try {
                    Show-Toast 'outage' 'Local CI monitoring unavailable' @('Evidence cannot be read; shown states are unknown.', $code) $false
                } catch { }
            }
        }
        Start-Sleep -Seconds ([int]$delay)
    }
} finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
