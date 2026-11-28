#!/usr/bin/env python3
"""Contracts for Windows GitHub CLI shadow diagnostic (previous review)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "windows_gh_shadow.py"
FIXTURE = ROOT / "tests" / "fixtures" / "windows_gh_shadow_sample.json"

spec = importlib.util.spec_from_file_location("windows_gh_shadow", MODULE_PATH)
assert spec is not None and spec.loader is not None
windows_gh_shadow = importlib.util.module_from_spec(spec)
sys.modules["windows_gh_shadow"] = windows_gh_shadow
spec.loader.exec_module(windows_gh_shadow)


def test_classify_shadowed_fixture_holds_msi_and_stale_powershell() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report = windows_gh_shadow.build_report(raw)
    classification = report["classification"]

    assert classification["status"] == "shadowed"
    assert classification["host_action"] == "hold"
    assert "2.81.0" in classification["verdict"]
    assert "2.102.0" in classification["verdict"]
    hold_ids = {hold["id"] for hold in classification["holds"]}
    assert "msi-uninstall-github-cli-2.81.0" in hold_ids
    assert "powershell-7.5.3-stale-record" in hold_ids
    assert "Machine PATH" in classification["rollback"]
    assert "Nix" in classification["nix_wsl_boundary"]


def test_classify_ok_when_resolved_matches_preferred() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    preferred = raw["preferred_by_file_version"]
    raw["resolved"] = {
        "source": preferred["path"],
        "version": f"gh version {preferred['product_version']}",
    }
    raw["registry"] = [row for row in raw["registry"] if row["display_version"] != "2.81.0"]
    raw["powershell"]["uninstall_records"] = [
        row for row in raw["powershell"]["uninstall_records"] if "7.5.3" not in row["display_name"]
    ]
    classification = windows_gh_shadow.classify_shadow(raw)
    assert classification["status"] == "ok"
    assert classification["host_action"] == "none"
    assert classification["holds"] == []


def test_linux_path_parallels_keep_nix_apt_visible() -> None:
    duplicates = [
        {
            "name": "gh",
            "priority_owner": "Nix/Home Manager",
            "alternatives": [{"owner": "APT/Ubuntu", "path": "/usr/bin/gh", "canonical": "/usr/bin/gh"}],
            "note": "Distinct executable targets found in PATH; report-only, no uninstall/removal.",
        }
    ]
    rows = windows_gh_shadow.classify_linux_path_parallels(duplicates)
    assert rows[0]["legitimate_parallel"] is True
    assert rows[0]["suppress_warning"] is False
    assert "Nix + APT" in rows[0]["note"]


def test_cli_fixture_json_exit_zero(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(ROOT)
    code = windows_gh_shadow.main(["--fixture", str(FIXTURE), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["classification"]["status"] == "shadowed"


def test_diagnose_script_and_prefer_helper_exist() -> None:
    assert (ROOT / "config" / "windows" / "Diagnose-GitHubCliShadow.ps1").is_file()
    prefer = (ROOT / "config" / "windows" / "Prefer-ModernGitHubCliPath.ps1").read_text(encoding="utf-8")
    assert "ApplyUserPath is refused" in prefer
    assert "Machine PATH" in prefer
    assert "Authenticode" in prefer
    assert "SelfTest" in prefer
    assert "-ApplySession" in prefer or "ApplySession" in prefer
    common = (ROOT / "config" / "windows" / "profile-common.ps1").read_text(encoding="utf-8")
    # Director re-audit: no silent ProductVersion Path auto-prepend in profile.
    assert "Get-Command gh -All" not in common
    assert "ProductVersion" not in common
    assert "$env:Path" not in common
    assert "Prefer-ModernGitHubCliPath.ps1" in common


def test_versions_mk_documents_diagnose_target() -> None:
    text = (ROOT / "versions.mk").read_text(encoding="utf-8")
    assert "diagnose-windows-gh" in text
    assert "windows_gh_shadow.py" in text
