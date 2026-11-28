"""Behavioral contracts for bounded native first-job bootstrap."""

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("bootstrap", ROOT / "scripts/pkc_firstmate_bootstrap.py")
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    home = tmp_path / "state/firstmate/test"
    (home / "state").mkdir(parents=True)
    source = tmp_path / "source"
    source.mkdir()
    (source / ".pi/extensions").mkdir(parents=True)
    extension = source / ".pi/extensions/fm-primary-pi-watch.ts"
    extension.write_text("native extension fixture")
    (home / "state/.pi-watch-extension-loaded").write_text("sha256:" + hashlib.sha256(extension.read_bytes()).hexdigest() + "\n20\ngeneration=1 phase=active\n")
    project = tmp_path / "project"
    project.mkdir()
    launcher = tmp_path / "pkc-firstmate-visible"
    launcher.touch()
    args = argparse.Namespace(home=str(home), source=str(source), session="fm-lab-test", pane="w2:p1", terminal="term_test", allow_start=False, wait_seconds=1, project="test", project_cwd=str(project), launcher=str(launcher))
    worker = bootstrap.Bootstrap(args)
    state = {
        "pane": {"pane_id": args.pane, "terminal_id": args.terminal},
        "info": {"pane_id": args.pane, "shell_pid": 10, "foreground_processes": [{"pid": 20, "name": "pi"}]},
        "agent": {"pane_id": args.pane, "terminal_id": args.terminal, "agent": "pi", "agent_status": "idle", "interactive_ready": True},
        "ready": {"lock": {"state": "held", "pid": 20, "live_harness": True}, "can_receive": False},
        "identity": {"pid": 20, "start": "123", "state": "S", "home": str(home), "cwd": str(source)},
        "shell_identity": {"pid": 10, "start": "12", "state": "S", "home": "", "cwd": str(project)},
        "calls": [],
    }

    def herdr(*argv):
        state["calls"].append(argv)
        if argv[:2] == ("pane", "get"):
            return {"pane": copy.deepcopy(state["pane"])}
        if argv[:2] == ("pane", "process-info"):
            return {"process_info": copy.deepcopy(state["info"])}
        if argv == ("agent", "list"):
            return {"agents": [copy.deepcopy(state["agent"])] if state["agent"] else []}
        if argv[:2] == ("pane", "run"):
            if state.get("launch_timeout"):
                raise bootstrap.Refused("timeout; launch may have occurred")
            state["agent"] = {"pane_id": args.pane, "terminal_id": args.terminal, "agent": "pi", "agent_status": "idle"}
            state["info"]["foreground_processes"] = [{"pid": 20, "name": "pi"}]
            return {}
        if argv[:2] == ("agent", "prompt"):
            if state.get("prompt_timeout"):
                raise bootstrap.Refused("timeout; delivery may have occurred")
            if argv[-1].startswith("!"):
                state["ready"]["lock"] = {"state": "held", "pid": 20, "live_harness": True}
            elif argv[-1] == "/fm-watch-arm-pi":
                state["ready"]["can_receive"] = True
            return {}
        raise AssertionError(argv)

    monkeypatch.setattr(worker, "herdr", herdr)
    monkeypatch.setattr(worker, "ready", lambda: copy.deepcopy(state["ready"]))
    monkeypatch.setattr(bootstrap, "process", lambda pid: {**state["shell_identity" if int(pid) == 10 else "identity"], "pid": int(pid)})
    return worker, state


def inputs(state):
    return [c for c in state["calls"] if c[:2] in (("pane", "run"), ("agent", "prompt"))]


def test_idle_live_owner_repairs_once_then_reuses(lab):
    worker, state = lab
    result = worker.run()
    assert result["ready"] is True
    assert result["work_submitted"] is result["execution_confirmed"] is False
    assert inputs(state) == [("agent", "prompt", "w2:p1", "/fm-watch-arm-pi")]
    state["calls"].clear()
    assert worker.run()["started"] is False
    assert inputs(state) == []


@pytest.mark.parametrize("status", ["idle", "working", "done"])
def test_healthy_owner_never_gets_input(lab, status):
    worker, state = lab
    state["ready"]["can_receive"] = True
    state["agent"]["agent_status"] = status
    result = worker.run()
    assert result["ready"] is True
    assert result["started"] is False
    assert result["work_submitted"] is result["execution_confirmed"] is False
    assert not inputs(state)


