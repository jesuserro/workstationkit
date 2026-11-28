# Common PowerShell profile managed by dotfiles.
# Keep this file defensive: PowerShell should still start if optional tools are missing.
#
# Intentionally does NOT auto-prepend PATH for GitHub CLI (previous review / Director re-audit).
# Prefer modern gh only via explicit Prefer-ModernGitHubCliPath.ps1 -ApplySession
# (Authenticode Valid + GitHub signer + trusted path). See docs/runbooks/windows-gh-shadow.md.

if ([string]::IsNullOrWhiteSpace($env:USERPROFILE)) {
    return
}

$ompConfig = Join-Path $env:USERPROFILE ".config\oh-my-posh\jesus.omp.json"

if (-not (Get-Command oh-my-posh -ErrorAction SilentlyContinue)) {
    return
}

if (-not (Test-Path -LiteralPath $ompConfig)) {
    return
}

$shell = "powershell"

if ($PSVersionTable.PSEdition -eq "Core") {
    $shell = "pwsh"
}

try {
    oh-my-posh init $shell --config $ompConfig | Invoke-Expression
}
catch {
    # Keep shell startup safe.
}
