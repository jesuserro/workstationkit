#Requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Smoke', 'Run', 'RegisterTask')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
if (!$IsWindows) { throw 'This runner requires native Windows.' }

$runtime = Get-Content -Raw (Join-Path $PSScriptRoot 'runtime.json') | ConvertFrom-Json
$state = Split-Path (Split-Path $PSScriptRoot)
$credentialsPath = Join-Path $state 'credentials.json'
$client = Join-Path $PSScriptRoot 'tunnel-client.exe'
$taskName = 'WorkstationKit HOME MCP Tunnel Windows'
# The pinned client's command parser accepts quoted paths. Forward slashes
# preserve Windows path separators through its shell-style tokenizer.
$nodePath = $runtime.node.Replace('\', '/')
$launcher = (Join-Path $PSScriptRoot 'desktop-commander.mjs').Replace('\', '/')
$mcpCommand = '"{0}" "{1}"' -f $nodePath, $launcher

if ($Action -eq 'RegisterTask') {
    if (!(Test-Path -LiteralPath $credentialsPath -PathType Leaf)) {
        throw 'Provision the Windows tunnel credentials before registering the task.'
    }
    $existing = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
    if ($existing.State -in @('Running', 'Queued')) {
        throw 'Stop the task before re-registering it.'
    }
    . (Join-Path $PSScriptRoot 'PowerShellPath.ps1')
    $powershell = Resolve-TunnelPowerShell -Path $runtime.powershell
    $argument = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "{0}" -Action Run' -f $PSCommandPath
    $taskAction = New-ScheduledTaskAction -Execute $powershell -Argument $argument -WorkingDirectory $PSScriptRoot
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($existing) {
        if ($existing.Principal.UserId -notin @($identity.Name, $identity.User.Value) -or
            [string]$existing.Principal.LogonType -notin @('Interactive', '3') -or
            @($existing.Actions).Count -ne 1 -or !$existing.Actions[0].Execute) {
            throw 'The existing task must have one executable action and use the current interactive Windows user.'
        }
        Set-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $taskAction
        return
    }
    $principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
    $trigger.Delay = 'PT1M'
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $taskAction -Principal $principal `
        -Trigger $trigger -Settings $settings
    return
}

$start = [Diagnostics.ProcessStartInfo]::new()
$start.UseShellExecute = $false
$start.WorkingDirectory = $PSScriptRoot
# Child configuration is explicit. Exclude ambient tunnel/Node overrides and
# credentials even if this script is invoked from another tool's session.
$start.Environment.Clear()
foreach ($name in @('SystemRoot', 'SystemDrive', 'WINDIR', 'PATH', 'PATHEXT', 'ComSpec',
        'TEMP', 'TMP', 'USERPROFILE', 'USERNAME', 'HOMEDRIVE', 'HOMEPATH', 'LOCALAPPDATA',
        'APPDATA', 'ProgramFiles', 'ProgramData', 'PROCESSOR_ARCHITECTURE', 'OS')) {
    $value = [Environment]::GetEnvironmentVariable($name)
    if ($null -ne $value) { $start.Environment[$name] = $value }
}

if ($Action -eq 'Smoke') {
    $start.FileName = $runtime.node
    foreach ($arg in @((Join-Path $PSScriptRoot 'smoke.mjs'), $client, $mcpCommand)) {
        $start.ArgumentList.Add($arg)
    }
    $process = [Diagnostics.Process]::Start($start)
    try {
        $process.WaitForExit()
        exit $process.ExitCode
    } finally {
        $process.Dispose()
    }
}

# Foreground and Task Scheduler launches share one lock across releases.
$lock = [IO.File]::Open((Join-Path $state 'run.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $credentials = Get-Content -Raw -LiteralPath $credentialsPath | ConvertFrom-Json
    if ($credentials.tunnelId -cnotmatch '^tunnel_([a-z0-9]{4}_)?[a-z0-9]{32}$') {
        throw 'Invalid Windows tunnel ID.'
    }
    $key = ConvertTo-SecureString $credentials.protectedKey
    try {
        $start.Environment['CONTROL_PLANE_API_KEY'] = [Net.NetworkCredential]::new('', $key).Password
    } finally {
        $key.Dispose()
    }
    $start.Environment['CONTROL_PLANE_TUNNEL_ID'] = $credentials.tunnelId
    $start.FileName = $client
    $start.WorkingDirectory = $env:USERPROFILE
    foreach ($arg in @('run', "--mcp.command=$mcpCommand", '--mcp.oauth-discovery=disabled',
            "--health.listen-addr=$($runtime.healthListenAddr)", '--log.level=info')) {
        $start.ArgumentList.Add($arg)
    }
    $process = [Diagnostics.Process]::Start($start)
    try {
        $null = $start.Environment.Remove('CONTROL_PLANE_API_KEY')
        $process.WaitForExit()
        exit $process.ExitCode
    } finally {
        if (!$process.HasExited) { $process.Kill($true) }
        $process.Dispose()
    }
} finally {
    $lock.Dispose()
}
