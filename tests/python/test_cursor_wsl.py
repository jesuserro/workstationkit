"""Managed home-wsl `cursor` wrapper, exercised with fake launchers."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "bin" / "cursor-wsl"
WORKTREE = '/tmp/work tree/it\'s "odd"'


def _script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def sandbox(tmp_path):
    record = tmp_path / "record.json"
    dump = (
        "python3 -c 'import json,os,sys;"
        'json.dump({"argv":sys.argv[1:],"distro":os.environ.get("WSL_DISTRO_NAME")},'
        'open(os.environ["RECORD"],"w"))\' "$@"\n'
    )
    launcher = _script(
        tmp_path / "Local/Programs/cursor/resources/app/bin/cursor", dump
    )
    agent = _script(tmp_path / "bin/agent", dump)
    bin_dir = tmp_path / "fakebin"
    # `wslpath -u C:\...` -> tmp "Local"; `wslpath -w /` -> UNC distro root.
    _script(
        bin_dir / "wslpath",
        f"[ \"$1\" = -w ] && {{ echo '\\\\\\\\wsl.localhost\\\\FakeDistro\\\\'; exit 0; }}\n"
        f'echo "{tmp_path}/Local"\n',
    )
    # `cmd.exe /c echo %LOCALAPPDATA%` must be run from a drive path and with
    # CRLF output; it fails loudly if the cwd is not /mnt/c.
    cmd = _script(
        bin_dir / "cmd.exe",
        'case "$PWD" in /mnt/c) ;; *) echo UNC >&2; exit 9;; esac\n'
        "printf 'C:\\\\Users\\\\x\\\\AppData\\\\Local\\r\\n'\n",
    )
    env = {
        "HOME": str(tmp_path),
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "RECORD": str(record),
        "CURSOR_CMD_EXE": str(cmd),
        "CURSOR_AGENT_BIN": str(agent),
    }

    def run(*args, **overrides):
        merged = {**env, **overrides}
        merged = {k: v for k, v in merged.items() if v is not None}
        record.unlink(missing_ok=True)
        result = subprocess.run(
            [str(WRAPPER), *args],
            check=False,
            env=merged,
            capture_output=True,
            text=True,
        )
        data = json.loads(record.read_text()) if record.exists() else None
        return result, data

    return run, launcher


def test_open_worktree_discovers_launcher_and_sets_distro(sandbox):
    run, _ = sandbox
    if not Path("/mnt/c").is_dir():
        pytest.skip("cmd.exe cwd contract needs /mnt/c")
    result, data = run("-n", WORKTREE)
    assert result.returncode == 0, result.stderr
    assert data == {"argv": ["-n", WORKTREE], "distro": "FakeDistro"}


def test_localappdata_env_skips_cmd_probe(sandbox, tmp_path):
    run, _ = sandbox
    result, data = run(
        "--version",
        LOCALAPPDATA=r"C:\Users\x\AppData\Local",
        CURSOR_CMD_EXE="/nonexistent",
    )
    assert result.returncode == 0, result.stderr
    assert data["argv"] == ["--version"]


def test_explicit_distro_is_preserved(sandbox):
    run, launcher = sandbox
    _, data = run(
        "-n", "w", CURSOR_WSL_LAUNCHER=str(launcher), WSL_DISTRO_NAME="Debian"
    )
    assert data["distro"] == "Debian"


def test_agent_routes_to_agent_cli_without_ide(sandbox):
    run, _ = sandbox
    result, data = run("agent", "--version", CURSOR_CMD_EXE="/nonexistent")
    assert result.returncode == 0, result.stderr
    # Same argv as the former shim passed through; the IDE launcher never ran.
    assert data == {"argv": ["agent", "--version"], "distro": None}


def test_missing_windows_cursor_fails_clearly(sandbox):
    run, _ = sandbox
    result, data = run("-n", "w", CURSOR_WSL_LAUNCHER="/nonexistent/cursor")
    assert result.returncode == 1
    assert data is None
    assert "launcher not found" in result.stderr


def test_home_only_wiring():
    host = (ROOT / "nix/hosts/home-wsl.nix").read_text()
    office = (ROOT / "nix/hosts/office-wsl.nix").read_text()
    assert "bin/cursor-wsl" in host and "force = true" in host
    assert "cursor" not in office
    for module in (ROOT / "nix/modules").glob("*.nix"):
        assert "cursor-wsl" not in module.read_text()
