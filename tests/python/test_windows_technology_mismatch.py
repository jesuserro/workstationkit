"""Windows WinGet installer-technology mismatch (0x8A15008E) contracts.

Live evidence (v1.0.69 Windows maintenance reliability): Logitech.Options+
2.9.1013853 -> 3.0.1024647 fails in place with WinGet exit -1978335090
(0x8A15008E APPINSTALLER_CLI_ERROR_UPDATE_INSTALL_TECHNOLOGY_MISMATCH) on a
Spanish-locale installer. The mismatch is a permanent incompatibility for this
version pair: only a human uninstall/reinstall migration can resolve it. The
updater must preserve the honest FAIL, never auto-retry a known-incompatible
result, and never uninstall or reinstall host Windows packages itself.
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_workstation_docker import powershell, ps_functions

ROOT = Path(__file__).resolve().parents[2]
UPDATER = ROOT / "scripts/update/update-windows.ps1"
DOC = ROOT / "docs/WINDOWS_WINGET_TECHNOLOGY_MISMATCH.md"
HEADER = [
    "package_id", "package_name", "version_before", "version_target",
    "version_after", "status", "exit_code", "duration_seconds", "log_path", "message",
]
MISMATCH_MESSAGE = (
    "verification_state=FAILED; 0x8A15008E UPDATE_INSTALL_TECHNOLOGY_MISMATCH: "
    "actionable permanent incompatibility; Excluded from automated retry plans"
)


def ps_path(path: Path) -> str:
    path = str(path)
    if not shutil.which("pwsh"):
        if not shutil.which("powershell.exe") or not shutil.which("wslpath"):
            pytest.skip("PowerShell interop is unavailable")
        path = subprocess.check_output(["wslpath", "-w", path], text=True).strip()
    return "'" + path.replace("'", "''") + "'"


def write_results(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(HEADER)
        for row in rows:
            writer.writerow(row)


def logitech_row(**overrides) -> list[str]:
    row = [
        "Logitech.OptionsPlus", "Logi Options+", "2.9.1013853", "3.0.1024647",
        "", "FAIL", "-1978335090", "9", "l1.log", MISMATCH_MESSAGE,
    ]
    if "exit_code" in overrides:
        row[6] = overrides["exit_code"]
    return row


@pytest.mark.parametrize(
    ("code", "text", "expected"),
    [
        ("-1978335090", "", True),
        ("2316632206", "", True),
        ("", "ERROR: falla 0x8A15008E al actualizar", True),
        ("", "UPDATE_INSTALL_TECHNOLOGY_MISMATCH detected", True),
        ("1618", "another installation in progress", False),
        ("1603", "MSI exit 1603", False),
        ("-1978335212", "NO_APPLICATIONS_FOUND", False),
        ("-1978335189", "No hay actualizaciones disponibles", False),
        ("0", "Successfully installed", False),
    ],
)
def test_mismatch_detector_uses_locale_independent_keys(tmp_path, code, text, expected):
    script = ps_functions(UPDATER, ["Test-WinGetUpdateTechnologyMismatch"])
    script += f"\nTest-WinGetUpdateTechnologyMismatch '{code}' '{text}'\n"
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().splitlines()[-1].lower() == str(expected).lower()


@pytest.mark.parametrize(
    ("code", "text"),
    [
        ("-1978335090", ""),
        ("2316632206", ""),
        ("", "la tecnologia de instalacion difiere (0x8A15008E); se requiere desinstalar y reinstalar"),
    ],
)
def test_known_message_classifies_actionable_permanent_incompatibility(tmp_path, code, text):
    script = ps_functions(UPDATER, ["Get-WinGetKnownMessage", "Test-WinGetUpdateTechnologyMismatch"])
    script += f"\nGet-WinGetKnownMessage '{code}' '{text}' 'Logitech.OptionsPlus'\n"
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stderr
    lowered = result.stdout.lower()
    assert "0x8a15008e update_install_technology_mismatch" in lowered
    assert "actionable permanent incompatibility" in lowered
    assert "retrying cannot succeed" in lowered
    assert "never automatically uninstalls or reinstalls" in lowered
    assert "back up" in lowered
    assert "winget uninstall --id logitech.optionsplus --exact" in lowered
    assert "winget install --id logitech.optionsplus --exact" in lowered
    assert "winget list --id logitech.optionsplus --exact" in lowered
    assert "restore the backup if verification fails" in lowered
    assert "excluded from automated retry" in lowered
    assert "updated successfully" not in lowered
    assert "winget source reset" not in lowered


def test_known_message_uses_placeholder_without_package_id(tmp_path):
    script = ps_functions(UPDATER, ["Get-WinGetKnownMessage", "Test-WinGetUpdateTechnologyMismatch"])
    script += "\nGet-WinGetKnownMessage -1978335090 ''\n"
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "winget uninstall --id <package-id> --exact" in result.stdout
    assert "Logitech" not in result.stdout


def test_retry_plan_excludes_mismatch_and_preserves_other_failures(tmp_path):
    results = tmp_path / "windows-winget-results.tsv"
    write_results(results, [
        logitech_row(),
        ["Other.App", "Other", "1.0", "2.0", "", "FAIL", "1603", "3", "l2.log", "MSI 1603"],
        ["Tech.App", "Tech", "1.0", "2.0", "", "FAIL", "2316632206", "2", "l3.log", MISMATCH_MESSAGE],
        ["Held.App", "Held", "7.6.10", "7.7.0", "7.6.10", "HOLD", "", "0", "l4.log", "pinned"],
        ["Pending.App", "Pending", "1.0", "2.0", "1.0", "WARN", "0", "1", "l5.log", "PENDING_VERIFICATION"],
    ])
    script = ps_functions(UPDATER, ["Get-WinGetRetryPlanFromTsv", "Test-WinGetUpdateTechnologyMismatch"])
    script += """
