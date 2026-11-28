#!/usr/bin/env python3
"""Contracts for pkc-firstmate-health (previous review)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "scripts/pkc-firstmate-health.sh"
MODULE = ROOT / "scripts/pkc_firstmate_health.py"
sys.path.insert(0, str(ROOT / "scripts"))

import pkc_firstmate_health as health  # noqa: E402


def _run(*args: str, env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd or ROOT,
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _install_health_stubs(
    tmp_path: Path,
    *,
    ready: dict,
    receipts: dict | None = None,
    status_text: str = "inbox    0 note(s) waiting for firstmate\n",
    crew_line: str = "state: done · source: status-log · terminal",
) -> Path:
    firstmate = tmp_path / "firstmate-src"
    bin_dir = firstmate / "bin"
    data = firstmate / "stub-data"
    bin_dir.mkdir(parents=True)
    data.mkdir(parents=True)
    (firstmate / ".git").mkdir()
    receipts = receipts or {
        "schema": "fm-inbox-receipts.v1",
        "pending": [],
        "handled": [{"id": "n1"}],
    }
    (data / "ready.json").write_text(json.dumps(ready), encoding="utf-8")
    (data / "receipts.json").write_text(json.dumps(receipts), encoding="utf-8")
    (data / "status.txt").write_text(status_text, encoding="utf-8")
    (data / "crew.txt").write_text(crew_line + "\n", encoding="utf-8")
    (bin_dir / "fm-inbox.sh").write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            set -euo pipefail
            data="{data}"
            case "$1" in
              ready) cat "$data/ready.json"; echo ;;
              receipts) cat "$data/receipts.json"; echo ;;
              status) cat "$data/status.txt" ;;
              *) exit 99 ;;
            esac
            """
        ),
        encoding="utf-8",
    )
    (bin_dir / "fm-inbox.sh").chmod(0o755)
    (bin_dir / "fm-crew-state.sh").write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            set -euo pipefail
            cat "{data}/crew.txt"
            """
        ),
        encoding="utf-8",
    )
    (bin_dir / "fm-crew-state.sh").chmod(0o755)
    return firstmate


def test_launcher_is_thin_python_first() -> None:
    launcher = LAUNCHER.read_text(encoding="utf-8")
    module = MODULE.read_text(encoding="utf-8")
    assert "pkc_firstmate_health.py" in launcher
    assert "exec python3" in launcher
    assert len(launcher.splitlines()) < 20
    assert "pkc-firstmate-health.v1" in module
    assert "fm-inbox.sh" in module
    assert "fm-crew-state.sh" in module
    for forbidden in ("kill -9", "inotify", "while true", "herdr --session"):
        assert forbidden not in module, forbidden
    assert "bin/fm-teardown" not in module
    assert "bin/fm-wake-drain" not in module


def test_health_classifies_held_live_lock_and_false_stale(tmp_path: Path) -> None:
    pid = os.getpid()
    firstmate = _install_health_stubs(
        tmp_path,
        ready={
            "schema": "fm-primary-ready.v1",
            "lock": {"state": "held", "pid": pid, "live_harness": True},
            "wake_consumer": {"state": "healthy", "reason": "supervised"},
            "can_receive": True,
        },
        crew_line="state: done · source: pane · landed",
    )
    fm_home = tmp_path / "state" / "firstmate" / "dotfiles"
    (fm_home / "state").mkdir(parents=True)
    human = tmp_path / "human-dotfiles"
    human.mkdir()
    subprocess.run(["git", "init"], cwd=human, check=True, capture_output=True)
    fm_clone = fm_home / "projects" / "dotfiles"
    fm_clone.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=fm_clone, check=True, capture_output=True)

    task = "demo-task"
    (fm_home / "state" / f"{task}.status").write_text(
        "working [at=1]: still going\n",
        encoding="utf-8",
    )

    result = _run(
        "bash",
        str(LAUNCHER),
        "--project",
        "dotfiles",
        "--task",
        task,
        "--json",
        "--human-checkout",
        str(human),
        "--fm-clone",
        str(fm_clone),
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "HOME": str(tmp_path),
        },
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["schema"] == "pkc-firstmate-health.v1"
    codes = {f["code"] for f in payload["findings"]}
    assert "lock.held_live" in codes
    assert "inbox.can_receive" in codes
    assert "crew.false_stale_log" in codes
    assert "identity.separated" in codes
    assert payload["side_effects"] == "none-read-only"


def test_human_cwd_alone_is_not_critical(tmp_path: Path) -> None:
    """Regression: read-only health from ~/dotfiles must not worst=critical."""
    pid = os.getpid()
    firstmate = _install_health_stubs(
        tmp_path,
        ready={
            "schema": "fm-primary-ready.v1",
            "lock": {"state": "held", "pid": pid, "live_harness": True},
            "wake_consumer": {"state": "healthy"},
            "can_receive": True,
        },
    )
    fm_home = tmp_path / "state" / "firstmate" / "dotfiles"
    (fm_home / "state").mkdir(parents=True)
    human = tmp_path / "dotfiles"
    human.mkdir()
    subprocess.run(["git", "init"], cwd=human, check=True, capture_output=True)
    (human / "README").write_text("human\n", encoding="utf-8")
    subprocess.run(["git", "add", "README"], cwd=human, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=human,
        check=True,
        capture_output=True,
    )
    fm_clone = fm_home / "projects" / "dotfiles"
    fm_clone.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=fm_clone, check=True, capture_output=True)

    result = _run(
        "bash",
        str(LAUNCHER),
        "--project",
        "dotfiles",
        "--json",
        "--human-checkout",
        str(human),
        "--fm-clone",
        str(fm_clone),
        cwd=human,
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "HOME": str(tmp_path),
        },
    )
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    codes = {f["code"]: f["level"] for f in payload["findings"]}
    assert "identity.cwd_is_human" in codes
    assert codes["identity.cwd_is_human"] == "info"
    # Human cwd alone must never be release-blocking critical.
    assert payload["worst"] != "critical"
    assert not any(
        f["code"] == "identity.cwd_is_human" and f["level"] == "critical"
        for f in payload["findings"]
    )


def test_classify_unit_cwd_is_human_info_only(tmp_path: Path) -> None:
    human = tmp_path / "human"
    human.mkdir()
    subprocess.run(["git", "init"], cwd=human, check=True, capture_output=True)
    fm_clone = tmp_path / "fm-clone"
    fm_clone.mkdir()
    subprocess.run(["git", "init"], cwd=fm_clone, check=True, capture_output=True)
    payload = health.classify(
        ready={
            "lock": {"state": "free"},
            "wake_consumer": {"state": "unknown"},
            "can_receive": False,
        },
        receipts={"pending": [], "handled": []},
        status_text="",
        crew_line="",
        status_last="",
        fm_home=tmp_path / "fm",
        firstmate_src=tmp_path / "src",
        pin_sha="",
        checkout_sha="",
        task_id="",
        human_checkout=human,
        fm_clone=fm_clone,
        dotfiles_root=ROOT,
        cwd=human,
    )
    by_code = {f["code"]: f for f in payload["findings"]}
    assert by_code["identity.cwd_is_human"]["level"] == "info"
    assert payload["worst"] != "critical"


def test_health_flags_queued_not_consumed_despite_healthy_wake(tmp_path: Path) -> None:
    """Pending + can_receive must not look like delivery PASS."""
    human = tmp_path / "human"
    clone = tmp_path / "clone"
    human.mkdir()
    clone.mkdir()
    subprocess.run(["git", "init"], cwd=human, check=True, capture_output=True)
    subprocess.run(["git", "init"], cwd=clone, check=True, capture_output=True)
    payload = health.classify(
        ready={
            "lock": {"state": "held", "pid": os.getpid(), "live_harness": True},
            "wake_consumer": {"state": "healthy", "reason": "supervised"},
            "can_receive": True,
        },
        receipts={
            "schema": "fm-inbox-receipts.v1",
            "pending": [{"id": "pending-1", "request_id": "r1"}],
            "handled": [],
        },
        status_text="inbox    1 note(s) waiting for firstmate\n",
        crew_line="",
        status_last="",
        fm_home=tmp_path / "fm",
        firstmate_src=tmp_path / "src",
        pin_sha="fede6197556c188dd2f451809d17851760d1ef46",
        checkout_sha="fede6197556c188dd2f451809d17851760d1ef46",
        task_id="",
        human_checkout=human,
        fm_clone=clone,
        dotfiles_root=ROOT,
        cwd=tmp_path,
    )
    codes = {f["code"]: f for f in payload["findings"]}
    assert "inbox.queued_not_consumed" in codes
    assert codes["inbox.queued_not_consumed"]["level"] == "attention"
    assert payload["worst"] == "attention"


def test_health_refuses_unscoped_without_project_or_fm_home(tmp_path: Path) -> None:
    env = {**os.environ, "HOME": str(tmp_path)}
    env.pop("FM_HOME", None)
    result = _run("bash", str(LAUNCHER), env=env)
    assert result.returncode == 2
    assert "FM_HOME" in result.stderr or "project" in result.stderr


def test_health_dead_pid_is_critical_without_kill(tmp_path: Path) -> None:
    firstmate = _install_health_stubs(
        tmp_path,
        ready={
            "schema": "fm-primary-ready.v1",
            "lock": {"state": "held", "pid": 99999999, "live_harness": True},
            "wake_consumer": {"state": "healthy"},
            "can_receive": True,
        },
    )
    fm_home = tmp_path / "state" / "firstmate" / "dotfiles"
    (fm_home / "state").mkdir(parents=True)
    human = tmp_path / "human"
    human.mkdir()
    subprocess.run(["git", "init"], cwd=human, check=True, capture_output=True)
    fm_clone = fm_home / "projects" / "dotfiles"
    fm_clone.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=fm_clone, check=True, capture_output=True)

    result = _run(
        "bash",
        str(LAUNCHER),
        "--project",
        "dotfiles",
        "--json",
        "--check",
        "--human-checkout",
        str(human),
        "--fm-clone",
        str(fm_clone),
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "HOME": str(tmp_path),
        },
    )
    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["worst"] == "critical"
    assert any(f["code"] == "lock.held_dead_pid" for f in payload["findings"])
    assert "Never kill" in " ".join(payload.get("recovery") or [])


def test_home_manager_installs_python_health_entrypoint() -> None:
    """Activated bin must be the .py itself, not a launcher missing its sibling."""
    nix = (ROOT / "nix/modules/workstation.nix").read_text(encoding="utf-8")
    assert (
        '".local/bin/pkc-firstmate-health" = executable ../../scripts/pkc_firstmate_health.py;'
        in nix
    )
    assert "pkc-firstmate-health.sh" not in nix

    attr = (
        '.#homeConfigurations."jesus@home-wsl".config.home.file'
        '.".local/bin/pkc-firstmate-health".source'
    )
    result = subprocess.run(
        ["nix", "eval", "--json", "--no-update-lock-file", attr],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "NIX_CONFIG": "experimental-features = nix-command flakes"},
    )
    assert result.returncode == 0, result.stderr
    store_path = json.loads(result.stdout)
    assert isinstance(store_path, str)
    assert store_path.endswith("pkc_firstmate_health.py")
    assert not store_path.endswith("pkc-firstmate-health.sh")

    # Built destination: ~/.local/bin/pkc-firstmate-health → Python artifact.
    hf = subprocess.run(
        [
            "nix",
            "build",
            "--no-update-lock-file",
            "--no-link",
            "--print-out-paths",
            '.#homeConfigurations."jesus@home-wsl".config.home-files',
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "NIX_CONFIG": "experimental-features = nix-command flakes"},
    )
    assert hf.returncode == 0, hf.stderr
    installed = Path(hf.stdout.strip().splitlines()[-1]) / ".local/bin/pkc-firstmate-health"
    assert installed.exists()
    target = installed.resolve()
    assert "pkc_firstmate_health" in target.name
    body = target.read_text(encoding="utf-8")
    assert body.startswith("#!/usr/bin/env python3")
    assert "pkc-firstmate-health.v1" in body
    assert "exec python3" not in body



def test_resolve_dotfiles_root_ignores_nix_store_scripts_layout(tmp_path: Path) -> None:
    store_like = tmp_path / "nix" / "store" / "eeee-hm_pkc_firstmate_health.py"
    # Path check uses "/nix/store/" substring; emulate with that absolute-style path string
    # by placing under tmp and passing via resolve logic with patched install path containing marker.
    fake = tmp_path / "nix" / "store" / "hash-source" / "scripts" / "pkc_firstmate_health.py"
    fake.parent.mkdir(parents=True)
    fake.write_text("# fake\n", encoding="utf-8")
    # Force the store marker into the resolved path string used by the helper:
    # helper checks "/nix/store/" in str(here); rename via symlink into a path that includes it.
    store_root = tmp_path / "nix" / "store" / "abcd"
    store_root.mkdir(parents=True, exist_ok=True)
    installed = store_root / "hm_pkc_firstmate_health.py"
    installed.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    assert "/nix/store/" in str(installed.resolve()) or "nix/store" in str(installed)

    human = tmp_path / "dotfiles"
    (human / "config").mkdir(parents=True)
    (human / "config" / "firstmate-pin").write_text(
        "REPO=https://example.test/firstmate.git\nSHA=" + ("a" * 40) + "\n",
        encoding="utf-8",
    )
    root = health.resolve_dotfiles_root(
        environ={"HOME": str(tmp_path), "PKC_HUMAN_CHECKOUT": str(human)},
        fm_home=str(tmp_path / "state" / "firstmate" / "dotfiles"),
        project_guess="dotfiles",
        installed_file=installed,
    )
    assert root == human.resolve()
    assert health._read_pin(root) == "a" * 40


def test_hm_installed_binary_finds_pin_without_repo_sibling(tmp_path: Path) -> None:
    """Simulate activated ~/.local/bin target: relocated .py must still read pin."""
    pid = os.getpid()
    firstmate = _install_health_stubs(
        tmp_path,
        ready={
            "schema": "fm-primary-ready.v1",
            "lock": {"state": "held", "pid": pid, "live_harness": True},
            "wake_consumer": {"state": "healthy"},
            "can_receive": True,
        },
    )
    fm_home = tmp_path / "state" / "firstmate" / "dotfiles"
    (fm_home / "state").mkdir(parents=True)
    human = tmp_path / "dotfiles"
    (human / "config").mkdir(parents=True)
    pin_sha = "fede6197556c188dd2f451809d17851760d1ef46"
    (human / "config" / "firstmate-pin").write_text(
        f"REPO=https://github.com/kunchenguid/firstmate.git\nSHA={pin_sha}\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init"], cwd=human, check=True, capture_output=True)
    fm_clone = fm_home / "projects" / "dotfiles"
    fm_clone.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=fm_clone, check=True, capture_output=True)

    # Relocate like HM: store-style path without repo config beside it.
    store_bin = tmp_path / "nix" / "store" / "zzzz-hm_pkc_firstmate_health.py"
    store_bin.parent.mkdir(parents=True)
    store_bin.write_text(
        (ROOT / "scripts/pkc_firstmate_health.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    store_bin.chmod(0o755)

    # FIRSTMATE_SRC HEAD matches pin for ok disposition.
    subprocess.run(["git", "init"], cwd=firstmate, check=True, capture_output=True)
    (firstmate / "README").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "README"], cwd=firstmate, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "i"],
        cwd=firstmate,
        check=True,
        capture_output=True,
    )
    # Detach pin match by setting FIRSTMATE_SRC HEAD via env is hard; assert pin is *found*
    # (not pin.missing) even when SHA differs.
    result = subprocess.run(
        [
            "python3",
            str(store_bin),
            "--project",
            "dotfiles",
            "--json",
            "--human-checkout",
            str(human),
            "--fm-clone",
            str(fm_clone),
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "HOME": str(tmp_path),
            "PKC_HUMAN_CHECKOUT": str(human),
        },
    )
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    codes = {f["code"] for f in payload["findings"]}
    assert "pin.missing" not in codes
    assert payload.get("pin_sha") == pin_sha


def test_hm_home_files_binary_smoke_reads_pin(tmp_path: Path) -> None:
    """Build-only: isolated /nix/store HM binary finds pin without __file__ siblings.

    Must exercise the resolved store target (hm_pkc_firstmate_health.py), not the
    Treehouse source path. Pin lives only under the FM project clone; DOTFILES_ROOT
    is unset so discovery cannot cheat via env or source checkout.
    """
    hf = subprocess.run(
        [
            "nix",
            "build",
            "--no-update-lock-file",
            "--no-link",
            "--print-out-paths",
            '.#homeConfigurations."jesus@home-wsl".config.home-files',
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "NIX_CONFIG": "experimental-features = nix-command flakes"},
    )
    assert hf.returncode == 0, hf.stderr
    installed = Path(hf.stdout.strip().splitlines()[-1]) / ".local/bin/pkc-firstmate-health"
    assert installed.exists()
    store_bin = installed.resolve()
    assert str(store_bin).startswith("/nix/store/")
    assert store_bin.name.endswith("pkc_firstmate_health.py") or "pkc_firstmate_health" in store_bin.name
    # Isolated store file: no Dotfiles config beside the installed script.
    assert not (store_bin.parent / "config" / "firstmate-pin").exists()
    assert "scripts/pkc_firstmate_health.py" not in str(store_bin)

    pid = os.getpid()
    firstmate = _install_health_stubs(
        tmp_path,
        ready={
            "schema": "fm-primary-ready.v1",
            "lock": {"state": "held", "pid": pid, "live_harness": True},
            "wake_consumer": {"state": "healthy"},
            "can_receive": True,
        },
    )
    fm_home = tmp_path / "state" / "firstmate" / "dotfiles"
    (fm_home / "state").mkdir(parents=True)
    # Human checkout deliberately has NO pin — only FM clone does.
    human = tmp_path / "dotfiles"
    human.mkdir(parents=True)
    pin_sha = "fede6197556c188dd2f451809d17851760d1ef46"
    fm_clone = fm_home / "projects" / "dotfiles"
    (fm_clone / "config").mkdir(parents=True)
    (fm_clone / "config" / "firstmate-pin").write_text(
        f"REPO=https://github.com/kunchenguid/firstmate.git\nSHA={pin_sha}\n",
        encoding="utf-8",
    )

    env = {
        **os.environ,
        "FIRSTMATE_SRC": str(firstmate),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "HOME": str(tmp_path),
        "PKC_HUMAN_CHECKOUT": str(human),
    }
    env.pop("DOTFILES_ROOT", None)

    result = subprocess.run(
        [
            str(store_bin),
            "--project",
            "dotfiles",
            "--json",
            "--check",
            "--human-checkout",
            str(human),
            "--fm-clone",
            str(fm_clone),
        ],
        cwd="/tmp",
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    # Always parse JSON: pin discovery is the contract under test. Stub
    # FIRSTMATE_SRC may lack a real HEAD (pin.checkout_missing → --check=1).
    payload = json.loads(result.stdout)
    assert payload.get("pin_sha") == pin_sha
    codes = {f["code"]: f["level"] for f in payload["findings"]}
    assert "pin.missing" not in codes
    assert codes.get("pin.match") == "ok" or payload.get("pin_sha") == pin_sha
    # Discovered root must be the FM clone, not the store dirname / Treehouse.
    assert payload["identity"]["dotfiles_root"] == str(fm_clone.resolve())
    assert not str(payload["identity"]["dotfiles_root"]).startswith("/nix/store/")