@pytest.mark.parametrize("fault", ["home", "pid", "live_lock"])
def test_done_requires_existing_owner_proof(lab, fault):
    worker, state = lab
    state["ready"]["can_receive"] = True
    state["agent"]["agent_status"] = "done"
    if fault == "home":
        state["identity"]["home"] = "/another-home"
    elif fault == "pid":
        state["ready"]["lock"]["pid"] = 99
    else:
        state["ready"]["lock"]["live_harness"] = False
    with pytest.raises(bootstrap.Refused):
        worker.run()
    assert not inputs(state)


@pytest.mark.parametrize("status", ["working", "blocked", "unknown", "done"])
def test_unhealthy_busy_or_unknown_agent_refuses(lab, status):
    worker, state = lab
    state["agent"]["agent_status"] = status
    with pytest.raises(bootstrap.Refused):
        worker.run()
    assert not inputs(state)


@pytest.mark.parametrize("fault", ["terminal", "pid", "home", "cwd", "lock", "missing_pid", "unready", "other_agent"])
def test_ownership_uncertainty_never_sends_input(lab, fault):
    worker, state = lab
    if fault == "terminal":
        state["pane"]["terminal_id"] = "another-terminal"
    elif fault == "pid":
        state["ready"]["lock"]["pid"] = 99
    elif fault in ("home", "cwd"):
        state["identity"][fault] = "/another-project"
    elif fault == "lock":
        state["ready"]["lock"]["state"] = "unknown"
    elif fault == "missing_pid":
        state["ready"]["lock"].pop("pid")
    elif fault == "unready":
        state["agent"]["interactive_ready"] = False
    else:
        state["agent"]["agent"] = "codex"
    with pytest.raises(bootstrap.Refused):
        worker.run()
    assert not inputs(state)


def empty_shell(worker, state):
    worker.args.allow_start = True
    state["agent"] = None
    state["ready"]["lock"] = {"state": "free", "pid": None, "live_harness": False}
    state["info"]["foreground_processes"] = [{"pid": 10, "name": "zsh"}]


def test_cold_start_uses_native_launch_and_local_startup_only_once(lab):
    worker, state = lab
    empty_shell(worker, state)
    assert worker.run()["started"] is True
    commands = inputs(state)
    assert len(commands) == 3
    assert commands[0][:3] == ("pane", "run", "w2:p1")
    assert "pkc-firstmate-visible --project test" in commands[0][-1]
    assert "XDG_STATE_HOME=" in commands[0][-1]
    assert "FIRSTMATE_SRC=" in commands[0][-1]
    assert commands[1][-1].startswith("!") and commands[1][-1].endswith("/bin/fm-session-start.sh")
    assert commands[2][-1] == "/fm-watch-arm-pi"
    state["calls"].clear()
    worker.run()
    assert not inputs(state)


@pytest.mark.parametrize("fault", ["occupied", "wrong_home", "uncertain_pid", "held", "unknown", "not_allowed", "live_stale_pid"])
def test_cold_start_refuses_unsafe_pane_or_lock(lab, fault):
    worker, state = lab
    empty_shell(worker, state)
    if fault == "occupied":
        state["info"]["foreground_processes"] = [{"pid": 30, "name": "npm"}]
    elif fault == "wrong_home":
        state["shell_identity"]["home"] = "/other-home"
    elif fault == "uncertain_pid":
        state["ready"]["lock"].update(state="stale", pid=None)
    elif fault in ("held", "unknown"):
        state["ready"]["lock"]["state"] = fault
    elif fault == "not_allowed":
        worker.args.allow_start = False
    else:
        state["ready"]["lock"].update(state="stale", pid=os.getpid())
    with pytest.raises(bootstrap.Refused):
        worker.run()
    assert not inputs(state)


def test_dead_stale_pid_requires_native_corroboration(lab, monkeypatch):
    worker, state = lab
    empty_shell(worker, state)
    state["ready"]["lock"].update(state="stale", pid=999999999)
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "lock: stale (pid 999999999 dead or not a harness)\n"))
    assert worker.run()["started"] is True