$ErrorActionPreference = 'Stop'
$ResultFile = Join-Path $PSScriptRoot 'windows-results.tsv'
Set-Content -Path $ResultFile -Value '' -Encoding UTF8
function Add-Result { param($Status, $Name, $Message)
  Add-Content -Path $ResultFile -Value "$Status`tWindows`t$Name`t$Message" -Encoding UTF8
}
$rows = @(Get-WinGetRetryPlanFromTsv TSVPATH)
[pscustomobject]@{
  Count = $rows.Count
  OnlyId = $rows[0].PackageId
  Excluded = $script:WinGetRetryExcludedIncompatible
} | ConvertTo-Json -Compress
""".replace("TSVPATH", ps_path(results))
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload == {"Count": 1, "OnlyId": "Other.App", "Excluded": 2}


def test_upgrade_workflow_preserves_fail_and_excludes_mismatch_from_retry(tmp_path):
    functions = ps_functions(
        UPDATER,
        [
            "Test-WinGetUpdateTechnologyMismatch",
            "Get-WinGetKnownMessage",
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
    script = functions + """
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
function Invoke-WinGetLiveFiltered {
  param($FileName, $NativeArguments, $LogPath, $OutputEncoding, $DisplayOutput, $VerboseOutput)
  [System.IO.File]::WriteAllText($LogPath, 'ERROR: la tecnologia de instalacion difiere (0x8A15008E); se requiere desinstalar y reinstalar', $script:Utf8NoBom)
  return -1978335090
}
$packages = @(
  [pscustomobject]@{PackageName='Logi Options+'; PackageId='Logitech.OptionsPlus'; CurrentVersion='2.9.1013853'; AvailableVersion='3.0.1024647'}
)
$summary = Invoke-WinGetPackageUpgrades $packages $false $false
Set-WinGetConsoleSummary $summary
$row = @(Import-Csv $WinGetResultFile -Delimiter "`t")[0]
$retry = @(Get-WinGetRetryPlanFromTsv $WinGetResultFile)
[pscustomobject]@{
  Updated = $summary.Updated
  Failed = $summary.Failed
  Status = $row.status
  ExitCode = $row.exit_code
  ProcessExit = Get-WindowsUpdateExitCode
  RetryCount = $retry.Count
  ConsoleFailed = $script:WinGetConsoleSummary.Failed
  Message = $row.message
} | ConvertTo-Json -Compress
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["Updated"] == 0
    assert payload["Failed"] == 1
    assert payload["Status"] == "FAIL"
    assert payload["ExitCode"] == "-1978335090"
    assert payload["ProcessExit"] == 1  # honest failure; never a fake PASS
    assert payload["RetryCount"] == 0  # known-incompatible: never retried
    assert payload["ConsoleFailed"] == 1
    assert "actionable permanent incompatibility" in payload["Message"]
    assert "winget uninstall --id Logitech.OptionsPlus --exact" in payload["Message"]
    assert "Excluded from automated retry" in payload["Message"]


