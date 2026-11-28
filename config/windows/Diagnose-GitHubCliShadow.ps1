# Read-only diagnostic for Windows GitHub CLI PATH shadowing (previous review).
# Emits JSON on stdout. Never uninstalls, never edits Machine/User PATH.

[CmdletBinding()]
param()

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Get-FileMeta {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        return $null
    }
    $item = Get-Item -LiteralPath $Path
    $vi = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
    $sig = Get-AuthenticodeSignature -FilePath $Path
    return [ordered]@{
        path            = $Path
        file_version    = [string]$vi.FileVersion
        product_version = [string]$vi.ProductVersion
        length          = [int64]$item.Length
        last_write_utc  = $item.LastWriteTimeUtc.ToString('o')
        signature_status = [string]$sig.Status
        signer          = if ($sig.SignerCertificate) { [string]$sig.SignerCertificate.Subject } else { '' }
    }
}

function Get-VersionKey {
    param([string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text)) {
        return @()
    }
    $match = [regex]::Match($Text, '(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?')
    if (-not $match.Success) {
        return @()
    }
    $parts = @()
    foreach ($i in 1..4) {
        if ($match.Groups[$i].Success) {
            $parts += [int]$match.Groups[$i].Value
        }
        else {
            $parts += 0
        }
    }
    return $parts
}

$commands = @()
Get-Command gh -All -ErrorAction SilentlyContinue | ForEach-Object {
    $meta = Get-FileMeta -Path $_.Source
    $commands += [ordered]@{
        source       = [string]$_.Source
        command_type = [string]$_.CommandType
        meta         = $meta
    }
}

$resolvedVersion = ''
$resolvedSource = ''
$resolvedCmd = Get-Command gh -ErrorAction SilentlyContinue
if ($resolvedCmd) {
    $resolvedSource = [string]$resolvedCmd.Source
    try {
        $resolvedVersion = (& gh --version 2>$null | Select-Object -First 1 | ForEach-Object { [string]$_ })
    }
    catch {
        $resolvedVersion = ''
    }
}

$keys = @(
    'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
$registry = @(
    Get-ItemProperty $keys -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match '(?i)GitHub CLI|GitHub\.cli' } |
        ForEach-Object {
            [ordered]@{
                display_name      = [string]$_.DisplayName
                display_version   = [string]$_.DisplayVersion
                publisher         = [string]$_.Publisher
                install_location  = [string]$_.InstallLocation
                uninstall_string  = [string]$_.UninstallString
                install_source    = [string]$_.InstallSource
                local_package     = [string]$_.LocalPackage
                product_code      = if ($_.PSChildName) { [string]$_.PSChildName } else { '' }
                registry_hive     = [string]$_.PSPath
            }
        }
)

$wingetRows = @()
try {
    $wingetOut = & winget.exe list --id GitHub.cli --exact --disable-interactivity 2>&1 | Out-String
    foreach ($line in ($wingetOut -split "`r?`n")) {
        if ($line -match 'GitHub\.cli') {
            $wingetRows += $line.Trim()
        }
    }
}
catch {
    $wingetRows = @()
}

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
$pathScope = [ordered]@{
    user    = @(($userPath -split ';' | Where-Object { $_ -match '(?i)GitHub CLI' }))
    machine = @(($machinePath -split ';' | Where-Object { $_ -match '(?i)GitHub CLI' }))
    process = @(($env:Path -split ';' | Where-Object { $_ -match '(?i)GitHub CLI' }))
}

$psRecords = @(
    Get-ItemProperty $keys -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match '(?i)^PowerShell' } |
        ForEach-Object {
            [ordered]@{
                display_name     = [string]$_.DisplayName
                display_version  = [string]$_.DisplayVersion
                uninstall_string = [string]$_.UninstallString
                install_location = [string]$_.InstallLocation
                product_code     = if ($_.PSChildName) { [string]$_.PSChildName } else { '' }
            }
        }
)
$activePwsh = Get-Command pwsh -ErrorAction SilentlyContinue
$activePwshMeta = $null
if ($activePwsh) {
    $activePwshMeta = Get-FileMeta -Path $activePwsh.Source
}

$candidates = @()
foreach ($cmd in $commands) {
    if ($cmd.meta) {
        $candidates += $cmd.meta
    }
}
$preferred = $null
foreach ($cand in $candidates) {
    if ($null -eq $preferred) {
        $preferred = $cand
        continue
    }
    $a = Get-VersionKey $cand.product_version
    $b = Get-VersionKey $preferred.product_version
    for ($i = 0; $i -lt 4; $i++) {
        if ($a[$i] -gt $b[$i]) {
            $preferred = $cand
            break
        }
        if ($a[$i] -lt $b[$i]) {
            break
        }
    }
}

$payload = [ordered]@{
    schema_version   = 1
    generated_at_utc = [DateTime]::UtcNow.ToString('o')
    tool             = 'gh'
    platform         = 'windows'
    commands         = $commands
    resolved         = [ordered]@{
        source  = $resolvedSource
        version = $resolvedVersion
    }
    preferred_by_file_version = $preferred
    registry         = $registry
    winget_lines     = $wingetRows
    path_scope       = $pathScope
    powershell       = [ordered]@{
        uninstall_records = $psRecords
        active            = $activePwshMeta
    }
    notes            = @(
        'Read-only diagnostic. Does not uninstall, elevate, reboot, or edit PATH.',
        'WSL/Nix gh is a separate ownership boundary and must not be mutated from this script.'
    )
}

$payload | ConvertTo-Json -Depth 8 -Compress
