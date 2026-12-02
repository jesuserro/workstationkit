"""Run the real read-only entrypoint against mocked local Appx evidence."""

import csv
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test_workstation_docker import powershell, ps_functions

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/maintenance/reverify-chatgpt.ps1"
UPDATER = ROOT / "scripts/update/update-windows.ps1"
HEADER = ["package_id", "package_name", "version_before", "version_target", "version_after",
          "status", "exit_code", "duration_seconds", "log_path", "message"]


def ps_path(path):
    path = str(path)
    if not shutil.which("pwsh"):
        if not shutil.which("powershell.exe") or not shutil.which("wslpath"):
            pytest.skip("PowerShell interop is unavailable")
        path = subprocess.check_output(["wslpath", "-w", path], text=True).strip()
    return "'" + path.replace("'", "''") + "'"


def write_results(path, *, status="WARN", code="0", target="26.1013.4894.0", duplicate=False):
    row = ["OpenAI.ChatGPT", "ChatGPT", "26.901.5280.0", target, "", status, code, "1", "local.log", "legacy evidence"]
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(HEADER)
        writer.writerow(row)
        if duplicate:
            writer.writerow(row)


@pytest.mark.parametrize("evidence, expected, code, observed", [
    ("$good", "CONFIRMED", 0, "26.1013.4894.0"),
    ("@()", "PENDING_VERIFICATION", 2, "unknown/not verified"),
    ("$stale", "PENDING_VERIFICATION", 2, "26.901.5280.0"),
    ("$newer", "PENDING_VERIFICATION", 2, "26.1101.1000.0"),
    ("@($good, $good)", "PENDING_VERIFICATION", 2, "unknown/not verified"),
    ("$legacy", "PENDING_VERIFICATION", 2, "unknown/not verified"),
    ("$otherPublisher", "PENDING_VERIFICATION", 2, "unknown/not verified"),
    ("$unhealthy", "PENDING_VERIFICATION", 2, "26.1013.4894.0"),
    ("$staged", "PENDING_VERIFICATION", 2, "26.1013.4894.0"),
    ("$unknown", "PENDING_VERIFICATION", 2, "unknown/not verified"),
    ("$(throw 'query failure with private path')", "PENDING_VERIFICATION", 2, "unknown/not verified"),
])
def test_reverify_real_entrypoint_is_offline_and_preserves_history(tmp_path, evidence, expected, code, observed):
    results = tmp_path / "history with spaces.tsv"
    write_results(results)
    before = results.read_bytes()
    script = r'''
$ErrorActionPreference = 'Stop'
function winget { throw 'must not invoke WinGet' }
function Start-Process { throw 'must not launch app/installer' }
function Stop-Process { throw 'must not stop apps' }
function Get-AppxPackage {
  param($Name, $ErrorAction)
  if ($Name -ne 'OpenAI.Codex' -or $ErrorAction -ne 'Stop') { throw 'unexpected identity query' }
  $good = [pscustomobject]@{Name='OpenAI.Codex'; PackageFamilyName='OpenAI.Codex_2p2nqsd0c76g0'; Version='26.1013.4894.0'; Status='Ok'; IsPartiallyStaged=$false}
  $stale = $good.PSObject.Copy(); $stale.Version = '26.901.5280.0'
  $newer = $good.PSObject.Copy(); $newer.Version = '26.1101.1000.0'
  $legacy = $good.PSObject.Copy(); $legacy.Name = 'OpenAI.ChatGPT-Desktop'
  $otherPublisher = $good.PSObject.Copy(); $otherPublisher.PackageFamilyName = 'OpenAI.Codex_wrong'
  $unhealthy = $good.PSObject.Copy(); $unhealthy.Status = 'Modified'
  $staged = $good.PSObject.Copy(); $staged.IsPartiallyStaged = $true
  $unknown = $good.PSObject.Copy(); $unknown.Version = 'Unknown'
  return EVIDENCE
}
'''.replace("EVIDENCE", evidence)
    script += f"\n& {ps_path(SCRIPT)} -ResultsPath {ps_path(results)}\nexit $LASTEXITCODE\n"
    result = powershell(script, tmp_path)
    assert result.returncode == code, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["verification"] == expected
    assert payload["observed"] == observed
    assert payload["original_status"] == "WARN" and payload["installer_exit"] == "0"
    assert "private path" not in result.stdout
    assert results.read_bytes() == before
    assert {p.name for p in tmp_path.iterdir()} == {results.name, "fixture.ps1"}


