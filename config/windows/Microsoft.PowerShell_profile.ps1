# PowerShell 7 profile managed by dotfiles.

if ([string]::IsNullOrWhiteSpace($env:USERPROFILE)) {
    return
}

$commonProfile = Join-Path $env:USERPROFILE ".config\powershell\profile-common.ps1"

if (Test-Path -LiteralPath $commonProfile) {
    . $commonProfile
}
