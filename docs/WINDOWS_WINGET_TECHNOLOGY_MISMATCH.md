# WinGet installer-technology mismatch 0x8A15008E: permanent incompatibility + human migration (2026-11-28)

Scope: v1.0.69 Windows maintenance reliability slice. Owns
`scripts/update/update-windows.ps1` behavior for the observed
`UPDATE_INSTALL_TECHNOLOGY_MISMATCH` failure class; complements
[WINDOWS_UPDATE_BOUNDARY.md](WINDOWS_UPDATE_BOUNDARY.md).

## Observed evidence (live run, Spanish-locale installer)

- Package: **Logitech.OptionsPlus** (display name "Logi Options+")
- Upgrade attempt: **2.9.1013853 → 3.0.1024647**
- Result: WinGet exited **-1978335090** (unsigned **2316632206**,
  hex **0x8A15008E**)
- Installer chatter was in Spanish; the failure requires an
  **uninstall/reinstall** of the application — WinGet cannot migrate installer
  technology in place.

Error identity (from winget-cli `AppInstallerErrors.h`):
`0x8A15008E = APPINSTALLER_CLI_ERROR_UPDATE_INSTALL_TECHNOLOGY_MISMATCH`. The
installed build uses a different installer technology than the manifest
candidate, so no in-place upgrade exists for this version pair.

## Classification: actionable permanent incompatibility

- **Not transient**: retrying the identical upgrade cannot succeed; there is no
  cache, source, or timing fix.
- **Actionable**: a human can resolve it with a controlled
  uninstall/reinstall migration (below).
- **Honest failure preserved**: the row stays `FAIL` with
  `verification_state=FAILED` in `windows-winget-results.tsv` and failure evidence
  in `windows-results.tsv`. It is never recorded as OK/updated and never
  suppressed.

## Automation boundary

- The updater **never uninstalls or reinstalls** packages automatically to
  resolve this incompatibility; there is no automated migration path.
- **No automated retry of a known-incompatible result**: the exit code and
  message are classified by `Test-WinGetUpdateTechnologyMismatch`
  (locale-independent keys: the HRESULT and the symbol name, not localized
  installer text), and `Get-WinGetRetryPlanFromTsv` keeps those rows out of
  retry plans. The caller records a `FAIL "WinGet retry"` historical evidence
  row if any are excluded; an empty retry plan cannot claim success.
- Summaries gate the retry hint: `Write-WinGetPackageSummary` and
  `Write-WindowsSemanticSummary` only offer
  `-RetryFailedFromTsv` when at least one failed row is still retryable; an
  incompatible-only failure set prints the human-migration pointer instead.

## Human migration (interactive, at your own pace)

The only supported resolution for this class is a manual, supervised
migration. Order matters; keep the backup until the version check passes:

1. **Back up the application's settings** (for Logi Options+: its built-in
   settings backup/export, plus any pointer/profile files the vendor
   documents).
2. `winget uninstall --id Logitech.OptionsPlus --exact`
3. `winget install --id Logitech.OptionsPlus --exact`
4. **Version check**: `winget list --id Logitech.OptionsPlus --exact` must
   report the target version (3.0.1024647 or newer) **before** removing the
   backup.
5. If verification fails, **restore the backup** and report; do not retry
   blindly.

Replace the package id with the exact id from the failing row for other
packages in this class; the updater message embeds the id of the failing
package directly.

## Test map

- `tests/python/test_windows_technology_mismatch.py` — detector keys, known
  message classification/advice, retry-plan exclusion, workflow FAIL + no
  retry candidate, summary retry-hint gating, retry-mode end-to-end
  (no winget upgrade attempt), documentation contract.
- `tests/python/test_windows_maintenance_diagnosis.py` — regression context
  for other known messages; the mismatch class must not disturb them.

## Deliberate limits

- No self-test switch was added to the updater for this class; the Python
  fixture tests exercise the real functions and the real script tail with
  stubbed native calls only.
- The maintenance report renderer is not part of this slice; see the worker
  report for its duplicate-error-summary observations and suggested next
  steps. A new normal maintenance run may still see and attempt the offered
  upgrade until the human migration is performed; no persistent exclusion or
  version hold has been added.
