"""Fixture-only Windows diagnosis; no installer, PATH or registry writes."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from test_workstation_docker import powershell, ps_functions

ROOT = Path(__file__).resolve().parents[2]
UPDATER = ROOT / "scripts/update/update-windows.ps1"
KNOWN_PS_HOLD_IDENTITY = hashlib.sha256(
    br"Microsoft.PowerShell|msi|C:\Program Files\PowerShell\7\pwsh.exe|"
    br"uninstalls=2|msix-absent|before=7.6.10|target=7.7.0"
).hexdigest()
HOLD_HELPERS = [
    "ConvertTo-NormalizedVersionParts",
    "Test-IsPowerShell76FamilyVersion",
    "Test-IsPowerShell77OrNewerVersion",
    "New-PowerShellHostInstallEvidence",
    "Get-PowerShellHostInstallEvidence",
    "Get-PowerShellMsiMsixHoldEvidenceIdentity",
    "Test-PowerShellMsiMsixMigrationHold",
]


@pytest.mark.parametrize(
    ("code", "text", "expected", "absent"),
    [
        (1603, "MSI exit 1603", "Return value 3", "administrator required"),
        (1603, "Pandoc: Error 1730", "administrator required", "corrupt"),
        (-2147024894, "hash verified", "cause not yet verified", "updated successfully"),
        (1, "ChatGPT 0x80070002", "No blind reinstall", "source reset"),
        (
            -1978335212,
            "No se encontro ningun paquete que coincida con los criterios de entrada.",
            "0x8A150014 NO_APPLICATIONS_FOUND",
            "source reset",
        ),
        (
            2316632084,
            "No installed package found matching the input criteria.",
            "source/list identity mismatch",
            "updated successfully",
        ),
        (
            1,
            "0x8A150014 NO_APPLICATIONS_FOUND",
            "machine vs user/registry scope remains ambiguous",
            "winget source reset",
        ),
    ],
)
def test_error_hints(tmp_path, code, text, expected, absent):
    script = ps_functions(UPDATER, ["Get-WinGetKnownMessage", "Test-WinGetUpdateTechnologyMismatch"])
    script += f"\nGet-WinGetKnownMessage {code} '{text}'\n"
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout
    assert absent not in result.stdout
    if "NO_APPLICATIONS_FOUND" in result.stdout:
        lowered = result.stdout.lower()
        assert "preserve fail" in lowered
        assert "read-only" in lowered
        assert "do not uninstall, reinstall, repair, delete, or guess" in lowered


@pytest.mark.parametrize("message", ["Pandoc: Error 1730", "Other app: Error 1730", "Pandoc: Error 1603", "unavailable"])
def test_msi_event_correlation(tmp_path, message):
    script = ps_functions(UPDATER, ["Get-PandocMsiEvidence"])
    script += r'''
$ErrorActionPreference = 'Stop'
$started = [datetime]'2026-10-24T07:46:00'
function Get-WinEvent {
  param($FilterHashtable, $MaxEvents, $ErrorAction)
  if ($FilterHashtable.Id -ne 11730 -or $FilterHashtable.ProviderName -ne 'MsiInstaller' -or $FilterHashtable.LogName -ne 'Application' -or $FilterHashtable.StartTime -ne $started -or -not $FilterHashtable.EndTime -or $MaxEvents -ne 20) { throw 'unbounded query' }
  if ('MESSAGE' -eq 'unavailable') { throw 'access denied' }
  [pscustomobject]@{RecordId=42; TimeCreated=$started; Message='MESSAGE'}
}
Get-PandocMsiEvidence $started
'''.replace("MESSAGE", message)
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stderr
    if message == "Pandoc: Error 1730":
        assert "event=11730 record=42" in result.stdout
        assert message in result.stdout
    else:
        assert not result.stdout.strip()


@pytest.mark.parametrize("mode", ["shadowed", "modern", "invalid-signature", "missing", "same-path", "other-package"])
def test_duplicate_ids_need_host_evidence(tmp_path, mode):
    raw = json.loads((ROOT / 'tests/fixtures/windows_gh_shadow_sample.json').read_text())
    raw = json.loads(json.dumps(raw).replace('2.102.0', '2.103.2'))
    if mode == "modern":
        raw['resolved']['source'] = raw['commands'][1]['meta']['path']
    elif mode == "invalid-signature":
        raw['commands'][1]['meta']['signature_status'] = 'NotSigned'
    elif mode == "same-path":
        raw['commands'][1]['meta']['path'] = raw['commands'][0]['meta']['path']
    fixture = tmp_path / "config/windows/Diagnose-GitHubCliShadow.ps1"
    fixture.parent.mkdir(parents=True)
    if mode != "missing":
        payload = json.dumps(raw).replace("'", "''")
        fixture.write_text("'" + payload + "'", encoding="utf-8-sig")
    runner = tmp_path / "scripts/update"
    runner.mkdir(parents=True)
    package = "Other.App" if mode == "other-package" else "GitHub.cli"
    script = ps_functions(UPDATER, ["Get-WinGetDuplicateMessage"])
    script += f"\nGet-WinGetDuplicateMessage '{package}'\n"
    result = powershell(script, runner)
    assert result.returncode == 0, result.stderr
    if mode == "shadowed":
        assert 'verified Windows PATH shadow' in result.stdout
        assert '2.103.2' in result.stdout and '2.81.0' in result.stdout
        assert raw['resolved']['source'] in result.stdout
        assert 'owner=Windows host' in result.stdout
    elif mode == "modern":
        assert 'modern version resolves' in result.stdout
    else:
        assert 'ambiguous repeated package id' in result.stdout
        assert 'verified Windows PATH shadow' not in result.stdout


@pytest.mark.parametrize("status", ["", "FAIL", "WARN"])
def test_snapshot_never_picks_first_duplicate(tmp_path, status):
    script = ps_functions(UPDATER, ["Write-WinGetTrackedToolsSnapshot"])
    script += r'''
$ErrorActionPreference = 'Stop'
$WinGetResultFile = Join-Path $PSScriptRoot 'results.tsv'
if ('STATUS') { "package_id`tstatus`nGitHub.cli`tSTATUS" | Set-Content $WinGetResultFile }
function Add-WinGetSnapshotResult {
  param($Tool, $PackageId, $Before, $After, $Result)
  if ($PackageId -eq 'GitHub.cli') {
    if ($Result -ne 'EXPECTED' -or $After -or $Before -notmatch '2.81.0' -or $Before -notmatch '2.103.2') { throw 'duplicate/failure became PASS' }
    'ambiguous snapshot verified'
  }
}
Write-WinGetTrackedToolsSnapshot @(
  [pscustomobject]@{package_id='GitHub.cli'; installed_version='2.81.0'},
  [pscustomobject]@{package_id='GitHub.cli'; installed_version='2.103.2'}
)
'''
    script = script.replace("STATUS", status).replace("EXPECTED", "failed" if status == "FAIL" else "ambiguous")
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ambiguous snapshot verified" in result.stdout


def test_git_init_without_stale_template(tmp_path):
    config = ROOT / "config/home/gitconfig"
    assert "templatedir" not in config.read_text().lower()
    result = subprocess.run(
        ["git", "init", str(tmp_path / "repo")],
        capture_output=True, text=True, check=False,
        env={**os.environ, "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"},
    )
    assert result.returncode == 0, result.stderr
    assert "template" not in result.stderr.lower()


@pytest.mark.parametrize(
    ("upgrade_log", "expect_restart_note"),
    [
        (
            "Se instalo correctamente. Reinicie la aplicacion para completar la actualizacion.",
            True,
        ),
        (
            "Successfully installed. Restart the application to complete the update.",
            True,
        ),
        (
            "Successfully installed.",
            False,
        ),
    ],
)
def test_verification_mismatch_restart_pending_warn(tmp_path, upgrade_log, expect_restart_note):
    """Installer exit 0 + stale list version stays WARN; restart text only when explicit."""
    functions = ps_functions(
        UPDATER,
        HOLD_HELPERS
        + [
            "Get-ColumnIndex",
            "Get-Slice",
            "Get-WinGetTableRowsFromText",
            "Get-WinGetInstalledVersionFromText",
            "Get-WinGetInstalledEvidenceFromText",
            "Get-WinGetVerifiedVersionDecision",
            "Get-WinGetKnownMessage",
            "Test-WinGetUpdateTechnologyMismatch",
            "Get-SafeLogToken",
            "Invoke-WinGetPackageUpgrades",
            "Write-TsvNoBom",
            "Add-TsvLineNoBom",
            "ConvertTo-TsvValue",
            "Add-WinGetDetailedResult",
        ],
    )
    script = (
        functions
        + r"""