@pytest.mark.parametrize("status, code, target, duplicate, expected, exit_code", [
    ("FAIL", "1603", "26.1013.4894.0", False, "FAILED", 1),
    ("FAIL", "0", "26.1013.4894.0", False, "FAILED", 1),
    ("WARN", "-1978335212", "26.1013.4894.0", False, "FAILED", 1),
    ("WARN", "", "26.1013.4894.0", False, "PENDING_VERIFICATION", 2),
    ("HOLD", "0", "26.1013.4894.0", False, "PENDING_VERIFICATION", 2),
    ("WARN", "0", "unknown", False, "PENDING_VERIFICATION", 2),
    ("WARN", "0", "26.1013.4894.0", True, "PENDING_VERIFICATION", 2),
])
def test_unusable_or_failed_history_never_probes_or_confirms(tmp_path, status, code, target, duplicate, expected, exit_code):
    results = tmp_path / "results.tsv"
    write_results(results, status=status, code=code, target=target, duplicate=duplicate)
    script = f"""
function Get-AppxPackage {{ throw 'unexpected host query' }}
& {ps_path(SCRIPT)} -ResultsPath {ps_path(results)}
exit $LASTEXITCODE
"""
    result = powershell(script, tmp_path)
    assert result.returncode == exit_code, result.stdout + result.stderr
    assert json.loads(result.stdout)["verification"] == expected


@pytest.mark.parametrize("content", [None, "", "legacy\tformat\nno\tevidence\n", "package_id\tstatus\nOther.App\tWARN\n"])
def test_missing_or_incompatible_history_is_pending(tmp_path, content):
    results = tmp_path / "results.tsv"
    if content is not None:
        results.write_text(content)
    result = powershell(f"& {ps_path(SCRIPT)} -ResultsPath {ps_path(results)}\nexit $LASTEXITCODE", tmp_path)
    assert result.returncode == 2
    assert json.loads(result.stdout)["verification"] == "PENDING_VERIFICATION"


def test_retry_selection_excludes_legacy_pending_verification(tmp_path):
    results = tmp_path / "results.tsv"
    write_results(results)
    with results.open("a") as stream:
        stream.write("Other.App\tOther\t1\t2\t\tFAIL\t1603\t1\tl\tfailure\n")
    script = ps_functions(UPDATER, ["Get-WinGetRetryPlanFromTsv", "Test-WinGetUpdateTechnologyMismatch"])
    script += f"\n$rows = @(Get-WinGetRetryPlanFromTsv {ps_path(results)})\n"
    script += "if ($rows.Count -ne 1 -or $rows[0].PackageId -ne 'Other.App') { throw 'unsafe retry plan' }"
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pending_summary_is_not_failed_or_reinstall_suggestion(tmp_path):
    results = tmp_path / "results.tsv"
    write_results(results)
    script = ps_functions(UPDATER, ["Set-WinGetConsoleSummary", "Write-WindowsSemanticSummary", "Test-WinGetUpdateTechnologyMismatch"])
    script += f"\n$WinGetResultFile = {ps_path(results)}\n"
    script += r'''
$ResultFile = Join-Path $PSScriptRoot 'missing.tsv'
$WinGetInventoryFile = $ResultFile
$script:WinGetInventorySummary = $null
$script:WslConsoleSummary = ''
function Get-WindowsUpdateExitCode { return 0 }
function Get-WinGetManagedInventoryDisplayRows { return @() }
Set-WinGetConsoleSummary ([pscustomobject]@{RetryMode=$false; Planned=1; Updated=0; Skipped=0})
Write-WindowsSemanticSummary
'''
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WinGet: WARN - 0 updated, 1 unverified" in result.stdout
    assert "PENDING_VERIFICATION ChatGPT" in result.stdout
    assert "maintenance-reverify-chatgpt" in result.stdout
    assert "Retry:" not in result.stdout
    assert "Retry failed packages:" not in result.stdout
    assert "\nFailed:" not in result.stdout


def test_pending_maintenance_event_preserves_warn_not_updated(tmp_path):
    results = tmp_path / "windows-winget-results.tsv"
    write_results(results)
    source = ROOT / "scripts/maintenance/manual-windows.ps1"
    script = ps_functions(source, ["Import-WinGetEvidence"])
    script += r'''
$ErrorActionPreference = 'Stop'
function Get-CleanText { param($Value) return [string]$Value }
function Get-SafeLogPath { param($Path, $RunDirectory) return 'local.log' }
function Add-MaintenanceEvent {
  param($Phase, $State, $Item, $Before, $After, $Message, $Log)
  if ($Phase -eq 'Restart assessment') {
    # The running app was not probed; never a verified restart verdict.
    if ($State -ne 'RESTART_NOT_PROBED') { throw 'restart overclaimed' }
    $script:restartEvents++
    return
  }
  $script:wingetEvents++
  if ($State -ne 'WARN' -or $Message -notmatch 'PENDING_VERIFICATION' -or
      $After -ne 'unknown/not verified' -or $Message -notmatch 'maintenance-reverify-chatgpt') { throw 'pending contract broken' }
}
$script:restartEvents = 0
$script:wingetEvents = 0
Import-WinGetEvidence $PSScriptRoot $PSScriptRoot
if ($script:wingetEvents -lt 1 -or $script:restartEvents -ne $script:wingetEvents) { throw 'event pairing broken' }
'''
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
