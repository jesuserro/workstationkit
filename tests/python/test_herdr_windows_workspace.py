"""Synthetic contracts for the native Windows workspace and private inventory."""

import importlib.util
import json
from pathlib import Path
import stat
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/herdr_windows_workspace.py"
MODULE = importlib.util.spec_from_file_location("herdr_windows_workspace", SCRIPT)
assert MODULE and MODULE.loader
workspace = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(workspace)

HOME = r"C:\Users\Example User"
WSL = {"id": "linux/sp1", "name": "Windows", "machine": "linux", "folder": "/home/example"}
WINDOWS = {"id": "sp2", "name": "Windows", "machine": None, "folder": HOME}
SHELL = "pwsh.exe"
SPEC = json.loads(workspace.SPEC.read_text(encoding="utf-8"))


def test_inventory_omits_terminal_and_other_private_runtime_fields():
    value = {"spaces": [{**WSL, "tabs": [{"terminals": ["t1"]}]}], "recent": ["sp1"]}
    assert workspace.space_inventory(value) == {"spaces": [WSL]}


@pytest.mark.parametrize("spaces", [[{**WINDOWS, "machine": 1}], [WINDOWS, WINDOWS], [{}]])
def test_malformed_inventory_fails_closed(spaces):
    with pytest.raises(ValueError):
        workspace.space_inventory({"spaces": spaces})


def test_reconcile_native_space_and_ignore_same_named_wsl_space():
    assert SPEC["name"] == "Windows"
    assert workspace.reconcile({"spaces": [WSL]}, SPEC["name"], HOME) == "create"
    assert workspace.reconcile(
        {"spaces": [WSL, WINDOWS]}, SPEC["name"], "c:/users/example user/"
    ) == "reuse"


@pytest.mark.parametrize("folder", ["/mnt/c/Users/Example User", r"\\example.invalid\share"])
def test_blocks_non_native_home(folder):
    with pytest.raises(ValueError, match="native drive"):
        workspace.reconcile({"spaces": []}, SPEC["name"], folder)


@pytest.mark.parametrize("spaces", [[WINDOWS, {**WINDOWS, "id": "sp3"}],
                                    [{**WINDOWS, "folder": "C:/Other"}]])
def test_local_conflict_stops_reconciliation(spaces):
    with pytest.raises(ValueError, match="conflicts"):
        workspace.reconcile({"spaces": spaces}, SPEC["name"], HOME)


def test_create_backs_up_before_native_call_and_rerun_reuses(tmp_path, monkeypatch):
    backup = tmp_path / "before.json"
    app = "herdr-app.exe"
    calls = []

    def native(exe, *args):
        assert json.loads(backup.read_text(encoding="utf-8")) == {"spaces": [WSL]}
        calls.append((exe, args[:2], json.loads(args[2])))
        return {"space": WINDOWS["id"], "tab": "tb2", "terminal": "t2"}

    monkeypatch.setattr(workspace, "native_json", native)
    assert workspace.apply(app, {"spaces": [WSL]}, backup, SPEC, HOME, SHELL) == "created sp2"
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert calls == [(app, ("do", "space.new"), {
        "name": "Windows", "tab": "PowerShell", "machine": "", "folder": HOME,
        "argv": [SHELL, "-NoLogo"], "focus": False,
    })]
    assert workspace.apply(app, {"spaces": [WSL, WINDOWS]}, backup, SPEC, HOME, SHELL) == "reuse"
    assert len(calls) == 1


def test_existing_backup_blocks_create(tmp_path, monkeypatch):
    backup = tmp_path / "before.json"
    backup.write_text("original", encoding="utf-8")
    monkeypatch.setattr(workspace, "native_json", lambda *args: pytest.fail("unexpected App call"))
    with pytest.raises(FileExistsError):
        workspace.apply("herdr-app.exe", {"spaces": []}, backup, SPEC, HOME, SHELL)
    assert backup.read_text(encoding="utf-8") == "original"


@pytest.mark.parametrize("preferred, works, version", [
    ("pwsh.exe", True, (7, 0)),
    ("pwsh.exe", False, (5, 1)),
    (None, False, (5, 1)),
])
def test_prefers_verified_power_shell_and_falls_back(monkeypatch, preferred, works, version):
    monkeypatch.setattr(workspace.shutil, "which", {
        "pwsh.exe": preferred, "powershell.exe": "powershell.exe",
    }.get)
    calls = []

    def probe(exe, major, minor=0):
        calls.append((major, minor))
        if major == 7 and not works:
            raise OSError("PowerShell 7 unavailable")
        return HOME, SHELL

    monkeypatch.setattr(workspace, "probe_powershell", probe)
    assert workspace.windows_shell(None) == (HOME, SHELL)
    assert calls[-1] == version
    assert len(calls) == (2 if preferred and not works else 1)


def test_powershell_probe_requires_native_paths(monkeypatch):
    monkeypatch.setattr(workspace.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        a[0], 0, stdout=json.dumps({"shell": "C:/PowerShell/pwsh.exe", "home": "/mnt/c/Users/Example"}),
    ))
    with pytest.raises(ValueError, match="native Windows paths"):
        workspace.probe_powershell("pwsh.exe", 7)


def test_app_error_hides_private_output(monkeypatch):
    monkeypatch.setattr(workspace.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        a[0], 0, stdout='{"error":"private path"}',
    ))
    with pytest.raises(ValueError, match="^Herdr App rejected the command"):
        workspace.native_json("herdr-app.exe", "ls")


def test_lost_create_reply_retains_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "native_json", lambda *args: {})
    backup = tmp_path / "before.json"
    with pytest.raises(ValueError, match="Creation could not be confirmed"):
        workspace.apply("herdr-app.exe", {"spaces": [WSL]}, backup, SPEC, HOME, SHELL)
    assert json.loads(backup.read_text(encoding="utf-8")) == {"spaces": [WSL]}


def test_inventory_output_rejects_git_checkout():
    with pytest.raises(ValueError, match="outside Git"):
        workspace.private_path(workspace.ROOT / "private-inventory.json")