def test_timeout_after_possible_delivery_does_not_send_more_input(lab):
    worker, state = lab
    state["prompt_timeout"] = True
    with pytest.raises(bootstrap.Refused, match="delivery may have occurred"):
        worker.run()
    assert len(inputs(state)) == 1


def test_timeout_during_cold_initialization_preserves_new_pi(lab):
    worker, state = lab
    empty_shell(worker, state)
    state["prompt_timeout"] = True
    with pytest.raises(bootstrap.Refused, match="delivery may have occurred"):
        worker.run()
    state["calls"].clear()
    # The new Pi is present but its lock is still unconfirmed. A second
    # invocation cannot start another Pi or repeat the startup bash command.
    with pytest.raises(bootstrap.Refused, match="verified live primary lock"):
        worker.run()
    assert not inputs(state)


def test_ambiguous_pane_run_timeout_persists_guard_across_invocations(lab):
    worker, state = lab
    empty_shell(worker, state)
    state["launch_timeout"] = True
    with pytest.raises(bootstrap.Refused, match="launch may have occurred"):
        worker.run()
    state["calls"].clear()
    state["launch_timeout"] = False
    with pytest.raises(bootstrap.Refused, match="earlier launch may have been delivered"):
        worker.run()
    assert not inputs(state)


def test_new_launch_waits_for_unknown_detection_to_settle_without_input(lab, monkeypatch):
    worker, state = lab
    state["agent"]["agent_status"] = "unknown"

    def settle(_seconds):
        assert not inputs(state)
        state["agent"]["agent_status"] = "idle"

    monkeypatch.setattr(bootstrap.time, "sleep", settle)
    worker.await_pi()
    assert not inputs(state)


def test_pane_run_empty_success_is_dispatch_only(monkeypatch):
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, ""))
    assert bootstrap.command(["herdr"], {}, allow_empty=True) == {"result": {}}
    with pytest.raises(bootstrap.Refused, match="invalid JSON"):
        bootstrap.command(["herdr"], {})


@pytest.mark.parametrize("fault", ["missing", "wrong_pid", "wrong_hash"])
def test_unproven_extension_never_receives_slash_as_a_model_prompt(lab, fault):
    worker, state = lab
    marker = worker.home / "state/.pi-watch-extension-loaded"
    if fault == "missing":
        marker.unlink()
    elif fault == "wrong_pid":
        marker.write_text(marker.read_text().replace("\n20\n", "\n30\n"))
    else:
        marker.write_text(marker.read_text().replace("sha256:", "unknown:"))
    with pytest.raises((bootstrap.Refused, OSError)):
        worker.run()
    assert not inputs(state)


def test_owner_turn_change_before_repair_refuses(lab, monkeypatch):
    worker, state = lab
    original = worker.snapshot
    count = 0

    def snapshot():
        nonlocal count
        count += 1
        if count == 2:
            state["agent"]["agent_status"] = "working"
        return original()

    monkeypatch.setattr(worker, "snapshot", snapshot)
    with pytest.raises(bootstrap.Refused, match="changed before repair"):
        worker.run()
    assert not inputs(state)


def test_concurrent_first_requests_use_one_persistent_lock_inode(lab):
    worker, state = lab
    with bootstrap.exclusive(worker.home):
        with pytest.raises(bootstrap.Refused, match="already in progress"):
            worker.run()
    assert not inputs(state)
    assert worker.run()["ready"] is True


def test_native_transport_scopes_every_call_and_preserves_timeout_uncertainty(lab, monkeypatch):
    worker, _ = lab
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, json.dumps({"result": {"agents": []}}))

    monkeypatch.delattr(worker, "herdr")
    monkeypatch.setattr(bootstrap.subprocess, "run", run)
    worker.herdr("agent", "list")
    assert calls == [["herdr", "--session", "fm-lab-test", "agent", "list"]]

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 20)

    monkeypatch.setattr(bootstrap.subprocess, "run", timeout)
    with pytest.raises(bootstrap.Refused, match="delivery/start may have occurred"):
        worker.herdr("agent", "prompt", "w2:p1", "/fm-watch-arm-pi")