$ErrorActionPreference = "Stop"
$LogDir = $PSScriptRoot
$WinGetResultFile = Join-Path $PSScriptRoot "windows-winget-results.tsv"
$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
Write-TsvNoBom $WinGetResultFile @("package_id`tpackage_name`tversion_before`tversion_target`tversion_after`tstatus`texit_code`tduration_seconds`tlog_path`tmessage")
function Add-Result { param($Status, $Name, $Message) }
function Invoke-WinGetLiveFiltered {
  param($FileName, $NativeArguments, $LogPath, $OutputEncoding, $DisplayOutput, $VerboseOutput)
  [System.IO.File]::WriteAllText($LogPath, @'
UPGRADE_LOG
'@, $script:Utf8NoBom)
  return 0
}
function Invoke-NativeCaptured {
  param($LogName, $FileName, $NativeArguments, $OutputEncoding)
  $content = "Name                   Id                        Version  Source`n-------------------------------------------------------------------`nWindows Terminal       Microsoft.WindowsTerminal 1.25.2733 winget"
  return [pscustomobject]@{ExitCode=0; Content=$content; LogPath=(Join-Path $PSScriptRoot $LogName)}
}
$packages = @(
  [pscustomobject]@{PackageId="Microsoft.WindowsTerminal"; PackageName="Windows Terminal"; CurrentVersion="1.25.2733"; AvailableVersion="1.25.3131"}
)
$summary = Invoke-WinGetPackageUpgrades $packages $false $false
if ($summary.Updated -ne 0 -or $summary.Failed -ne 0 -or $summary.Warned -ne 1) { throw "expected single WARN" }
$row = @(Import-Csv -LiteralPath $WinGetResultFile -Delimiter "`t")[0]
if ($row.status -ne "WARN" -or $row.exit_code -ne "0" -or $row.version_after -ne "1.25.2733") { throw "WARN/version contract broken" }
$row.message
"""
    ).replace("UPGRADE_LOG", upgrade_log)
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    message = result.stdout.strip().splitlines()[-1]
    assert "verification_status=WARN" in message
    assert "1.25.2733" in message
    if expect_restart_note:
        assert "application restart pending/required" in message
        assert "installer exit=0 but installed version still 1.25.2733" in message
        assert "not verified" in message
    else:
        assert "application restart pending/required" not in message
        assert "installed version 1.25.2733 differs from target 1.25.3131" in message


@pytest.mark.parametrize(
    ("package_id", "before", "target", "after", "matches", "confirmed", "state"),
    [
        ("JanDeDobbeleer.OhMyPosh", "33.4.1.0", "33.4.2", "33.4.2.0", 1, True, "EQUIVALENT"),
        ("Logitech.OptionsPlus", "2.9.1013853", "3.0.1024647", "3.0.1033034", 1, True, "SUPERSEDED"),
        ("Example.App", "2.0.0", "1.9.0", "1.9.0", 1, False, "UNKNOWN"),
        ("Example.App", "1.0.0", "1.1.0-beta.1", "1.1.0", 1, False, "UNKNOWN"),
        ("Example.App", "1.0.0", "1.1.0", "unknown", 1, False, "UNKNOWN"),
        ("Example.App", "1.0.0", "1.1.0", "1.1.0", 2, False, "UNKNOWN"),
        # -IncludeUnknown: an exact literal match never needs the pre-install version.
        ("Example.App", "Unknown", "1.1.0", "1.1.0", 1, True, "EXACT"),
        ("Example.App", "< 2.0", "2.1.0", "2.1.0", 1, True, "EXACT"),
        ("Example.App", "Unknown", "1.1.0", "1.2.0", 1, False, "UNKNOWN"),
        ("Example.App", "1.0.0", "1.1.0", "", 1, False, "UNKNOWN"),
        # Int32-overflowing components must fail closed, never throw.
        ("Example.App", "1.0.0", "1.0.0.20241201999", "1.0.0.20241201999", 1, True, "EXACT"),
        ("Example.App", "1.0.0", "1.0.0.20241201999", "1.0.0.20241202999", 1, False, "UNKNOWN"),
    ],
)
def test_package_aware_winget_version_decision_fails_closed(
    tmp_path, package_id, before, target, after, matches, confirmed, state
):
    script = ps_functions(UPDATER, ["Get-WinGetVerifiedVersionDecision"])
    script += rf"""
$decision = Get-WinGetVerifiedVersionDecision '{package_id}' '{before}' '{target}' '{after}' {matches}
$decision | ConvertTo-Json -Compress
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    decision = json.loads(result.stdout)
    assert decision["Confirmed"] is confirmed
    assert decision["State"] == state


def test_exact_winget_identity_rejects_repeated_scope_rows(tmp_path):
    script = ps_functions(
        UPDATER,
        [
            "Get-ColumnIndex",
            "Get-Slice",
            "Get-WinGetTableRowsFromText",
            "Get-WinGetInstalledEvidenceFromText",
        ],
    )
    script += r'''
$text = @'
Name        Id          Version Source
--------------------------------------
Example A   Example.App 1.1.0   winget
Example A   Example.App 1.1.0   winget
'@
Get-WinGetInstalledEvidenceFromText $text 'Example.App' | ConvertTo-Json -Compress
'''
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout)
    assert evidence["MatchCount"] == 2
    assert evidence["Version"] == ""
    assert evidence["Scope"] == "unknown-or-ambiguous"


