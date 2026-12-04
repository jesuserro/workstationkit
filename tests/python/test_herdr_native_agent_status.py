"""Synthetic Cursor lifecycle and proven-own-PTY delivery contracts."""

import importlib.util
import io
import json
from pathlib import Path
import socket
import stat
import subprocess
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "config/windows/herdr-app/agent-processes/native_agent_status.py"
SPEC = importlib.util.spec_from_file_location("herdr_native_agent_status", SCRIPT)
assert SPEC and SPEC.loader
reporter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reporter)


def test_event_mapping_uses_only_cursor_lifecycle_evidence():
    assert reporter.event_state("sessionStart", {"hook_event_name": "sessionStart"}) == "idle"
    assert reporter.event_state("beforeSubmitPrompt", {}) == "working"
    assert reporter.event_state("stop", {"status": "completed"}) == "idle"
    assert reporter.event_state("stop", {"status": "aborted"}) == "idle"
    assert reporter.event_state("stop", {"status": "error"}) == "error"
    assert reporter.event_state("sessionEnd", {}) == "clear"
    assert reporter.event_state("stop", {"hook_event_name": "sessionStart"}) is None
    assert reporter.event_state("preToolUse", {}) is None
    assert reporter.event_state("stop", []) is None


def test_osc_encoding_is_fixed_ascii_without_hook_payload():
    assert reporter.encode_status("working") == b"\x1b]7501;state=working:app=cursor\x1b\\"
    assert reporter.encode_status("clear") == b"\x1b]7501;state=clear:app=cursor\x1b\\"
    with pytest.raises(ValueError):
        reporter.encode_status("unknown")
    with pytest.raises(ValueError):
        reporter.encode_status("working:msg=private")


def test_native_status_is_preserved_except_for_this_adapters_app():
    assert reporter.native_status_allows({"reported": False, "status": None})
    assert reporter.native_status_allows({"reported": True, "status": {"app": "cursor"}})
    assert not reporter.native_status_allows({"reported": True, "status": {"app": "cursor-agent"}})
    assert not reporter.native_status_allows({"reported": True, "status": {"app": "claude-code"}})
    assert not reporter.native_status_allows({"reported": True, "status": {"state": "working"}})


def test_process_tty_parses_comm_and_rejects_no_controlling_terminal(tmp_path):
    process = tmp_path / "123"
    process.mkdir()
    (process / "stat").write_text("123 (name with ) inside) S 1 2 3 34816 0 0 0\n")
    assert reporter.process_tty(123, tmp_path) == 34816
    (process / "stat").write_text("123 (fixture) S 1 2 3 0 0\n")
    assert reporter.process_tty(123, tmp_path) is None
    assert reporter.process_tty(True, tmp_path) is None
    assert reporter.process_tty(999, tmp_path) is None


def test_terminal_record_requires_existing_owned_unix_socket_and_exact_address(tmp_path):
    endpoint = tmp_path / "core.sock"
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(endpoint))
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps({
            "address": "t7", "state": "live", "pid": 123,
        }))

    environ = {"HC_TERMINAL_SOCKET": str(endpoint)}
    try:
        record = reporter.terminal_record("t7", environ, run)
        assert record["pid"] == 123
        assert calls[0][0][0] == ["hc", "get", "t7", "--json"]
        assert calls[0][1]["stdin"] is subprocess.DEVNULL
        assert calls[0][1]["check"] is False
        assert "shell" not in calls[0][1]
        assert reporter.terminal_record("t8", environ, run) is None
    finally:
        server.close()
        endpoint.unlink()
    assert reporter.terminal_record("t7", environ, run) is None
    assert reporter.terminal_record("t7", {"HC_TERMINAL_SOCKET": "relative"}, run) is None


def test_own_pty_accepts_only_matching_inherited_character_device(monkeypatch):
    monkeypatch.setattr(reporter.os, "isatty", lambda fd: fd == 2)
    monkeypatch.setattr(reporter.os, "fstat", lambda fd: SimpleNamespace(
        st_mode=stat.S_IFCHR, st_rdev=34816 if fd == 2 else 1,
    ))
    monkeypatch.setattr(reporter.os, "open", lambda *args: (_ for _ in ()).throw(AssertionError("unexpected open")))
    assert reporter.own_pty_fd(34816) == (2, False)