@pytest.mark.parametrize(
    ("scenario", "expect_retry_hint", "expect_no_retry_note"),
    [
        ("mismatch", False, True),
        ("msi", True, False),
        ("mixed", True, False),
    ],
)
def test_package_summary_retry_hint_gates_incompatible_only(tmp_path, scenario, expect_retry_hint, expect_no_retry_note):
    results = tmp_path / "windows-winget-results.tsv"
    rows = []
    if scenario in ("mismatch", "mixed"):
        rows.append(logitech_row())
    if scenario in ("msi", "mixed"):
        rows.append(["Other.App", "Other", "1.0", "2.0", "", "FAIL", "1603", "3", "l2.log", "MSI 1603"])
    write_results(results, rows)
    functions = ps_functions(UPDATER, ["Test-WinGetUpdateTechnologyMismatch", "Write-WinGetPackageSummary"])
    script = functions + f"""
$ErrorActionPreference = 'Stop'
$WinGetResultFile = {ps_path(results)}
Write-WinGetPackageSummary ([pscustomobject]@{{ Planned = {len(rows)}; Updated = 0; Skipped = 0; RetryMode = $false }})
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert ("Retry failed packages:" in result.stdout) == expect_retry_hint
    assert ("No automated retry" in result.stdout) == expect_no_retry_note
    if scenario != "msi":
        assert "WARN Logi Options+ 2.9.1013853 -> 3.0.1024647 exit -1978335090" in result.stdout


def test_semantic_summary_requires_human_migration_for_incompatible_only(tmp_path):
    results = tmp_path / "windows-winget-results.tsv"
    write_results(results, [logitech_row()])
    functions = ps_functions(
        UPDATER,
        ["Test-WinGetUpdateTechnologyMismatch", "Set-WinGetConsoleSummary", "Write-WindowsSemanticSummary"],
    )
    script = functions + f"""
$ErrorActionPreference = 'Stop'
$WinGetResultFile = {ps_path(results)}
$ResultFile = Join-Path $PSScriptRoot 'missing-windows-results.tsv'
$WinGetInventoryFile = Join-Path $PSScriptRoot 'missing-windows-winget-inventory.tsv'
$script:WinGetInventorySummary = $null
$script:WslConsoleSummary = ''
function Get-WindowsUpdateExitCode {{ return 1 }}
function Get-WinGetManagedInventoryDisplayRows {{ return @() }}
Set-WinGetConsoleSummary ([pscustomobject]@{{ RetryMode = $false; Planned = 1; Updated = 0; Skipped = 0 }})
Write-WindowsSemanticSummary
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FAIL Windows update completed with failures" in result.stdout
    assert "Logi Options+ [Logitech.OptionsPlus] exit -1978335090" in result.stdout
    assert "No automated retry" in result.stdout
    assert "uninstall/install exact id with version check" in result.stdout
    assert "Retry:" not in result.stdout
    assert "Retry failed packages:" not in result.stdout


def test_retry_mode_never_attempts_known_incompatible_rows(tmp_path):
    """Retry mode with only known-incompatible rows must warn, plan nothing, and not launch winget."""
    source = UPDATER.read_text(encoding="utf-8")
    boundary = source.rindex('Write-Verbose "Run directory: $RunDir"')
    previous = tmp_path / "previous-run-windows-winget-results.tsv"
    write_results(previous, [logitech_row()])
    stubs = f"""
$RetryFailedFromTsv = {ps_path(previous)}
function winget {{}}
function Invoke-NativeCaptured {{
  param($LogName, $FileName, $NativeArguments, $OutputEncoding)
  $code = 0
  if ($LogName -in @('windows-winget-list.log', 'windows-winget-list-include-unknown.log')) {{ $code = -1978335189 }}
  return [pscustomobject]@{{ ExitCode = $code; Content = ''; Elapsed = 0; LogPath = $LogName }}
}}
"""
    source = source[:boundary] + stubs + source[boundary:]
    source = (
        "$RunDir = $PSScriptRoot\n$SkipWsl = $true\n"
        + source[source.index("$ErrorActionPreference"):]
    )
    result = powershell(source, tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "known-incompatible failed row(s) excluded from automated retry" in result.stdout
    assert "No retryable packages" in result.stdout
    assert "Logi Options+" not in result.stdout  # incompatible row never re-planned
    results_tsv = (tmp_path / "windows-results.tsv").read_text(encoding="utf-8-sig")
    assert "known-incompatible installer-technology mismatch" in results_tsv
    assert "FAIL" in results_tsv
    assert not list(tmp_path.glob("logs/windows-winget-upgrade-*.log"))  # no winget upgrade attempt


def test_technology_mismatch_documentation_records_evidence_and_boundary():
    text = DOC.read_text(encoding="utf-8")
    lowered = text.lower()
    assert "logitech.optionsplus" in lowered
    assert "2.9.1013853" in text and "3.0.1024647" in text
    assert "-1978335090" in text and "0x8a15008e" in lowered
    assert "update_install_technology_mismatch" in lowered
    assert "actionable permanent incompatibility" in lowered
    assert "never uninstalls or reinstalls" in lowered
    assert "no automated retry" in lowered
    assert "back up" in lowered
    assert "winget uninstall --id logitech.optionsplus --exact" in lowered
    assert "winget install --id logitech.optionsplus --exact" in lowered
    assert "winget list --id logitech.optionsplus --exact" in lowered
    assert "restore" in lowered