@pytest.mark.parametrize("source", ["", "winget"])
def test_filtered_list_preserves_source_provenance(tmp_path, source):
    functions = ps_functions(UPDATER, [
        "Write-TsvNoBom", "Add-TsvLineNoBom", "ConvertTo-TsvValue",
        "Add-WinGetInventoryResult", "Get-ColumnIndex", "Get-Slice",
        "Get-WinGetTableRowsFromText", "Get-WinGetPackagePlanFromText",
        "Get-WinGetRowKey", "New-WinGetRowMap", "Get-WinGetDuplicateCounts",
        "Get-WinGetDuplicateMessage", "Update-WinGetInventory",
    ])
    text = (ROOT / "tests/fixtures/winget/spanish-source-filtered-list.txt").read_text()
    script = functions + r'''
$ErrorActionPreference = 'Stop'
$SelfTestWinGetInventory = $true # fixture run must never probe the host
$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$WinGetInventoryFile = Join-Path $PSScriptRoot 'inventory.tsv'
$WinGetSnapshotFile = Join-Path $PSScriptRoot 'snapshot.tsv'
function Write-WinGetTrackedToolsSnapshot { param($InventoryRows) }
$text = @'
TABLE
'@
Update-WinGetInventory -InstalledText $text -NormalUpgradeText '' -IncludeUnknownUpgradeText '' -IncludeUnknownEnabled $false -InstalledSource 'SOURCE'
Import-Csv $WinGetInventoryFile -Delimiter "`t" | ConvertTo-Json -Depth 4
'''.replace("TABLE", text.rstrip()).replace("SOURCE", source)
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    rows = json.loads(result.stdout)
    gh = [row for row in rows if row['package_id'] == 'GitHub.cli']
    assert len(gh) == 2
    assert {row['installed_version'] for row in gh} == {'2.81.0', '2.102.0'}
    assert all(row['duplicate_count'] == '2' for row in gh)
    assert all('not proof of duplicate installations' in row['message'] for row in gh)
    assert all(row['update_selected'] == 'false' for row in rows)
    assert rows[-1]['coverage_status'] == 'ambiguous-or-unmanaged'
    assert all(row['coverage_status'] == ('covered-no-update' if source else 'ambiguous-or-unmanaged') for row in rows[:-1])


