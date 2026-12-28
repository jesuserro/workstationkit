"""KeePassXC CLI status: fixed facts, `--version` only, no vault access or leaked output.

Synthetic fakes only: no real KeePassXC binary, vault, key file or credential is used.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/keepassxc_status.py"
RUNBOOK = ROOT / "docs/runbooks/local-technical-auth.md"
SECRET = "test-only-keepassxc-secret-do-not-print"
spec = importlib.util.spec_from_file_location("keepassxc_status", SCRIPT)
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)

FAKE = f"#!{sys.executable}\n" + '''
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
with (here / "calls").open("a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "env": dict(os.environ),
                          "stdin_closed": sys.stdin.read() == ""}) + "\\n")
if (here / "hang").exists():
    time.sleep(60)
print((here / "stdout").read_text())
raise SystemExit(int((here / "code").read_text()))
'''


def install(directory, name, stdout="keepassxc-cli 2.8.0", code=0):
    directory.mkdir(parents=True, exist_ok=True)
    binary = directory / name
    binary.write_text(FAKE)
    binary.chmod(0o755)
    (directory / "stdout").write_text(stdout)
    (directory / "code").write_text(str(code))
    return binary


@pytest.fixture
def host(tmp_path):
    win = tmp_path / "c"
    native_dir = win / "Program Files/KeePassXC"
    linux_dir = tmp_path / "bin"
    linux_dir.mkdir()
    env = {"WSK_WINDOWS_ROOT": str(win), "PATH": str(linux_dir), "HOME": str(tmp_path / "home"),
           "KEEPASSXC_PASSWORD": SECRET, "WSL_INTEROP": "/run/WSL/1_interop"}
    return {"native": native_dir, "linux": linux_dir, "env": env}


def calls(directory):
    log = directory / "calls"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def run_cli(env, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], env=env, capture_output=True,
                          text=True, timeout=30, check=False)


def test_native_windows_cli_reports_fixed_facts_and_runs_version_only(host):
    install(host["native"], "keepassxc-cli.exe")
    row = k.status(host["env"])
    assert row == {"installed": "YES", "source": "windows-native", "version": "2.8.0",
                   "duplicate": "NO", "vault": "NOT_INSPECTED", "mcp_registration": "HOLD"}
    [call] = calls(host["native"])
    assert call["args"] == ["--version"]
    assert call["stdin_closed"]
    # Minimal child environment: interop only, never HOME, secrets or the caller PATH.
    assert set(call["env"]) - {"PWD", "LC_CTYPE"} == {"PATH", "WSL_INTEROP"}
    assert SECRET not in json.dumps(call["env"])


def test_bare_version_output_is_accepted(host):
    install(host["native"], "keepassxc-cli.exe", stdout="2.8.0")
    assert k.status(host["env"])["version"] == "2.8.0"


def test_missing_cli_is_not_ready_and_never_probes(host):
    row = k.status(host["env"])
    assert row["installed"] == "NO" and row["source"] == "none" and row["version"] == "NOT_PROBED"
    proc = run_cli(host["env"])
    assert proc.returncode == 1
    assert "keepassxc installed: NO" in proc.stdout


def test_linux_copy_beside_native_owner_is_reported_as_duplicate(host):
    install(host["native"], "keepassxc-cli.exe")
    install(host["linux"], "keepassxc-cli")
    row = k.status(host["env"])
    assert row["source"] == "windows-native" and row["duplicate"] == "YES"
    assert calls(host["linux"]) == []


def test_linux_only_install_is_detected_without_duplicate(host):
    install(host["linux"], "keepassxc-cli")
    row = k.status(host["env"])
    assert (row["source"], row["duplicate"], row["version"]) == ("linux-path", "NO", "2.8.0")


@pytest.mark.parametrize("stdout,code", [(f"Password: {SECRET}", 0), ("keepassxc-cli 2.8.0", 1)])
def test_unexpected_output_is_categorized_and_never_printed(host, stdout, code):
    install(host["native"], "keepassxc-cli.exe", stdout=stdout, code=code)
    proc = run_cli(host["env"], "--json")
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["version"] == "UNRECOGNIZED"
    assert SECRET not in proc.stdout + proc.stderr


def test_hanging_cli_is_bounded(host):
    install(host["native"], "keepassxc-cli.exe")
    (host["native"] / "hang").write_text("")
    assert k.status(host["env"], timeout=0.5)["version"] == "TIMEOUT"


@pytest.mark.parametrize("extra", [["vault.kdbx"], ["show", "vault.kdbx", "entry"], ["--db", "x"]])
def test_cli_accepts_no_vault_or_entry_arguments(host, extra):
    install(host["native"], "keepassxc-cli.exe")
    proc = run_cli(host["env"], *extra)
    assert proc.returncode == 2
    assert calls(host["native"]) == []


def test_make_target_delegates_to_the_status_script():
    text = (ROOT / "versions.mk").read_text()
    assert "keepassxc-status:\n\t@python3 $(DOTFILES_DIR)/scripts/keepassxc_status.py" in text


def test_no_duplicate_package_or_mcp_registration():
    nix = "\n".join(p.read_text() for p in (ROOT / "nix").rglob("*.nix")) + (ROOT / "flake.nix").read_text()
    assert "keepassxc" not in nix.lower()
    surfaces = [ROOT / "ai/assets/mcps/MANIFEST.yaml", *sorted((ROOT / "config/home").glob("*"))]
    for path in surfaces:
        if path.is_file():
            assert "keepassxc" not in path.read_text().lower(), path


def test_runbook_records_hold_and_forbidden_operations():
    text = RUNBOOK.read_text()
    for needle in ("HOLD", "get_logins", "get_totp", "set_login", "make keepassxc-status", "sops-nix"):
        assert needle in text, needle
    assert "user-mediated unlock" in text.lower()
    for forbidden in ("show", "clip", "export", "attachment-export", "totp"):
        assert f"`{forbidden}`" in text, forbidden
