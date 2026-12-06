param([string]$Distro = '')

# Current-user Windows observations only. Emit sizes and fixed states, never paths.
$ErrorActionPreference = 'Stop'
$report = @{
    system_free = $null
    system_total = $null
    ubuntu_vhdx = $null
    docker_vhdx = $null
    windows_connector = 'unavailable'
}
try {
    $drive = [IO.DriveInfo]::new($env:SystemDrive)
    $report.system_free = $drive.AvailableFreeSpace
    $report.system_total = $drive.TotalSize
} catch {}

try {
    $registrations = Get-ChildItem -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' |
        Get-ItemProperty | Where-Object { $_.DistributionName -ceq $Distro -and $_.Version -eq 2 }
    if ($Distro -and @($registrations).Count -eq 1) {
        $base = [Environment]::ExpandEnvironmentVariables($registrations.BasePath)
        $disk = 'ext4.vhdx'
        if ($registrations.VhdFileName -match '^[^\\/:]+\.vhdx$') { $disk = $registrations.VhdFileName }
        $report.ubuntu_vhdx = (Get-Item -LiteralPath (Join-Path $base $disk)).Length
    }
} catch {}

try {
    $docker = Join-Path $env:LOCALAPPDATA 'Docker\wsl'
    # Docker Desktop uses either disk or data for its data disk across versions.
    $files = @(
        foreach ($name in @('disk\docker_data.vhdx', 'data\ext4.vhdx')) {
            $file = Get-Item -LiteralPath (Join-Path $docker $name) -ErrorAction SilentlyContinue
            if ($file) { $file }
        }
    )
    if ($files.Count -eq 1) { $report.docker_vhdx = $files[0].Length }
} catch {}

try {
    $task = Get-ScheduledTask -TaskPath '\' -TaskName 'WorkstationKit HOME MCP Tunnel Windows'
    $report.windows_connector = $task.State.ToString().ToLowerInvariant()
} catch {}

$report | ConvertTo-Json -Compress