def test_own_pty_reopens_only_the_callers_controlling_terminal(monkeypatch):
    closed = []
    monkeypatch.setattr(reporter.os, "isatty", lambda fd: False)
    monkeypatch.setattr(reporter.os, "open", lambda path, flags: 9)
    monkeypatch.setattr(reporter.os, "fstat", lambda fd: SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=34816))
    monkeypatch.setattr(reporter.os, "close", closed.append)
    assert reporter.own_pty_fd(34816) == (9, True)
    assert closed == []

    monkeypatch.setattr(reporter.os, "fstat", lambda fd: SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=999))
    assert reporter.own_pty_fd(34816) == (None, False)
    assert closed == [9]


def test_own_pty_is_empty_for_detached_hook(monkeypatch):
    monkeypatch.setattr(reporter.os, "isatty", lambda fd: False)
    monkeypatch.setattr(reporter.os, "open", lambda *args: (_ for _ in ()).throw(OSError("no tty")))
    assert reporter.own_pty_fd(34816) == (None, False)


def test_delivery_writes_event_only_to_proven_pty(monkeypatch):
    writes = []
    env = {"HC_TERMINAL_ID": "t7", "HC_TERMINAL_SOCKET": "/fixture/core.sock"}
    monkeypatch.setattr(reporter, "terminal_record", lambda terminal, environ: {
        "address": terminal, "state": "live", "pid": 123, "reported": False, "status": None,
    })
    monkeypatch.setattr(reporter, "process_tty", lambda pid: 34816)
    monkeypatch.setattr(reporter, "own_pty_fd", lambda tty: (2, False))
    monkeypatch.setattr(reporter.select, "select", lambda read, write, error, timeout: ([], write, []))
    monkeypatch.setattr(reporter.os, "write", lambda fd, data: writes.append((fd, data)) or len(data))
    assert reporter.deliver("beforeSubmitPrompt", {"hook_event_name": "beforeSubmitPrompt"}, env)
    assert writes == [(2, reporter.encode_status("working"))]


def test_delivery_noops_without_identity_or_against_native_status(monkeypatch):
    env = {"HC_TERMINAL_ID": "t7", "HC_TERMINAL_SOCKET": "/fixture/core.sock"}
    monkeypatch.setattr(reporter, "terminal_record", lambda *args: (_ for _ in ()).throw(AssertionError("unexpected hc")))
    assert not reporter.deliver("stop", {}, {})
    monkeypatch.setattr(reporter, "terminal_record", lambda *args: {
        "address": "t7", "state": "live", "pid": 123,
        "reported": True, "status": {"app": "cursor-agent", "state": "working"},
    })
    monkeypatch.setattr(reporter, "own_pty_fd", lambda tty: (_ for _ in ()).throw(AssertionError("unexpected tty")))
    assert not reporter.deliver("stop", {}, env)


def test_delivery_never_guesses_for_mismatched_event_or_failed_write(monkeypatch):
    env = {"HC_TERMINAL_ID": "t7", "HC_TERMINAL_SOCKET": "/fixture/core.sock"}
    monkeypatch.setattr(reporter, "terminal_record", lambda *args: {
        "address": "t7", "state": "live", "pid": 123, "reported": False, "status": None,
    })
    monkeypatch.setattr(reporter, "process_tty", lambda pid: 34816)
    monkeypatch.setattr(reporter, "own_pty_fd", lambda tty: (2, False))
    monkeypatch.setattr(reporter.select, "select", lambda *args: ([], [2], []))
    monkeypatch.setattr(reporter.os, "write", lambda fd, data: len(data) - 1)
    assert not reporter.deliver("stop", {"hook_event_name": "sessionEnd"}, env)
    assert not reporter.deliver("stop", {}, env)


def test_hook_main_fails_open_without_echoing_private_payload(monkeypatch, capsys):
    class Input:
        buffer = io.BytesIO(b'{"prompt":"fixture-private-unterminated')

    monkeypatch.setattr(reporter.sys, "stdin", Input())
    assert reporter.main(["cursor", "beforeSubmitPrompt"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    class ForbiddenInput:
        @property
        def buffer(self):
            raise AssertionError("unsupported invocation must not read stdin")

    monkeypatch.setattr(reporter.sys, "stdin", ForbiddenInput())
    assert reporter.main(["codex", "stop"]) == 0
