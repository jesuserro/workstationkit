"""HOME resource profile contracts with disposable Windows and sysctl roots."""

import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/wsl_home_resources.py"
BASELINE = (
    b"\xef\xbb\xbf[wsl2]\r\n# keep this\r\nmemory = 48GB\r\n"
    b"networkingMode=NAT\r\nfirewall=true\r\n\r\n"
    b"[experimental]\r\nhostAddressLoopback=true\r\n"
    b"[other]\r\nvalue=a=b\r\n"
)
EXPECTED = (
    b"\xef\xbb\xbf[wsl2]\r\nprocessors=10\r\nswap=8GB\r\nlocalhostForwarding=true\r\n"
    b"# keep this\r\nmemory = 32GB\r\nnetworkingMode=NAT\r\nfirewall=true\r\n\r\n"
    b"[experimental]\r\nautoMemoryReclaim=gradual\r\nsparseVhd=true\r\n"
    b"[other]\r\nvalue=a=b\r\n"
)


@pytest.fixture
def profile(tmp_path):
    home = tmp_path / "windows"
    home.mkdir()
    sysctl = tmp_path / "sysctl.d"
    sysctl.mkdir()
    backup = tmp_path / "backup"
    config = home / ".wslconfig"
    config.write_bytes(BASELINE)
    dropin = sysctl / "90-local-wsl-memory.conf"

    def run(action, *, host=None, backup_path=backup):
        return subprocess.run(
            [sys.executable, SCRIPT, action, "--home-host", host or socket.gethostname(),
             "--windows-home", home, "--sysctl-dir", sysctl, "--backup", backup_path],
            capture_output=True, text=True, timeout=10,
        )

    return run, config, dropin, backup


def test_exact_plan_apply_idempotence_and_rollback(profile):
    run, config, dropin, backup = profile
    plan = run("plan")
    assert plan.returncode == 0, plan.stderr
    assert "replace windows-home/.wslconfig" in plan.stdout
    assert "create sysctl/90-local-wsl-memory.conf" in plan.stdout
    assert config.read_bytes() == BASELINE
    assert not dropin.exists()
    assert not backup.exists()

    applied = run("apply")
    assert applied.returncode == 0, applied.stderr
    assert config.read_bytes() == EXPECTED
    assert dropin.read_bytes() == b"vm.swappiness=10\n"
    assert os.stat(backup).st_mode & 0o077 == 0
    second = backup.with_name("second")
    assert run("apply", backup_path=second).returncode == 0
    assert not second.exists()

    assert run("rollback").returncode == 0
    assert run("rollback").returncode == 0
    assert config.read_bytes() == BASELINE
    assert not dropin.exists()


@pytest.mark.parametrize("old", [
    b"[wsl2]\nnetworkingMode=mirrored\n",
    b"[wsl2]\nmemory=16GB\nMemory=48GB\n",
    b"[wsl2]\r\nmemory=16GB\n",
    b"[wsl2]\nmemory=16GB # ambiguous\n",
])
def test_ambiguous_configs_fail_closed(profile, old):
    run, config, dropin, backup = profile
    config.write_bytes(old)
    assert run("apply").returncode == 1
    assert config.read_bytes() == old
    assert not dropin.exists()
    assert not backup.exists()


def test_host_binding_and_sysctl_conflict(profile):
    run, config, dropin, backup = profile
    assert run("apply", host=socket.gethostname() + "-office").returncode == 1
    dropin.write_bytes(b"vm.swappiness=30\n")
    assert "drop-in differs" in run("apply").stderr
    assert config.read_bytes() == BASELINE
    assert dropin.read_bytes() == b"vm.swappiness=30\n"
    assert not backup.exists()


def test_rollback_preflights_later_edits(profile):
    run, config, dropin, _ = profile
    assert run("apply").returncode == 0
    config.write_bytes(EXPECTED + b"# later edit\r\n")
    assert "Changed since apply" in run("rollback").stderr
    assert dropin.exists()
    assert config.read_bytes().endswith(b"# later edit\r\n")


def test_existing_sysctl_with_windows_line_endings_is_retained(profile):
    run, _, dropin, _ = profile
    before = b"vm.swappiness=10\r\n"
    dropin.write_bytes(before)
    assert run("apply").returncode == 0
    assert run("rollback").returncode == 0
    assert dropin.read_bytes() == before


def test_missing_config_round_trip(profile):
    run, config, _, _ = profile
    config.unlink()
    assert run("apply").returncode == 0
    assert b"[wsl2]\nmemory=32GB\nprocessors=10\n" in config.read_bytes()
    assert run("rollback").returncode == 0
    assert not config.exists()