@pytest.mark.parametrize(
    ("package_id", "before", "target", "apply", "reason"),
    [
        ("Microsoft.PowerShell", "7.6.10", "7.7.0", True, "pinned-msi-76-msix-migration-hold"),
        ("Microsoft.PowerShell", "7.6.10", "7.8.1", True, "pinned-msi-76-msix-migration-hold"),
        ("Microsoft.WindowsTerminal", "7.6.10", "7.7.0", False, "package-id-mismatch"),
        ("Microsoft.PowerShell", "7.5.4", "7.7.0", False, "before-not-76-family"),
        ("Microsoft.PowerShell", "7.6.10", "7.6.11", False, "target-not-77-or-newer"),
        ("Microsoft.PowerShell", "PowerShell 7.6.10", "7.7.0", False, "before-not-76-family"),
    ],
)
def test_powershell_msi_msix_hold_guards(tmp_path, package_id, before, target, apply, reason):
    script = ps_functions(UPDATER, HOLD_HELPERS)
    script += rf"""
$ErrorActionPreference = 'Stop'
$evidence = New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath 'C:\Program Files\PowerShell\7\pwsh.exe' -MsiUninstallCount 2 -MsiCorroborated:$true -MsixAbsentConfirmed:$true -MsixPresent:$false
$decision = Test-PowerShellMsiMsixMigrationHold -PackageId '{package_id}' -VersionBefore '{before}' -VersionTarget '{target}' -HostEvidence $evidence
Write-Output ("apply={{0}};reason={{1}};identity={{2}}" -f $decision.Apply, $decision.Reason, $decision.EvidenceIdentity)
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    line = result.stdout.strip().splitlines()[-1]
    assert f"reason={reason}" in line
    assert line.startswith(f"apply={apply};")
    if apply and before == "7.6.10" and target == "7.7.0":
        assert line.endswith(KNOWN_PS_HOLD_IDENTITY)
    elif apply:
        identity = line.split("identity=", 1)[-1].strip()
        assert len(identity) == 64
        assert identity != KNOWN_PS_HOLD_IDENTITY


def test_powershell_msi_msix_hold_live_hash_identity(tmp_path):
    script = ps_functions(UPDATER, HOLD_HELPERS)
    script += r"""
