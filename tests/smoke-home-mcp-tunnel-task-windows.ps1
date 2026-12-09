#Requires -Version 7.4
# Synthetic native smoke. It intercepts task lookup and registration.
[CmdletBinding()]
param([string]$ScratchRoot = $env:USERPROFILE)

$ErrorActionPreference = 'Stop'
if (!$IsWindows) { throw 'Run this smoke in native Windows PowerShell 7.' }

$source = Join-Path (Split-Path $PSScriptRoot) 'config/windows/home-mcp-tunnel/Home-McpTunnel.ps1'
$state = Join-Path $ScratchRoot ('WSK task fixture ' + [guid]::NewGuid())
$release = Join-Path (Join-Path $state 'releases') 'fixture'
$runner = Join-Path $release 'Home-McpTunnel.ps1'
$pathHelper = Join-Path (Split-Path $source) 'PowerShellPath.ps1'
. $pathHelper
$pwsh = Resolve-TunnelPowerShell
$storeHomes = foreach ($version in '7.7.0.0', '7.7.1.0') {
    Join-Path $env:ProgramFiles "WindowsApps\Microsoft.PowerShell_${version}_x64__8wekyb3d8bbwe"
}
$before, $after = $storeHomes | ForEach-Object { Resolve-TunnelPowerShell -PowerShellHome $_ }
$alias = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\pwsh.exe'
if ($before -ne $after -or ($pwsh -eq $alias -and $after -ne $alias)) {
    throw 'Changing Store package versions must keep the same stable executable.'
}
foreach ($storeHome in $storeHomes) {
    $rejected = $false
    try { $null = Resolve-TunnelPowerShell -Path (Join-Path $storeHome 'pwsh.exe') }
    catch { $rejected = $true }
    if (!$rejected) { throw 'A versioned Store package executable was accepted.' }
}
$null = New-Item -ItemType Directory -Path $release -Force

$failure = $null
try {
    $null = New-Item -ItemType File -Path (Join-Path $state 'credentials.json')
    @{powershell = $pwsh; node = 'C:/Fixture/node.exe'} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $release 'runtime.json')
    Copy-Item -LiteralPath $source -Destination $runner
    Copy-Item -LiteralPath $pathHelper -Destination $release

    & {
        $existing = $null
        function Get-ScheduledTask {
            [CmdletBinding()]
            param($TaskName, $TaskPath)
            $existing
        }

        function Register-ScheduledTask {
            param($TaskName, $TaskPath, $Action, $Principal, $Trigger, $Settings, [switch]$Force)

            $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
            $expectedArguments = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "{0}" -Action Run' -f $runner
            if ($TaskName -ne 'WorkstationKit HOME MCP Tunnel Windows' -or
                $TaskPath -ne '\' -or $Force -or $Action.Execute -ne $pwsh -or
                $Action.Arguments -ne $expectedArguments -or $Action.WorkingDirectory -ne $release) {
                throw 'The PowerShell task action did not match the existing contract.'
            }
            if ($Principal.UserId -ne $identity.Name -or
                [string]$Principal.LogonType -notin @('Interactive', '3') -or
                [string]$Principal.RunLevel -notin @('Limited', '0') -or
                $Trigger.UserId -ne $identity.Name -or $Trigger.Delay -ne 'PT1M') {
                throw 'The task must use the current limited interactive user and a PT1M logon delay.'
            }
            if (!$Settings.StartWhenAvailable -or
                [string]$Settings.MultipleInstances -notin @('IgnoreNew', '2') -or
                $Settings.RestartCount -ne 3 -or
                [Xml.XmlConvert]::ToTimeSpan($Settings.RestartInterval) -ne [TimeSpan]::FromMinutes(1) -or
                [Xml.XmlConvert]::ToTimeSpan($Settings.ExecutionTimeLimit) -ne [TimeSpan]::Zero -or
                $Settings.DisallowStartIfOnBatteries -or $Settings.StopIfGoingOnBatteries) {
                throw 'The task settings did not match the startup and retry contract.'
            }
            'checked'
        }

        if ((& $runner -Action RegisterTask) -ne 'checked') {
            throw 'The runner did not produce the expected task definition.'
        }
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $existing = @{
            State = 'Ready'
            Principal = @{UserId = $identity.User.Value; LogonType = 'Interactive'; RunLevel = 'Highest'}
            Actions = @(@{Execute = (Join-Path $storeHomes[0] 'pwsh.exe')})
        }
        function Register-ScheduledTask { throw 'Registration would replace the existing elevated task.' }
        function Set-ScheduledTask {
            # Only these parameters are accepted. Principal, trigger and settings stay on the task.
            [CmdletBinding()]
            param($TaskName, $TaskPath, $Action)
            $expectedArguments = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "{0}" -Action Run' -f $runner
            if ($TaskName -ne 'WorkstationKit HOME MCP Tunnel Windows' -or $TaskPath -ne '\' -or
                $Action.Execute -ne $pwsh -or $Action.Arguments -ne $expectedArguments -or
                $Action.WorkingDirectory -ne $release) {
                throw 'The existing task action did not switch to the staged release.'
            }
            'updated'
        }
        if ((& $runner -Action RegisterTask) -ne 'updated') {
            throw 'The existing elevated task did not take the action-only update path.'
        }
    }
} catch {
    $failure = $_
} finally {
    try {
        Remove-Item -LiteralPath $state -Recurse -Force
    } catch {
        if (!$failure) { throw }
        Write-Warning 'Fixture cleanup was blocked after the smoke failure.'
    }
}
if ($failure) { throw $failure }
'PASS Windows tunnel task definition smoke'
