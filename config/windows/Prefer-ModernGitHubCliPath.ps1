# Opt-in session PATH preference for a newer GitHub CLI that is shadowed by an
# older Machine PATH entry (previous review). Default is -WhatIf (no mutation).
#
# Never edits Machine PATH, never uninstalls MSI/WinGet packages, never elevates.
# Never auto-runs from profile-common.ps1. Apply only with explicit -ApplySession
# after Authenticode Status=Valid, GitHub signer, and trusted install path checks.
# User PATH prepend alone cannot beat Machine PATH order on this host.

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$ApplySession,
    [switch]$ApplyUserPath,
    [switch]$SelfTest,
    [string]$FixtureJson = ''
)

$ErrorActionPreference = 'Stop'

function Normalize-WindowsPath {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) {
        return ''
    }
    $normalized = $Path.Trim().Replace('/', '\')
    while ($normalized.Contains('\\')) {
        $normalized = $normalized.Replace('\\', '\')
    }
    return $normalized
}

function Test-TrustedGitHubCliPath {
    param([string]$Path)
    $normalized = Normalize-WindowsPath $Path
    if ([string]::IsNullOrWhiteSpace($normalized)) {
        return $false
    }
    # Allow drive-relative trusted leaf ("Program Files\GitHub CLI\gh.exe")
    # and full Windows paths ("C:\Program Files\GitHub CLI\gh.exe").
    if ($normalized -match '^[A-Za-z]:\\') {
        $leaf = $normalized.Substring(3)
    }
    else {
        $leaf = $normalized.TrimStart('\')
    }
    return [bool]($leaf -match '^(?i)Program Files(?: \(x86\))?\\GitHub CLI\\gh\.exe$')
}

function Test-GitHubCliSigner {
    param([string]$Signer)
    if ([string]::IsNullOrWhiteSpace($Signer)) {
        return $false
    }
    return [bool]($Signer -match '(?i)GitHub')
}

function Test-TrustedGitHubCliCandidate {
    param(
        [Parameter(Mandatory = $true)]$Meta,
        [switch]$RequireLiveSignature
    )

    if (-not $Meta -or -not $Meta.path) {
        return @{ ok = $false; reason = 'missing candidate path' }
    }
    if (-not (Test-TrustedGitHubCliPath -Path ([string]$Meta.path))) {
        return @{ ok = $false; reason = "untrusted path: $($Meta.path)" }
    }

    $status = [string]$Meta.signature_status
    $signer = [string]$Meta.signer

    if ($RequireLiveSignature) {
        if (-not (Test-Path -LiteralPath ([string]$Meta.path))) {
            return @{ ok = $false; reason = "candidate missing on disk: $($Meta.path)" }
        }
        $sig = Get-AuthenticodeSignature -FilePath ([string]$Meta.path)
        $status = [string]$sig.Status
        if ($sig.SignerCertificate) {
            $signer = [string]$sig.SignerCertificate.Subject
        }
        else {
            $signer = ''
        }
    }

    if ($status -ne 'Valid') {
        return @{ ok = $false; reason = "Authenticode Status='$status' (need Valid)" }
    }
    if (-not (Test-GitHubCliSigner -Signer $signer)) {
        return @{ ok = $false; reason = "signer not trusted GitHub CLI: $signer" }
    }

    return @{
        ok     = $true
        reason = 'ok'
        status = $status
        signer = $signer
        path   = [string]$Meta.path
    }
}

function Get-DiagnosticPayload {
    param([string]$FixtureJsonPath)

    if (-not [string]::IsNullOrWhiteSpace($FixtureJsonPath)) {
        if (-not (Test-Path -LiteralPath $FixtureJsonPath)) {
            throw "Fixture JSON not found: $FixtureJsonPath"
        }
        return (Get-Content -LiteralPath $FixtureJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json)
    }

    $diagnose = Join-Path $PSScriptRoot 'Diagnose-GitHubCliShadow.ps1'
    if (-not (Test-Path -LiteralPath $diagnose)) {
        throw "Missing diagnostic script: $diagnose"
    }
    $raw = & $diagnose
    return ($raw | ConvertFrom-Json)
}

function Invoke-PreferModernGitHubCli {
    param(
        [Parameter(Mandatory = $true)]$Payload,
        [switch]$ApplySession,
        [switch]$WhatIfMode,
        [switch]$LiveSignature,
        [switch]$SimulateSessionPrepend
    )

    $preferred = $Payload.preferred_by_file_version
    if (-not $preferred -or -not $preferred.path) {
        return @{
            action  = 'none'
            message = 'No preferred gh.exe candidate found; nothing to do.'
            path_changed = $false
        }
    }

    $check = Test-TrustedGitHubCliCandidate -Meta $preferred -RequireLiveSignature:$LiveSignature
    if (-not $check.ok) {
        return @{
            action  = 'none'
            message = "No action: $($check.reason)"
            path_changed = $false
            check   = $check
        }
    }

    $preferredDir = Split-Path -Parent ([string]$preferred.path)
    $resolved = ''
    if ($Payload.resolved -and $Payload.resolved.source) {
        $resolved = [string]$Payload.resolved.source
    }

    $already = $false
    if ($resolved) {
        $normResolved = Normalize-WindowsPath $resolved
        $normPreferred = Normalize-WindowsPath ([string]$preferred.path)
        if ($normResolved -eq $normPreferred) {
            $already = $true
        }
    }
    if ($already) {
        return @{
            action  = 'none'
            message = "Already preferring modern gh at $resolved"
            path_changed = $false
            check   = $check
        }
    }

    $action = "Prepend session PATH with $preferredDir (fallback installs preserved)"
    if ($WhatIfMode -or -not $ApplySession) {
        return @{
            action  = 'whatif'
            message = @(
                "WhatIf: $action"
                "Current resolved: $resolved"
                "Preferred: $($preferred.path) ($($preferred.product_version))"
                'Re-run with -ApplySession to mutate this process PATH only.'
                "Validated: Authenticode=$($check.status); signer OK; trusted path."
            ) -join [Environment]::NewLine
            path_changed = $false
            check   = $check
            preferred_dir = $preferredDir
        }
    }

    if ($SimulateSessionPrepend) {
        # Fixture/self-test: mutate process PATH then restore (no permanent change).
        $before = $env:Path
        try {
            $env:Path = $preferredDir.TrimEnd('\') + ';' + $before
            $head = ($env:Path -split ';')[0]
            if ($head.TrimEnd('\') -ne $preferredDir.TrimEnd('\')) {
                throw "Session PATH prepend failed; head='$head'"
            }
            return @{
                action  = 'apply-session-simulated'
                message = "Session PATH updated (simulated). Head=$head"
                path_changed = $true
                check   = $check
                preferred_dir = $preferredDir
                restored = $true
            }
        }
        finally {
            $env:Path = $before
        }
    }

    if ($PSCmdlet.ShouldProcess($env:Path, $action)) {
        $env:Path = $preferredDir.TrimEnd('\') + ';' + $env:Path
        $after = Get-Command gh -ErrorAction Stop
        $versionLine = ''
        try {
            $versionLine = (& gh --version | Select-Object -First 1 | ForEach-Object { [string]$_ })
        }
        catch {
            $versionLine = ''
        }
        return @{
            action  = 'apply-session'
            message = "Session PATH updated. gh now resolves to $($after.Source)`n$versionLine"
            path_changed = $true
            check   = $check
            preferred_dir = $preferredDir
        }
    }

    return @{
        action  = 'none'
        message = 'ShouldProcess declined; nothing changed.'
        path_changed = $false
        check   = $check
    }
}

function Invoke-SelfTest {
    $failures = @()
    $pathBefore = $env:Path

    # Positive: Valid + GitHub signer + trusted path → WhatIf reports apply intent.
    $positive = [pscustomobject]@{
        preferred_by_file_version = [pscustomobject]@{
            path              = 'C:\Program Files (x86)\GitHub CLI\gh.exe'
            product_version   = '2.102.0'
            signature_status  = 'Valid'
            signer            = 'CN="GitHub, Inc.", O="GitHub, Inc.", L=San Francisco, S=California, C=US'
        }
        resolved = [pscustomobject]@{
            source  = 'C:\Program Files\GitHub CLI\gh.exe'
            version = 'gh version 2.81.0'
        }
    }
    $r = Invoke-PreferModernGitHubCli -Payload $positive -WhatIfMode
    if ($r.action -ne 'whatif') {
        $failures += "positive WhatIf expected action=whatif, got $($r.action)"
    }

    # Positive ApplySession fixture stub: PATH mutates then restores.
    $r2 = Invoke-PreferModernGitHubCli -Payload $positive -ApplySession -SimulateSessionPrepend
    if ($r2.action -ne 'apply-session-simulated' -or -not $r2.path_changed) {
        $failures += "positive ApplySession stub failed: $($r2.message)"
    }
    if ($env:Path -ne $pathBefore) {
        $failures += 'ApplySession stub leaked permanent PATH change'
        $env:Path = $pathBefore
    }

    # Negative: Authenticode not Valid.
    $badSig = [pscustomobject]@{
        preferred_by_file_version = [pscustomobject]@{
            path             = 'C:\Program Files (x86)\GitHub CLI\gh.exe'
            product_version  = '2.102.0'
            signature_status = 'HashMismatch'
            signer           = 'CN="GitHub, Inc."'
        }
        resolved = [pscustomobject]@{ source = 'C:\Program Files\GitHub CLI\gh.exe' }
    }
    $r3 = Invoke-PreferModernGitHubCli -Payload $badSig -ApplySession -SimulateSessionPrepend
    if ($r3.action -ne 'none' -or $r3.path_changed) {
        $failures += "negative bad signature should no-op, got $($r3.action)"
    }

    # Negative: non-GitHub signer.
    $badSigner = [pscustomobject]@{
        preferred_by_file_version = [pscustomobject]@{
            path             = 'C:\Program Files (x86)\GitHub CLI\gh.exe'
            product_version  = '2.102.0'
            signature_status = 'Valid'
            signer           = 'CN=Evil Corp'
        }
        resolved = [pscustomobject]@{ source = 'C:\Program Files\GitHub CLI\gh.exe' }
    }
    $r4 = Invoke-PreferModernGitHubCli -Payload $badSigner -ApplySession -SimulateSessionPrepend
    if ($r4.action -ne 'none' -or $r4.path_changed) {
        $failures += "negative bad signer should no-op, got $($r4.action)"
    }

    # Negative: untrusted path.
    $badPath = [pscustomobject]@{
        preferred_by_file_version = [pscustomobject]@{
            path             = 'C:\Users\Public\Downloads\gh.exe'
            product_version  = '9.9.9'
            signature_status = 'Valid'
            signer           = 'CN="GitHub, Inc."'
        }
        resolved = [pscustomobject]@{ source = 'C:\Program Files\GitHub CLI\gh.exe' }
    }
    $r5 = Invoke-PreferModernGitHubCli -Payload $badPath -ApplySession -SimulateSessionPrepend
    if ($r5.action -ne 'none' -or $r5.path_changed) {
        $failures += "negative untrusted path should no-op, got $($r5.action)"
    }

    if ($env:Path -ne $pathBefore) {
        $failures += 'SelfTest left process PATH altered'
        $env:Path = $pathBefore
    }

    if ($failures.Count -gt 0) {
        Write-Output ("SelfTest FAILED:`n" + ($failures -join "`n"))
        exit 1
    }

    Write-Output 'SelfTest PASSED: positive WhatIf + ApplySession stub; negatives (sig/signer/path) no-op; PATH unrestored leak check OK'
    exit 0
}

if ($SelfTest) {
    Invoke-SelfTest
}

if ($ApplyUserPath) {
    Write-Error @'
ApplyUserPath is refused on this workstation pattern: Windows merges Machine PATH
before User PATH, so a User prepend cannot override C:\Program Files\GitHub CLI.
Use -ApplySession for interactive PowerShell, or pursue independent MSI remediation
documented in docs/runbooks/windows-gh-shadow.md. Machine PATH edits and
winget uninstall retries are out of scope for this helper.
'@
    exit 2
}

# Default is dry-run. Built-in -WhatIf (SupportsShouldProcess) also forces dry-run.
$whatIfMode = $WhatIfPreference -or -not $ApplySession
$usingFixture = -not [string]::IsNullOrWhiteSpace($FixtureJson)
$payload = Get-DiagnosticPayload -FixtureJsonPath $FixtureJson
# Fixture -ApplySession only simulates session prepend and restores Path in-process.
$simulate = $usingFixture -and $ApplySession -and -not $whatIfMode
$result = Invoke-PreferModernGitHubCli `
    -Payload $payload `
    -ApplySession:$ApplySession `
    -WhatIfMode:$whatIfMode `
    -LiveSignature:(-not $usingFixture) `
    -SimulateSessionPrepend:$simulate

Write-Output $result.message
if ($result.action -eq 'none' -and $result.check -and -not $result.check.ok) {
    exit 0
}
exit 0