$ErrorActionPreference = 'Stop'
$evidence = New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath 'C:\Program Files\PowerShell\7\pwsh.exe' -MsiUninstallCount 2 -MsiCorroborated:$true -MsixAbsentConfirmed:$true -MsixPresent:$false
$a = Get-PowerShellMsiMsixHoldEvidenceIdentity '7.6.10' '7.7.0' $evidence
$b = Get-PowerShellMsiMsixHoldEvidenceIdentity '7.6.10' '7.7.0' $evidence
$decision = Test-PowerShellMsiMsixMigrationHold -PackageId 'Microsoft.PowerShell' -VersionBefore '7.6.10' -VersionTarget '7.7.0' -HostEvidence $evidence
if ($a -ne $b -or $a -ne $decision.EvidenceIdentity) { throw 'identity drift' }
Write-Output $a
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().splitlines()[-1] == KNOWN_PS_HOLD_IDENTITY


@pytest.mark.parametrize(
    "evidence_kwargs",
    [
        "-MsiCorroborated:$false -MsixAbsentConfirmed:$true -MsixPresent:$false -MsiUninstallCount 0",
        "-MsiCorroborated:$true -MsixAbsentConfirmed:$false -MsixPresent:$false -MsiUninstallCount 2",
        "-MsiCorroborated:$true -MsixAbsentConfirmed:$false -MsixPresent:$true -MsiUninstallCount 2",
    ],
)
def test_powershell_msi_msix_hold_fail_closed_without_corroboration(tmp_path, evidence_kwargs):
    script = ps_functions(UPDATER, HOLD_HELPERS)
    script += rf"""
$ErrorActionPreference = 'Stop'
$evidence = New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath 'C:\Program Files\PowerShell\7\pwsh.exe' {evidence_kwargs}
$decision = Test-PowerShellMsiMsixMigrationHold -PackageId 'Microsoft.PowerShell' -VersionBefore '7.6.10' -VersionTarget '7.7.0' -HostEvidence $evidence
if ($decision.Apply) {{ throw 'HOLD applied without corroboration' }}
Write-Output $decision.Reason
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().splitlines()[-1] == "host-evidence-not-corroborated"


def test_powershell_msi_msix_hold_preserves_other_package_failures(tmp_path):
    functions = ps_functions(
        UPDATER,
        HOLD_HELPERS
        + [
            "Get-WinGetKnownMessage",
            "Test-WinGetUpdateTechnologyMismatch",
            "Get-SafeLogToken",
            "Write-TsvNoBom",
            "Add-TsvLineNoBom",
            "ConvertTo-TsvValue",
            "Add-WinGetDetailedResult",
            "Get-WinGetRetryPlanFromTsv",
            "Invoke-WinGetPackageUpgrades",
            "Set-WinGetConsoleSummary",
            "Get-WindowsUpdateExitCode",
        ],
    )
    script = functions + r"""
