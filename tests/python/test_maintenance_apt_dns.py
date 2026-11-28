"""APT manual-maintenance regression tests without accessing real package managers."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APT_SCRIPT = ROOT / "scripts/maintenance/manual-apt.sh"


@pytest.mark.parametrize(
    ("scenario", "expected_code", "expected_state"),
    [
        ("success", 0, "UNCHANGED"),
        ("dns-failure", 100, "FAIL"),
        ("timeout", 124, "FAIL"),
    ],
)
def test_apt_update_is_strict_and_upgrade_is_gated(
    scenario: str, expected_code: int, expected_state: str, tmp_path: Path
) -> None:
    """An incomplete refresh must never result in an upgrade or a PASS."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    commands = {
        "dpkg-query": "printf 'demo:amd64\\t1\\n'",
        "dpkg": "printf 'amd64\\n'",
        "apt-mark": "exit 0",
        "apt": "exit 0",
        "apt-get": """
printf '%s\\n' "$*" >> "$APT_FIXTURE/commands.log"
case " $* " in
  *" update "*)
    case "$APT_CASE" in
      success) exit 0 ;;
      dns-failure)
        # The mocked APT reproduces its historical exit=0 without strict mode.
        case " $* " in
          *"APT::Update::Error-Mode=any"*)
            echo "W: Failed to fetch: Temporary failure resolving" >&2
            exit 100 ;;
          *) exit 0 ;;
        esac ;;
      timeout) exit 124 ;;
    esac ;;
  *" upgrade "*)
    touch "$APT_FIXTURE/upgrade-executed"
    exit 0 ;;
esac
exit 3
""",
    }
    for name, body in commands.items():
        path = fakebin / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)

    script = APT_SCRIPT.read_text(encoding="utf-8")
    # Execute the real APT phase, excluding only the root and global flock gate.
    emit_function = (
        "emit_event() {\n"
        + script.split("emit_event() {\n", 1)[1].split("\n}\n", 1)[0]
        + "\n}\n"
    )
    body = script[script.index('work="$(mktemp -d)"') :]
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", emit_function + body],
        env={
            **os.environ,
            "PATH": f"{fakebin}:{os.environ['PATH']}",
            "APT_FIXTURE": str(tmp_path),
            "APT_CASE": scenario,
        },
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == expected_code, result.stdout + result.stderr
    events = [
        line.split("\t")
        for line in result.stdout.splitlines()
        if line.startswith("@@MAINT@@")
    ]
    assert expected_state in [row[1] for row in events]
    assert (
        "APT_OK=" in result.stdout
        if scenario == "success"
        else "APT_OK=" not in result.stdout
    )

    invoked = (tmp_path / "commands.log").read_text(encoding="utf-8").splitlines()
    assert "APT::Update::Error-Mode=any" in invoked[0]
    assert "Acquire::Retries=1" in invoked[0]
    assert "Acquire::http::Timeout=20" in invoked[0]
    assert "Acquire::https::Timeout=20" in invoked[0]
    if scenario == "success":
        assert (tmp_path / "upgrade-executed").exists()
        assert any("upgrade" in command for command in invoked[1:])
    else:
        assert not (tmp_path / "upgrade-executed").exists()
        assert len(invoked) == 1
        assert not any(row[1] in {"UNCHANGED", "UPDATED"} for row in events)
        assert any("upgrade blocked" in row[-1] for row in events if row[1] == "FAIL")


def test_apt_update_has_a_hard_duration_limit() -> None:
    script = APT_SCRIPT.read_text(encoding="utf-8")
    assert "timeout --kill-after=10s 180s apt-get" in script
    assert "apt-get update timed out after 180s; upgrade blocked" in script


def _run_apt_phase(tmp_path: Path, commands: dict[str, str]) -> subprocess.CompletedProcess:
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for name, body in commands.items():
        path = fakebin / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)
    script = APT_SCRIPT.read_text(encoding="utf-8")
    emit_function = (
        "emit_event() {\n"
        + script.split("emit_event() {\n", 1)[1].split("\n}\n", 1)[0]
        + "\n}\n"
    )
    body = script[script.index('work="$(mktemp -d)"') :]
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c", emit_function + body],
        env={**os.environ, "PATH": f"{fakebin}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def test_apt_phased_updates_are_one_benign_deferral_not_skips(tmp_path: Path) -> None:
    """Ubuntu phasing is benign; a genuinely unapplied candidate stays SKIPPED."""
    upgradable = (
        "Listing...\n"
        "libgbm1/noble-updates 25.2.8-0ubuntu0.24.04.5 amd64 [upgradable from: 25.2.8-0ubuntu0.24.04.4]\n"
        "alsa-ucm-conf/noble-updates 1.2.10-1ubuntu5.16 all [upgradable from: 1.2.10-1ubuntu5.15]\n"
        "stuck/noble-updates 2.0 amd64 [upgradable from: 1.0]\n"
    )
    result = _run_apt_phase(
        tmp_path,
        {
            "dpkg-query": "printf 'alsa-ucm-conf:all\\t1.2.10-1ubuntu5.15\\nlibgbm1:amd64\\t25.2.8-0ubuntu0.24.04.4\\nstuck:amd64\\t1.0\\n'",
            "dpkg": "printf 'amd64\\n'",
            "apt-mark": "exit 0",
            "apt": f"cat <<'LIST'\n{upgradable}LIST",
            "apt-get": """
case " $* " in
  *" upgrade "*)
    echo 'Calculating upgrade...'
    echo 'The following upgrades have been deferred due to phasing:'
    echo '  alsa-ucm-conf libgbm1'
    echo '0 upgraded, 0 newly installed, 0 to remove and 3 not upgraded.'
    exit 0 ;;
esac
exit 0
""",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    events = [
        line.split("\t")
        for line in result.stdout.splitlines()
        if line.startswith("@@MAINT@@")
    ]
    phased = [row for row in events if row[1] == "PHASED"]
    assert len(phased) == 1
    assert phased[0][2] == "APT phased updates"
    assert "alsa-ucm-conf libgbm1" in phased[0][5] and "not a failure" in phased[0][5]
    skipped = [row for row in events if row[1] == "SKIPPED"]
    assert [row[2] for row in skipped] == ["stuck:amd64"]
    assert not any(row[1] in {"FAIL", "UNCHANGED"} for row in events)
    # Per-package evidence stays in the stage log (non-marker stdout).
    assert "PHASED libgbm1:amd64 25.2.8-0ubuntu0.24.04.4 -> candidate 25.2.8-0ubuntu0.24.04.5" in result.stdout
    assert "phased=2" in result.stdout and "skipped=1" in result.stdout


def test_apt_upgrade_failure_still_fails_through_tee(tmp_path: Path) -> None:
    result = _run_apt_phase(
        tmp_path,
        {
            "dpkg-query": "printf 'demo:amd64\\t1\\n'",
            "dpkg": "printf 'amd64\\n'",
            "apt-mark": "exit 0",
            "apt": "exit 0",
            "apt-get": 'case " $* " in *" upgrade "*) echo "E: dpkg was interrupted" >&2; exit 100 ;; esac; exit 0',
        },
    )
    assert result.returncode == 100
    assert "E: dpkg was interrupted" in result.stdout
    assert "@@MAINT@@\tFAIL\tAPT upgrade\t\tunknown/not verified\tapt-get upgrade exit=100" in result.stdout
    assert "APT_OK=" not in result.stdout
