"""Synthetic checks for the opt-in Termux maintenance script."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "config/windows/android/termux-maintenance.sh"
MANIFEST = ROOT / "config/windows/android/termux-packages.txt"


@pytest.fixture
def termux(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    # Fixture dpkg: only git and tmux are installed.
    (bin_dir / "dpkg-query").write_text(
        '#!/bin/sh\nfor last; do :; done\n'
        'case "$last" in git|tmux) printf "install ok installed 1.0";; *) exit 1;; esac\n')
    (bin_dir / "apt-get").write_text(
        f'#!/bin/sh\necho "apt-get $*" >> "{log}"\n'
        '[ "${FIXTURE_OFFLINE:-}" = 1 ] && [ "$3" = update ] && exit 100\nexit 0\n')
    for tool in bin_dir.iterdir():
        tool.chmod(0o755)

    def run(*args, offline=False, manifest=MANIFEST):
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
        if offline:
            env["FIXTURE_OFFLINE"] = "1"
        result = subprocess.run(["sh", str(SCRIPT), *args[:1], str(manifest), *args[1:]],
                                capture_output=True, text=True, env=env, timeout=30)
        calls = log.read_text().splitlines() if log.exists() else []
        return result, calls

    return run


def test_manifest_declares_approved_common_packages():
    names = MANIFEST.read_text().split()
    assert names == sorted(set(names))
    assert {"tmux", "htop", "iperf3", "dnsutils"} <= set(names)


def test_inventory_is_default_and_never_calls_apt(termux):
    for args in ((), ("inventory",)):
        result, calls = termux(*args)
        assert result.returncode == 0
        assert "INSTALLED git 1.0" in result.stdout
        assert "MISSING htop" in result.stdout
        assert calls == []


def test_changes_require_explicit_approval(termux):
    for mode in ("install", "update"):
        result, calls = termux(mode)
        assert result.returncode == 0
        assert f"PLAN {mode}" in result.stdout and "Nothing changed" in result.stdout
        assert calls == []


def test_offline_approved_change_is_skipped(termux):
    result, calls = termux("install", "--approved", offline=True)
    assert result.returncode == 0
    assert "SKIP install" in result.stdout
    assert all(" install " not in call for call in calls)


def test_approved_install_adds_missing_only_and_update_is_scoped(termux):
    result, calls = termux("install", "--approved")
    assert result.returncode == 0
    install = calls[-1].split()
    assert install[:3] == ["apt-get", "install", "--no-upgrade"]
    assert "git" not in install and "tmux" not in install and "htop" in install

    result, calls = termux("update", "--approved")
    assert calls[-1].split()[:3] == ["apt-get", "install", "--only-upgrade"]
    assert set(calls[-1].split()[3:]) == set(MANIFEST.read_text().split())
    assert not any(word in call for call in calls for word in ("upgrade -y", "full-upgrade", "dist-upgrade"))


def test_rejects_unexpected_arguments_and_invalid_names(termux, tmp_path):
    result, _ = termux("install", "--yes")
    assert result.returncode == 2
    bad = tmp_path / "bad.txt"
    bad.write_text("tmux; rm -rf /\n")
    result, calls = termux("inventory", manifest=bad)
    assert result.returncode == 2 and calls == []