$ErrorActionPreference = 'Stop'
$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$LogDir = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$ResultFile = Join-Path $PSScriptRoot 'windows-results.tsv'
$WinGetResultFile = Join-Path $PSScriptRoot 'windows-winget-results.tsv'
$WinGetSnapshotFile = Join-Path $PSScriptRoot 'windows-winget-snapshot.tsv'
$WinGetInventoryFile = Join-Path $PSScriptRoot 'windows-winget-inventory.tsv'
Set-Content -Path $ResultFile -Value '' -Encoding UTF8
Write-TsvNoBom $WinGetResultFile @("package_id`tpackage_name`tversion_before`tversion_target`tversion_after`tstatus`texit_code`tduration_seconds`tlog_path`tmessage")
function Add-Result { param($Status, $Name, $Message) }
function Write-WinGetTrackedToolsSnapshot { param($InventoryRows) }
$script:PowerShellHostInstallEvidenceOverride = New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath 'C:\Program Files\PowerShell\7\pwsh.exe' -MsiUninstallCount 2 -MsiCorroborated:$true -MsixAbsentConfirmed:$true -MsixPresent:$false
function Invoke-WinGetLiveFiltered {
  param($FileName, $NativeArguments, $LogPath, $OutputEncoding, $DisplayOutput, $VerboseOutput)
  if ($NativeArguments -contains 'Microsoft.PowerShell') { throw 'must not upgrade held PowerShell' }
  [System.IO.File]::WriteAllText($LogPath, 'another installer running', $script:Utf8NoBom)
  return 1618
}
function Invoke-NativeCaptured { throw 'unexpected verify' }
$packages = @(
  [pscustomobject]@{PackageName='PowerShell'; PackageId='Microsoft.PowerShell'; CurrentVersion='7.6.10'; AvailableVersion='7.7.0'},
  [pscustomobject]@{PackageName='Pandoc'; PackageId='JohnMacFarlane.Pandoc'; CurrentVersion='3.7.0'; AvailableVersion='3.8.0'}
)
$summary = Invoke-WinGetPackageUpgrades $packages $false $false
Set-WinGetConsoleSummary $summary
$rows = @(Import-Csv $WinGetResultFile -Delimiter "`t")
$retry = @(Get-WinGetRetryPlanFromTsv $WinGetResultFile)
[pscustomobject]@{
  Updated = $summary.Updated
  Failed = $summary.Failed
  Skipped = $summary.Skipped
  Held = $script:WinGetConsoleSummary.Held
  ExitCode = Get-WindowsUpdateExitCode
  HoldStatus = ($rows | Where-Object package_id -eq 'Microsoft.PowerShell').status
  FailStatus = ($rows | Where-Object package_id -eq 'JohnMacFarlane.Pandoc').status
  RetryId = $retry[0].PackageId
  Target = ($rows | Where-Object package_id -eq 'Microsoft.PowerShell').version_target
} | ConvertTo-Json -Compress
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["Updated"] == 0
    assert payload["Failed"] == 1
    assert payload["Skipped"] == 1
    assert payload["Held"] == 1
    assert payload["ExitCode"] == 1
    assert payload["HoldStatus"] == "HOLD"
    assert payload["FailStatus"] == "FAIL"
    assert payload["RetryId"] == "JohnMacFarlane.Pandoc"
    assert payload["Target"] == "7.7.0"


@pytest.mark.parametrize(
    ("state", "display"),
    [
        ("RESTART_REQUIRED", "WARN"),
        ("RESTART_UNKNOWN", "WARN"),
        ("RESTART_NOT_REQUIRED", "PASS"),
        ("RESTART_NOT_PROBED", "PASS"),
    ],
)
def test_restart_unknown_is_actionable_never_pass(tmp_path, state, display):
    manual = ROOT / "scripts/maintenance/manual-windows.ps1"
    script = ps_functions(manual, ["Get-CleanText", "Add-MaintenanceEvent"])
    script += rf"""
$script:Events = New-Object System.Collections.ArrayList
$script:lines = @()
function Write-StateLine {{ param($State, $Message) $script:lines += $State }}
Add-MaintenanceEvent 'WSL' '{state}' 'WSL restart assessment' '' '{state}' 'synthetic'
$script:lines -join ','
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == display
    text = manual.read_text(encoding="utf-8")
    # Stage escalation and report notices use the same actionable set.
    warn_set = '@("WARN", "HELD", "CANDIDATE", "RESTART_REQUIRED", "RESTART_UNKNOWN")'
    assert text.count(warn_set) == 3
    assert '"RESTART_UNKNOWN", "SKIPPED", "FAIL")' in text


@pytest.mark.parametrize("body", ["a" * 36, "Ab._-" * 103 + "Z"], ids=["legacy", "stateless"])
def test_github_app_tokens_are_fully_redacted(tmp_path, body):
    manual = ROOT / "scripts/maintenance/manual-windows.ps1"
    script = ps_functions(manual, ["Get-CleanText"])
    token = "ghs_" + body
    script += f"""
Get-CleanText '{token}'
Get-CleanText 'Authorization: Bearer {token}'
Get-CleanText 'GITHUB_TOKEN="{token}"'
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "<redacted-token>",
        "Authorization: Bearer <redacted-token>",
        'GITHUB_TOKEN="<redacted-token>"',
    ]
