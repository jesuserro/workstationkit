#Requires -Version 7.4
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
if (!$IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'This installer requires native Windows x64.'
}

$root = Split-Path $PSScriptRoot
$shared = Join-Path $root 'config/home-mcp-tunnel'
$windows = Join-Path $root 'config/windows/home-mcp-tunnel'
$pins = Get-Content -Raw (Join-Path $shared 'pins.json') | ConvertFrom-Json
$native = Get-Content -Raw (Join-Path $windows 'pins.json') | ConvertFrom-Json
$repository = $pins.tunnelClient.repository
$dc = $pins.desktopCommander
if ($native.asset -cne "tunnel-client-v$($native.version)-windows-amd64.zip") {
    throw 'The Windows asset must match its tunnel-client version pin.'
}

$manifest = Get-Content -Raw (Join-Path $shared 'package.json') | ConvertFrom-Json -AsHashtable
$lock = Get-Content -Raw (Join-Path $shared 'package-lock.json') | ConvertFrom-Json -AsHashtable
$locked = $lock.packages["node_modules/$($dc.package)"]
if ($manifest.dependencies[$dc.package] -cne $dc.version -or
    $locked.version -cne $dc.version -or $locked.integrity -cne $dc.integrity) {
    throw 'The Desktop Commander manifest and lock must match the shared pin.'
}

$node = (Get-Command node.exe -CommandType Application).Source
. (Join-Path $windows 'PowerShellPath.ps1')
$powershell = Resolve-TunnelPowerShell
$npm = Join-Path (Split-Path $node) 'node_modules/npm/bin/npm-cli.js'
if (!(Test-Path -LiteralPath $npm -PathType Leaf)) {
    throw 'Install Windows Node.js 24 or 26 LTS with its bundled npm.'
}
$nodeInfo = & $node -p 'process.platform + " " + process.arch + " " + process.versions.node'
if ($LASTEXITCODE -ne 0 -or $nodeInfo -notmatch '^win32 x64 (24|26)\.') {
    throw 'Windows x64 Node.js 24 or 26 LTS is required.'
}

# Include the lock and installed scripts in the release identity. A failed
# update leaves the last registered release available for rollback.
$manifests = @('package.json', 'package-lock.json') | ForEach-Object { Join-Path $shared $_ }
$assets = @('Home-McpTunnel.ps1', 'PowerShellPath.ps1', 'desktop-commander.mjs', 'smoke.mjs') |
    ForEach-Object { Join-Path $windows $_ }
$sources = $manifests + $assets + @((Join-Path $windows 'pins.json'))
$identity = ((Get-FileHash -LiteralPath $sources).Hash -join '') + "$node|$powershell|$repository"
$releaseId = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData(
    [Text.Encoding]::UTF8.GetBytes($identity))).Substring(0, 20).ToLowerInvariant()
$base = Join-Path $env:LOCALAPPDATA 'WorkstationKit/HomeMcpTunnelWindows/releases'
$release = Join-Path $base $releaseId
$entry = "node_modules/$($dc.package)/dist/index.js"

function Confirm-Runtime([string]$Path) {
    $package = Get-Content -Raw (Join-Path $Path "node_modules/$($dc.package)/package.json") | ConvertFrom-Json
    if ($package.version -cne $dc.version -or !(Test-Path -LiteralPath (Join-Path $Path $entry) -PathType Leaf)) {
        throw 'Desktop Commander installation does not match the pin.'
    }
    $reported = & (Join-Path $Path 'tunnel-client.exe') --version
    if ($LASTEXITCODE -ne 0 -or $reported -notlike "$($native.version)+$($native.gitSha) *") {
        throw 'tunnel-client executable does not report the pinned version and commit.'
    }
}

if (!(Test-Path -LiteralPath $release)) {
    $null = New-Item -ItemType Directory -Force -Path $base
    $stage = Join-Path $base ('.stage-' + [guid]::NewGuid())
    $null = New-Item -ItemType Directory -Path $stage
    try {
        $url = "https://github.com/$repository/releases/download/v$($native.version)"
        $archive = Join-Path $stage $native.asset
        Invoke-WebRequest -Uri "$url/$($native.asset)" -OutFile $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $native.sha256) {
            throw 'Windows tunnel-client archive SHA-256 does not match the pin.'
        }
        Expand-Archive -LiteralPath $archive -DestinationPath $stage
        Remove-Item -LiteralPath $archive

        Copy-Item -LiteralPath ($manifests + $assets) -Destination $stage
        & $node $npm ci --prefix $stage --ignore-scripts --no-audit --no-fund | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }

        @{
            node = $node
            powershell = $powershell
            healthListenAddr = $native.healthListenAddr
        } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $stage 'runtime.json')
        Confirm-Runtime $stage
        # Directory.Move never replaces a concurrently promoted release.
        try {
            [IO.Directory]::Move($stage, $release)
        } catch [IO.IOException] {
            if (!(Test-Path -LiteralPath $release -PathType Container)) { throw }
        }
    } finally {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    }
}
Confirm-Runtime $release
$release
