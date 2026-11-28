# Windows GitHub CLI shadow and legacy records

Related: [WINDOWS_UPDATE_BOUNDARY.md](../WINDOWS_UPDATE_BOUNDARY.md),
[TOOL_OWNERSHIP.md](../TOOL_OWNERSHIP.md)

## Verdict

**Windows `gh.exe` is shadowed:** Machine PATH prefers
`C:\Program Files\GitHub CLI\gh.exe` **2.81.0** over
`C:\Program Files (x86)\GitHub CLI\gh.exe` **2.102.0**. Both are GitHub-signed
Valid Authenticode binaries; winget lists both `GitHub.cli` versions.

**Host mutation: HOLD (not PASS).** Prior `winget uninstall --id GitHub.cli
--version 2.81.0` returned MSI **1603**. Both Uninstall records have empty
`LocalPackage`. WorkstationKit must not retry uninstall, delete Program Files, edit
Machine PATH, elevate, or reboot. Known-good rollback for this implementer pass
is **leave the host unchanged**.

**WSL/Nix `gh` is a separate boundary** (Nix profile → store `gh-2.102.0`, with
APT `/usr/bin/gh` as a legitimate PATH parallel). Do not mutate WSL gh from
Windows remediation, and do not suppress Linux distinct-target reporting.

## Read-only evidence (home Windows host, 2026-10-17)

| Probe | Result |
|---|---|
| `Get-Command gh -All` | Program Files 2.81.0 first; x86 2.102.0 second |
| `gh --version` (resolved) | `gh version 2.81.0 (2025-10-01)` |
| Explicit modern binary | `C:\Program Files (x86)\GitHub CLI\gh.exe` → 2.102.0 |
| Authenticode | Both Valid; signer `GitHub, Inc.` |
| Machine PATH | Both GitHub CLI dirs; Program Files before x86 |
| User PATH | No GitHub CLI entries |
| PATH merge | Machine segments precede User; User prepend cannot beat Machine |
| winget list GitHub.cli | 2.102.0 and 2.81.0 both present |
| MSI 2.81.0 | `{18A7303D-8274-4EFE-9181-F91CDB287366}` LocalPackage empty |
| MSI 2.102.0 | `{AF76F256-849B-41A9-AFED-22791CC1F282}` (WOW6432Node) |
| Active pwsh | `C:\Program Files\PowerShell\7\pwsh.exe` **7.6.7** |
| PowerShell 7.5.3 | Uninstall/Package Cache record only; no `...\7.5.3\pwsh.exe` |
| WSL `gh` | Nix `2.102.0`; `/usr/bin/gh` remains a distinct APT parallel |

## Holds (fail-closed)

1. **`msi-uninstall-github-cli-2.81.0`** — do not retry winget/MSI uninstall after
   1603; empty LocalPackage makes provenance incomplete. Independent remediation
   (repair MSI cache / vendor uninstall under Captain authority) is out of band.
2. **`powershell-7.5.3-stale-record`** — registry/Package Cache remnant without an
   active 7.5.3 tree; active runtime is 7.6.7. No auto-cleanup.
3. **Machine PATH reorder / global PATH edits** — out of scope for Dotfiles
   automation (explicit non-goal).

## Low-risk remedy (preserve fallback)

Prefer **explicit lookup/session ordering**, not deletion and not silent profile mutation:

| Mechanism | Effect | Applied this pass? |
|---|---|---|
| `profile-common.ps1` | Oh My Posh only — **no** gh Path auto-prepend (Director re-audit) | Source only |
| `Prefer-ModernGitHubCliPath.ps1` (default / `-WhatIf`) | Reports intended session prepend; no mutation | Safe dry-run |
| `Prefer-ModernGitHubCliPath.ps1 -ApplySession` | Session prepend **only if** Authenticode `Status=Valid`, signer matches GitHub, and path is trusted `Program Files\GitHub CLI\gh.exe` (or x86); else **no action** | Not applied to host |
| `-ApplyUserPath` | **Refused** (User PATH cannot override Machine order here) | N/A |
| MSI/winget uninstall / Program Files delete | Unsafe / ambiguous | **HOLD** |

Rollback for an explicit session prepend: start a new PowerShell process (or omit
`-ApplySession`). Profile copy does not alter gh resolution.

## Dotfiles regression surface

```bash
make diagnose-windows-gh
make diagnose-windows-gh VERSIONS_ARGS='--json'
python3 scripts/windows_gh_shadow.py --fixture tests/fixtures/windows_gh_shadow_sample.json --json
make versions   # attaches windows_gh_shadow summary when Windows probes run
```

Assets:

- `config/windows/Diagnose-GitHubCliShadow.ps1` — read-only JSON probe
- `config/windows/Prefer-ModernGitHubCliPath.ps1` — explicit `-ApplySession` prefer with Authenticode/path gates; `-SelfTest` for native positive/negative fixtures
- `scripts/windows_gh_shadow.py` — classification + CLI
- `tests/python/test_windows_gh_shadow.py` + fixture
- `tests/bats/system/windows-powershell.bats` — native powershell.exe WhatIf / ApplySession stub / SelfTest

## Linux PATH parallels (do not false-suppress)

`make versions` continues to list distinct Nix vs APT executable targets. Those
are **legitimate parallels**, not Windows version shadowing. Suppressing them
would hide real ownership drift; treating them as uninstall candidates would
violate the one-owner model. Windows gh shadowing remains a separate
`windows_gh_shadow` report with HOLD semantics when MSI state is unsafe.

## GitNexus

Treehouse worktree has no local `.gitnexus` index (`NO_INDEX`). MCP impact was
taken against the registered `dotfiles` index (15 commits behind; refresh
**DENIED** without human authority). Pre-edit upstream impact:

| Symbol | Risk | Direct callers / processes |
|---|---|---|
| `windows_inventory` | LOW | `collect_inventory` → `collect_diff` / `main` |
| `collect_inventory` | LOW | `collect_diff` / `main` |
| `find_duplicates` | LOW | `collect_inventory` |

Manual substitute: focused pytest, `make agent-validate-changed`, both Home
Manager build-only profiles, `git diff --check`. Index refresh not requested.

## Local validation (implementer)

| Check | Result |
|---|---|
| `nix develop --command make test-pkc` | 108 passed (includes `test_windows_gh_shadow.py`) |
| Focused `test_windows_gh_shadow.py` | 6 passed (no silent profile Path prepend) |
| `bats tests/bats/system/windows-powershell.bats` | 6 passed (SelfTest +/−, WhatIf, ApplySession stub restore) |
| `Prefer-ModernGitHubCliPath.ps1 -SelfTest` via powershell.exe | PASSED |
| `make agent-validate-changed` | Passed (gitleaks clean) |
| `git diff --check` | Passed |
| `make workstation-check` | Exit 0 (flake check + home/office activationPackage build-only; no activation) |
| Live host MSI uninstall / Machine PATH | **Unchanged** (HOLD; MSI 1603 + PS 7.5.3 remnant) |
