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
$pwsh = Join-Path $PSHOME 'pwsh.exe'
$null = New-Item -ItemType Directory -Path $release -Force

$failure = $null
try {
    $null = New-Item -ItemType File -Path (Join-Path $state 'credentials.json')
    @{powershell = $pwsh; node = 'C:/Fixture/node.exe'} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $release 'runtime.json')
    Copy-Item -LiteralPath $source -Destination $runner

    & {
        function Get-ScheduledTask {
            [CmdletBinding()]
            param($TaskName, $TaskPath)
        }

        function Register-ScheduledTask {
            param($TaskName, $TaskPath, $Action, $Principal, $Trigger, $Settings, [switch]$Force)

            $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
            $expectedArguments = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "{0}" -Action Run' -f $runner
            if ($TaskName -ne 'WorkstationKit HOME MCP Tunnel Windows' -or
                $TaskPath -ne '\' -or !$Force -or $Action.Execute -ne $pwsh -or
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
