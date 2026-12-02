"""Read-only Docker host and maintenance regressions (no host upgrades)."""

from __future__ import annotations

import json
import os
import runpy
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCTOR = runpy.run_path(str(ROOT / "scripts/docker_wsl_doctor.py"))


def powershell(script: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    runner = shutil.which("pwsh") or shutil.which("powershell.exe")
    if not runner:
        pytest.skip("PowerShell is unavailable")
    path = tmp_path / "fixture.ps1"
    path.write_text(
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
        + script,
        encoding="utf-8-sig",
    )
    arg = str(path)
    if runner.endswith(".exe"):
        arg = subprocess.check_output(["wslpath", "-w", arg], text=True).strip()
    return subprocess.run(
        [
            runner,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            arg,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


def ps_functions(path: Path, names: list[str]) -> str:
    text = path.read_text(encoding="utf-8")
    functions = []
    for name in names:
        start = text.index("function " + name + " {")
        end = text.index("\nfunction ", start + 1)
        functions.append(text[start:end])
    return "\n".join(functions)


@pytest.mark.parametrize("localized", [False, True])
def test_winget_installed_only_row_single_space_version(
    localized: bool, tmp_path: Path
) -> None:
    # WinGet pads a short ID by ONE space when it fills the column. It has no
    # Available column after a successful upgrade, so upgrade-plan parsing loses it.
    header = (
        "Nombre         Id                   Versión Origen"
        if localized
        else "Name           Id                   Version Source"
    )
    table = (
        header
        + "\n---------------------------------------------------\nDocker Desktop Docker.DockerDesktop 4.96.0  winget\n"
    )
    functions = ps_functions(
        ROOT / "scripts/update/update-windows.ps1",
        [
            "Get-ColumnIndex",
            "Get-Slice",
            "Get-WinGetTableRowsFromText",
            "Get-WinGetPackagePlanFromText",
            "Get-WinGetInstalledVersionFromText",
        ],
    )
    result = powershell(
        functions
        + "\n$text = @'\n"
        + table
        + "'@\n"
        + "$v = Get-WinGetInstalledVersionFromText $text 'Docker.DockerDesktop'\n"
        + "if ($v -ne '4.96.0') { throw \"version=[$v]\" }\n",
        tmp_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_apt_architecture_reconciliation(tmp_path: Path) -> None:
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    commands = {
        "dpkg-query": 'if [ -e "$APT_FIXTURE/after" ]; then v=2; else v=1; fi\nprintf \'libxtst6:amd64\\t%s\\nlibxtst6:i386\\t1\\nheld:amd64\\t1\\nheldall:all\\t1\\n\' "$v"',
        "dpkg": "echo amd64",
        "apt-mark": "printf 'held\\nheldall\\n'",
        "apt": "printf 'libxtst6/noble 2 amd64 [upgradable from: 1]\\nlibxtst6:i386/noble 2 i386 [upgradable from: 1]\\nheld/noble 2 amd64 [upgradable from: 1]\\nheldall/noble 2 all [upgradable from: 1]\\n'",
        "apt-get": 'if [ "$1" = "-y" ]; then touch "$APT_FIXTURE/after"; fi',
    }
    for name, body in commands.items():
        path = fakebin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
    script = (ROOT / "scripts/maintenance/manual-apt.sh").read_text()
    emit = (
        "emit_event() {\n"
        + script.split("emit_event() {\n", 1)[1].split("\n}\n", 1)[0]
        + "\n}\n"
    )
    # Run the real snapshot/upgrade/reconciliation behind fake package managers;
    # omit only the host root/lock gate.
    body = script[script.index('work="$(mktemp -d)"') :]
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", emit + body],
        env={
            **os.environ,
            "PATH": f"{fakebin}:{os.environ['PATH']}",
            "APT_FIXTURE": str(tmp_path),
        },
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    events = [
        line.split("\t")
        for line in result.stdout.splitlines()
        if line.startswith("@@MAINT@@")
    ]
    assert [row[2] for row in events if row[1] == "UPDATED"] == ["libxtst6:amd64"]
    assert [row[2] for row in events if row[1] == "SKIPPED"] == ["libxtst6:i386"]
    assert [row[2] for row in events if row[1] == "HELD"] == [
        "held:amd64",
        "heldall:all",
    ]


@pytest.mark.parametrize("state", ["absent", "present", "broken"])
def test_compinit_docker_precedence_preserves_vendor_files(
    state: str, tmp_path: Path
) -> None:
    vendor = tmp_path / "vendor"
    packaged = tmp_path / "packaged"
    vendor.mkdir()
    packaged.mkdir()
    (packaged / "_docker").write_text("#compdef docker\nreturn 0\n")
    (vendor / "_other").write_text("#compdef other\nreturn 0\n")
    target = tmp_path / "desktop-completion"
    link = vendor / "_docker"
    if state != "absent":
        link.symlink_to(target)
    if state == "present":
        target.write_text("#compdef docker\nreturn 0\n")
    command = [
        "zsh",
        "-f",
        "-c",
        """
        fpath=($1 $2 $fpath)
        autoload -Uz compinit
        compinit -d "$3/dump"
        print -r -- "docker=$_comps[docker] other=$_comps[other]"
    """,
        "fixture",
        str(packaged),
        str(vendor),
        str(tmp_path),
    ]
    # Cold cache, warm cache, then restored Desktop target on a new shell.
    for phase in range(3):
        if phase == 2 and state == "broken":
            target.write_text("#compdef docker\nreturn 0\n")
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=10, check=False
        )
        assert result.returncode == 0, result.stderr
        assert not result.stderr
        assert "docker=_docker other=_other" in result.stdout
    assert (vendor / "_other").read_text().startswith("#compdef other")
    assert link.is_symlink() == (state != "absent")


def test_shared_completion_declaration_precedes_compinit() -> None:
    module = (ROOT / "nix/modules/shell.nix").read_text()
    completion = module.split("completionInit = ''", 1)[1].split("'';", 1)[0]
    assert completion.index(
        'fpath=("${dockerCompletion}/share/zsh/site-functions" $fpath)'
    ) < completion.index("autoload -U compinit")
    assert (
        "${pkgs.docker-client}/share/zsh/site-functions/_docker $out/share/zsh/site-functions/_docker"
        in module
    )
    workstation = (ROOT / "nix/modules/workstation.nix").read_text()
    assert (
        '".local/bin/docker-wsl-doctor" = executable ../../scripts/docker_wsl_doctor.py;'
        in workstation
    )


@pytest.mark.parametrize("distro", ["Ubuntu", "Ubuntu-24.04", "Debian"])
@pytest.mark.parametrize(
    "state", ["missing", "stopped", "disabled", "healthy", "unknown", "daemon-down"]
)
def test_doctor_host_states(
    distro: str, state: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    desktop = {
        "installed": state != "missing",
        "running": state not in ("missing", "stopped"),
        "version": "4.96.0",
        "wslEngineEnabled": True,
        "integratedWslDistros": [distro] if state in ("healthy", "daemon-down") else [],
        "enableIntegrationWithDefaultWslDistro": False,
        "distros": [
            {"name": distro, "version": 2, "default": True},
            {"name": "OtherDistro", "version": 2, "default": False},
        ],
    }
    if state == "unknown":
        desktop = {}
    mount = tmp_path / "cli"
    completion = tmp_path / "_docker"
    completion.symlink_to(mount)
    if state in ("healthy", "daemon-down"):
        mount.write_text("fixture")
    report = DOCTOR["diagnose"](
        distro=distro,
        desktop=desktop,
        cli=(0, "Docker version 29.8.2") if mount.exists() else (127, ""),
        daemon=(0, "29.8.2") if state == "healthy" else (1, ""),
        completion=completion,
        mount_cli=mount,
    )
    checks = {row["check"]: row for row in report["checks"]}
    assert checks["docker_daemon"]["state"] == (
        "PASS" if state == "healthy" else "WARN"
    )
    assert checks["zsh_completion"]["state"] == ("PASS" if mount.exists() else "WARN")
    assert checks["integration:" + distro]["message"].startswith(
        "configuration unknown"
        if state == "unknown"
        else "configured " + ("enabled" if mount.exists() else "disabled")
    )
    assert checks.get("integration:OtherDistro", {}).get("state") != "PASS"
    assert completion.is_symlink()  # No repairs of host-owned files.
    assert sorted(p.name for p in tmp_path.iterdir()) == (
        ["_docker", "cli"] if mount.exists() else ["_docker"]
    )


def test_doctor_nonwsl_and_remote_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://sensitive.example:2376")
    report = DOCTOR["diagnose"](
        distro="",
        desktop={},
        cli=(0, "Docker"),
        daemon=(0, "29"),
        completion=tmp_path / "absent",
        mount_cli=tmp_path / "absent",
    )
    text = json.dumps(report)
    assert "sensitive" not in text
    assert any(
        row["check"] == "wsl" and row["state"] == "SKIP" for row in report["checks"]
    )
    assert any(
        row["check"] == "docker_endpoint" and row["state"] == "WARN"
        for row in report["checks"]
    )
    assert not list(tmp_path.iterdir())


def test_doctor_ignores_non_distro_registry_children(tmp_path: Path) -> None:
    report = DOCTOR["diagnose"](
        distro="Ubuntu",
        desktop={"distros": [{"name": None}, {}]},
        cli=(127, ""),
        daemon=(127, ""),
        completion=tmp_path / "absent",
        mount_cli=tmp_path / "absent",
    )
    rows = [row for row in report["checks"] if row["check"].startswith("integration:")]
    assert len(rows) == 1 and rows[0]["check"] == "integration:Ubuntu"
    assert rows[0]["message"] == "configuration unknown"


def test_default_distro_integration_and_wsl1() -> None:
    desktop = {
        "integratedWslDistros": [],
        "enableIntegrationWithDefaultWslDistro": True,
    }
    assert (
        DOCTOR["integration_status"](
            desktop, {"name": "Ubuntu", "version": 2, "default": True}
        )
        == "enabled"
    )
    assert (
        DOCTOR["integration_status"](
            desktop, {"name": "Debian", "version": 2, "default": False}
        )
        == "disabled"
    )
    assert (
        DOCTOR["integration_status"](
            desktop, {"name": "OldUbuntu", "version": 1, "default": True}
        )
        == "disabled"
    )


def test_doctor_probe_unavailable_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    for exception in (FileNotFoundError(), subprocess.TimeoutExpired("docker", 6)):

        def fail(*args, failure=exception, **kwargs):
            raise failure

        monkeypatch.setattr(subprocess, "run", fail)
        assert DOCTOR["probe"](["docker", "--version"]) == (None, "")
        assert DOCTOR["windows_desktop"]() == {}


@pytest.mark.parametrize("verification_exit", [0, 17])
@pytest.mark.parametrize("msi_admin", [False, True])
def test_docker_updated_pandoc_1603_preserved(
    tmp_path: Path, verification_exit: int, msi_admin: bool
) -> None:
    updater = ROOT / "scripts/update/update-windows.ps1"
    functions = ps_functions(
        updater,
        [
            "Get-ColumnIndex",
            "Get-Slice",
            "Get-WinGetTableRowsFromText",
            "Get-WinGetInstalledVersionFromText",
            "Get-WinGetInstalledEvidenceFromText",
            "Get-WinGetVerifiedVersionDecision",
            "Get-WinGetKnownMessage",
            "Test-WinGetUpdateTechnologyMismatch",
            "Get-PandocMsiEvidence",
            "Get-SafeLogToken",
            "Invoke-WinGetPackageUpgrades",
            "Write-TsvNoBom",
            "Add-TsvLineNoBom",
            "ConvertTo-TsvValue",
            "Add-WinGetDetailedResult",
        ],
    )
    # This exercises upgrade reconciliation, TSV writing and report importing,
    # while replacing only native operations. No actual installer is invoked.
    script = (
        functions
        + r"""
$ErrorActionPreference = "Stop"
$LogDir = $PSScriptRoot
$WinGetResultFile = Join-Path $PSScriptRoot "windows-winget-results.tsv"
$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
Write-TsvNoBom $WinGetResultFile @("package_id`tpackage_name`tversion_before`tversion_target`tversion_after`tstatus`texit_code`tduration_seconds`tlog_path`tmessage")
$script:nativeCalls = 0
$script:verifyCalls = 0
function Get-WinEvent {
  param($FilterHashtable, $MaxEvents, $ErrorAction)
  if (MSI_ADMIN) { [pscustomobject]@{RecordId=42; TimeCreated=(Get-Date); Message='Pandoc: Error 1730. You must be an Administrator to remove this application.'} }
}
function Add-Result { param($Status, $Name, $Message) }
function Invoke-WinGetLiveFiltered {
  param($FileName, $NativeArguments, $LogPath, $OutputEncoding, $DisplayOutput, $VerboseOutput)
  $script:nativeCalls++
  $code = if ($NativeArguments -contains "JohnMacFarlane.Pandoc") { 1603 } else { 0 }
  [System.IO.File]::WriteAllText($LogPath, "Uninstall MSI exit=$code; acción; Return value 3", $script:Utf8NoBom)
  return $code
}
function Invoke-NativeCaptured {
  param($LogName, $FileName, $NativeArguments, $OutputEncoding)
  $script:verifyCalls++
  $content = "Nombre         Id                   Versión Origen`n---------------------------------------------------`nDocker Desktop Docker.DockerDesktop 4.96.0  winget"
  return [pscustomobject]@{ExitCode=VERIFICATION_EXIT; Content=$content; LogPath=(Join-Path $PSScriptRoot $LogName)}
}
$packages = @(
  [pscustomobject]@{PackageId="Docker.DockerDesktop"; PackageName="Docker Desktop"; CurrentVersion="4.95.0"; AvailableVersion="4.96.0"},
  [pscustomobject]@{PackageId="JohnMacFarlane.Pandoc"; PackageName="Pandoc"; CurrentVersion="3.10"; AvailableVersion="3.12.1"}
)
$summary = Invoke-WinGetPackageUpgrades $packages $false $false
$expectedUpdated = if (VERIFICATION_EXIT -eq 0) { 1 } else { 0 }
if ($summary.Updated -ne $expectedUpdated -or $summary.Failed -ne 1 -or $summary.Warned -ne (1 - $expectedUpdated)) { throw "incorrect summary" }
if ($script:nativeCalls -ne 2 -or $script:verifyCalls -ne 1) { throw "unexpected retry/verification" }
$rows = @(Import-Csv -LiteralPath $WinGetResultFile -Delimiter "`t")
if (VERIFICATION_EXIT -eq 0) {
  if ($rows[0].version_after -ne "4.96.0" -or $rows[0].status -ne "OK") { throw "Docker not verified" }
} elseif ($rows[0].version_after -or $rows[0].status -ne "WARN") { throw "failed verification became success" }
if ($rows[1].status -ne "FAIL" -or $rows[1].exit_code -ne "1603" -or $rows[1].version_after) { throw "MSI failure lost" }
$expectedHint = if (MSI_ADMIN) { 'administrator required' } else { 'No forced uninstall' }
if ($rows[1].message -notmatch $expectedHint -or -not (Test-Path -LiteralPath $rows[1].log_path)) { throw "diagnostic evidence lost" }
if (MSI_ADMIN -and (Get-Content $rows[1].log_path -Raw) -notmatch 'event=11730 record=42') { throw 'event evidence missing from log' }
"""
    )
    functions = ps_functions(
        ROOT / "scripts/maintenance/manual-windows.ps1",
        [
            "Get-CleanText",
            "Get-SafeLogPath",
            "Import-WinGetEvidence",
        ],
    )
    script += (
        functions
        + r"""
$script:events = @()
function Add-MaintenanceEvent {
  param($Phase, $State, $Item, $Before, $After, $Message, $LogPath)
  $script:events += [pscustomobject]@{Phase=$Phase; State=$State; Item=$Item; Before=$Before; After=$After}
}
Import-WinGetEvidence $PSScriptRoot $PSScriptRoot
$winget = @($script:events | Where-Object { $_.Phase -eq "WinGet" })
$restart = @($script:events | Where-Object { $_.Phase -eq "Restart assessment" })
if ($winget.Count -ne 2) { throw "unexpected WinGet event count" }
if (VERIFICATION_EXIT -eq 0) {
  if ($winget[0].State -ne "UPDATED" -or $winget[0].After -ne "4.96.0") { throw "report false WARN" }
} elseif ($winget[0].State -ne "WARN") { throw "report lost failed verification" }
if ($winget[1].State -ne "FAIL") { throw "report lost Pandoc failure" }
# Package rows never claim a running-app restart verdict without evidence.
if ($restart.Count -ne 2 -or @($restart | Where-Object { $_.State -ne "RESTART_NOT_PROBED" }).Count -ne 0) { throw "restart assessment overclaimed" }
"""
    )
    result = powershell(
        script.replace("VERIFICATION_EXIT", str(verification_exit)).replace("MSI_ADMIN", "$true" if msi_admin else "$false"), tmp_path
    )
    assert result.returncode == 0, result.stdout + result.stderr
