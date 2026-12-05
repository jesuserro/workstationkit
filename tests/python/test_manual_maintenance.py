#!/usr/bin/env python3
"""Safety contracts for the explicitly invoked maintenance command."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAINTENANCE = ROOT / "scripts" / "maintenance"


def test_manual_entrypoint_only_no_scheduler() -> None:
    makefile = (ROOT / "maintenance.mk").read_text(encoding="utf-8")
    windows = (MAINTENANCE / "manual-windows.ps1").read_text(encoding="utf-8").lower()
    assert "maintenance-run:" in makefile
    assert "maintenance-status:" in makefile
    assert "maintenance-dry-run:" in makefile
    assert "tooling-open:" in makefile
    assert "tooling_open.py" in makefile
    assert "maintenance-install:" not in makefile
    assert "maintenance-uninstall:" not in makefile
    for forbidden in ("register-scheduledtask", "new-scheduledtasktrigger", "schtasks",
                      "at 05:00", 'trigger ='):
        assert forbidden not in windows


def test_manual_linux_stages_have_nonmutating_preview(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["XDG_STATE_HOME"] = str(tmp_path / "state")
    for name in ("manual-linux.sh", "manual-apt.sh"):
        res = subprocess.run(
            ["bash", str(MAINTENANCE / name), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
            env=env,
        )
        assert res.returncode == 0, (name, res.stderr)
        assert "DRY_RUN" in res.stdout
    linux = subprocess.run(
        ["bash", str(MAINTENANCE / "manual-linux.sh"), "--dry-run"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
        env=env,
    )
    assert "PIN-FROZEN" in linux.stdout
    assert "tooling-open" in linux.stdout
    assert not (tmp_path / "state").exists()


def test_manual_run_requires_explicit_flag() -> None:
    for name in ("manual-linux.sh", "manual-apt.sh"):
        script = (MAINTENANCE / name).read_text(encoding="utf-8")
        assert "--run" in script
        assert "--dry-run" in script
    assert "flock -n" in (MAINTENANCE / "manual-linux.sh").read_text(encoding="utf-8")
    assert "flock -n" in (MAINTENANCE / "manual-apt.sh").read_text(encoding="utf-8")


def test_manual_windows_has_no_install_uninstall_actions() -> None:
    contents = (MAINTENANCE / "manual-windows.ps1").read_text(encoding="utf-8")
    assert "[switch]$Run,[switch]$Status,[switch]$DryRun" in contents
    assert "[switch]$Install" not in contents
    assert "[switch]$Remove" not in contents
    assert "New-ScheduledTaskAction" not in contents
    assert "Register-ScheduledTask" not in contents
    assert "DOTFILES_MAINTENANCE_NONINTERACTIVE" in contents


def test_manual_nix_isolated_and_fail_closed() -> None:
    script = (MAINTENANCE / "manual-linux.sh").read_text(encoding="utf-8")
    assert 'git clone --quiet --single-branch --branch main' in script
    assert 'HOME_MCP_HOST_SELECTOR="${XDG_CONFIG_HOME:-$HOME/.config}/workstation/home-mcp-tunnel-hostname"' in script
    assert "home_mcp_host_selector.py" in script
    assert script.index("git clone --quiet") < script.index("home_mcp_host_selector.py --selector")
    assert "with_home_mcp_host nix flake check --impure" in script
    assert "home_out=\"$(with_home_mcp_host nix build --impure" in script
    assert "office_out=\"$(nix build" in script
    assert 'grep -q "nixpkgs-unstable.url"' in script
    assert "nix flake update" not in script
    assert 'git diff --exit-code -- flake.lock' in script
    assert 'approved-flake.lock' in script
    assert '"nixpkgs", "home-manager", "nixpkgs-unstable"' in script
    assert "nix flake check --impure --no-build" in script
    assert "build-office" in script and "office_out=" in script
    assert "version-guard" in script
    assert "does not expose the expected ty executable" in script
    assert "would downgrade active ty" in script
    assert script.index("version-guard") < script.index("phase=activate")
    assert "old" in script and '"/activate"' not in script
    assert "--check-unit \"$old_tunnel_unit\"" in script
    assert script.index("--check-unit \"$old_tunnel_unit\"") < script.index(
        'elif "$old/activate"'
    )
    assert "previous generation recovery refused" in script
    assert "firstmate" in script.lower()


def test_manual_maintenance_live_evidence_and_report_contracts() -> None:
    windows = (MAINTENANCE / "manual-windows.ps1").read_text(encoding="utf-8")
    apt = (MAINTENANCE / "manual-apt.sh").read_text(encoding="utf-8")
    linux = (MAINTENANCE / "manual-linux.sh").read_text(encoding="utf-8")
    makefile = (ROOT / "maintenance.mk").read_text(encoding="utf-8")
    update_windows = (ROOT / "scripts" / "update" / "update-windows.ps1").read_text(encoding="utf-8")

    assert "maintenance-report:" in makefile
    assert "-Report" in makefile
    assert "RedirectStandardOutput = $true" in windows
    assert "RedirectStandardError = $true" in windows
    assert "ReadLineAsync" in windows
    assert "DOTFILES_MAINTENANCE_HEARTBEAT_SECONDS" in windows
    assert "[Console]::IsOutputRedirected" in windows
    assert "$env:NO_COLOR" in windows and '$env:TERM -ne "dumb"' in windows
    assert "[ -t 1 ]" in makefile and "-Color" in makefile
    assert "latest-maintenance-report.txt" in windows
    assert "unknown/not verified" in windows
    assert "Get-MaintenanceReportDisposition" in windows
    assert 'Disposition = "never-run"' in windows
    assert 'Disposition = "legacy-incompatible"' in windows
    assert 'Disposition = "partial"' in windows
    assert 'Disposition = "current"' in windows
    assert "aggregate package FAIL; process exit=0 is not authoritative" in windows
    assert "WinGet: FAIL (exit={0}) -" in update_windows
    assert "exit (Get-WindowsUpdateExitCode)" in update_windows
    assert "@@MAINT@@" in apt and "dpkg-query" in apt
    assert "@@MAINT@@" in linux and "nix store diff-closures" in linux
    assert "--firstmate" in linux and "PIN-FROZEN" in linux
    assert "git ls-remote" not in linux
    assert "--tooling-before" in linux and "--tooling-report" in linux
    assert "tooling_open.py" in linux and "TOOLING_URL" in windows
    assert "Write-ToolingLinkBlock" in windows and "tooling-open:" in makefile
    assert "FROZEN" in windows and '"FROZEN"' in windows
    assert "PIN-FROZEN" in windows
    assert "nix flake update" not in linux
    wsl = (MAINTENANCE / "manual-wsl.ps1").read_text(encoding="utf-8")
    assert "& $wsl --update" in wsl
    assert "& $wsl --shutdown" not in wsl
    assert "RESTART_NOT_REQUIRED" in wsl and "RESTART_UNKNOWN" in wsl
    assert "Get-WindowsRestartAssessment" in windows
    assert "RESTART_NOT_PROBED" in windows


def test_restart_assessment_never_restarts_and_unknown_is_fail_closed() -> None:
    windows = (MAINTENANCE / "manual-windows.ps1").read_text(encoding="utf-8")
    wsl = (MAINTENANCE / "manual-wsl.ps1").read_text(encoding="utf-8")
    combined = windows + wsl
    for forbidden in ("Restart-Computer", "Stop-Computer", "& $wsl --shutdown"):
        assert forbidden not in combined
    assert "Windows restart evidence inaccessible" in windows
    assert "update output did not prove restart required or not required" in wsl
    assert "running application/process version was not" in windows


def test_manual_firstmate_stage_emits_frozen_without_network(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["XDG_STATE_HOME"] = str(tmp_path / "state")
    source = tmp_path / "dotfiles-src"
    (source / ".git").mkdir(parents=True)
    (source / "config").mkdir(parents=True)
    pin = "abcdef0123456789abcdef0123456789abcdef01"
    (source / "config" / "firstmate-pin").write_text(f"SHA={pin}\n", encoding="utf-8")
    env["WORKSTATIONKIT_ROOT"] = str(source)
    res = subprocess.run(
        ["bash", str(MAINTENANCE / "manual-linux.sh"), "--firstmate"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
        env=env,
    )
    assert res.returncode == 0, res.stderr
    assert "@@MAINT@@\tFROZEN\tFirstMate PIN-FROZEN\t" in res.stdout
    assert pin[:12] in res.stdout
    assert "no upstream probe" in res.stdout
    assert "ls-remote" not in res.stdout
    assert not any((tmp_path / "state").rglob("*")) if (tmp_path / "state").exists() else True


def test_manual_maintenance_fixtures_cover_required_outcomes() -> None:
    fixtures = ROOT / "tests" / "fixtures" / "maintenance"
    scenarios = {
        "success",
        "no-change",
        "localized-unknown",
        "partial-failure",
        "winget-missing",
        "winget-source-failure",
    }
    assert {path.name for path in fixtures.iterdir() if path.is_dir()} == scenarios
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in fixtures.rglob("*")
        if path.is_file()
    )
    for phase_file in (
        "apt.stream",
        "nix.stream",
        "winget.stream",
        "wsl.stream",
        "firstmate.stream",
    ):
        assert all((fixtures / scenario / phase_file).is_file() for scenario in scenarios)
    for state in (
        "UPDATED",
        "UNCHANGED",
        "HELD",
        "SKIPPED",
        "WARN",
        "FAIL",
        "VALIDATED",
        "ACTIVATED",
        "CHECKED",
        "FROZEN",
        "RESTART_REQUIRED",
    ):
        assert f"\t{state}\t" in text
    assert "PIN-FROZEN" in text
    assert "\tCANDIDATE\t" not in text
    assert "Aviso localizado" in text
    assert "unknown/not verified" in text
    assert "\t1618\t" in text


def test_manual_nix_diff_reports_cloudflared_version_transitions() -> None:
    # Include tunnel client upgrades in the verified UPDATED event allowlist.
    # A real 2026.10.3 -> 2026.11.1 diff was previously reported as UNCHANGED.
    script = (MAINTENANCE / "manual-linux.sh").read_text(encoding="utf-8")
    package_case = next(line for line in script.splitlines() if "python* | uv | ruff | ty |" in line)
    assert " | cloudflared |" in package_case
    assert 'emit_event UPDATED "$package" "$before" "$after"' in script


def test_winget_progress_is_plan_metadata_only():
    """Compact live status names the actual planned app, not installer output."""
    wrapper = (MAINTENANCE / "manual-windows.ps1").read_text(encoding="utf-8")
    updater = (ROOT / "scripts/update/update-windows.ps1").read_text(encoding="utf-8")
    assert '@@WINGET_PROGRESS@@' in updater
    assert 'ConvertTo-TsvValue $package.PackageName' in updater
    assert 'ConvertTo-TsvValue $package.AvailableVersion' in updater
    assert 'Write-Host ("@@WINGET_PROGRESS@@' in updater
    assert '$Name -eq "WinGet" -and $line.StartsWith("@@WINGET_PROGRESS@@' in wrapper
    assert '$activePackage = "{0} [{1}] {2} -> {3}"' in wrapper
    assert '$Name -eq "WinGet" -and $activePackage' in wrapper
    assert 'Get-CleanText $parts[1]' in wrapper
    assert 'Get-CleanText $parts[4]' in wrapper
    assert 'Write-StateLine "RUNNING" ("WinGet - updating {0}"' in wrapper


def test_compact_update_events_deduplicate_and_exclude_unproven_versions(tmp_path):
    from test_workstation_docker import powershell, ps_functions

    script = ps_functions(MAINTENANCE / "manual-windows.ps1", ["Write-MaintenanceReport"])
    script += r'''
$ErrorActionPreference = "Stop"
$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$latestReport = Join-Path $PSScriptRoot 'latest.txt'
$script:Stages = @()
$script:ToolingLinks = @{}
function Get-CleanText { param($Value) return [string]$Value }
function Write-MaintenanceLine { param($Text) }
$one = [pscustomobject]@{Phase='Nix'; State='UPDATED'; Item='pkg'; Before='1'; After='2'}
$script:Events = @($one, $one,
  [pscustomobject]@{Phase='Nix'; State='UPDATED'; Item='same'; Before='2'; After='2'},
  [pscustomobject]@{Phase='Nix'; State='UPDATED'; Item='unknown'; Before='1'; After='unknown/not verified'})
$report = Write-MaintenanceReport $PSScriptRoot (Get-Date) (Get-Date)
$text = Get-Content -LiteralPath $report -Raw
if ($text -notmatch 'Verified update events \(1\):' -or $text -notmatch 'UPDATED=1') { throw $text }
if ($text -notmatch 'not tool versions') { throw 'missing count explanation' }
'''
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
