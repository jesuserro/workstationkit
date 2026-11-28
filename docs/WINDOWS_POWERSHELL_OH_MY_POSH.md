# Windows PowerShell profile

Canonical Windows assets live under `config/windows/`:

- `Microsoft.PowerShell_profile.ps1`
- `WindowsPowerShell_profile.ps1`
- `profile-common.ps1`
- `jesus.omp.json`
- `Diagnose-GitHubCliShadow.ps1` (read-only `earlier review` probe)
- `Prefer-ModernGitHubCliPath.ps1` (explicit opt-in session PATH prefer; `-WhatIf` default; `-ApplySession` only after Authenticode `Valid` + GitHub signer + trusted `Program Files\GitHub CLI` path; refuses User/Machine PATH workarounds that cannot win)

These are source assets for the Windows host boundary, not Linux Home Manager files. The common profile initializes Oh My Posh when the Windows executable is available and otherwise leaves the shell usable. It does **not** auto-prepend PATH for GitHub CLI — that must be an explicit `Prefer-ModernGitHubCliPath.ps1 -ApplySession` (see [docs/runbooks/windows-gh-shadow.md](runbooks/windows-gh-shadow.md)).

Copy or link them into the appropriate Windows PowerShell profile locations as an explicit host setup step. The retired Linux shell themes are not restored by this Windows-only configuration.
