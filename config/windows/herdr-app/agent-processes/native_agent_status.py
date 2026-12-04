#!/usr/bin/env python3
"""Deliver Cursor lifecycle status only to the hook's proven native WSL PTY.

Core 0.1.23 has no status-report RPC. This adapter deliberately does not open
another process's descriptors, attach to a console, or guess from process state.
A tty-less hook is a no-op; the supplemental Agents view remains its fallback.
"""

import json
import os
from pathlib import Path
import select
import stat
import subprocess
import sys

APP = "cursor"
EVENT_STATES = {
    "sessionStart": "idle",
    "beforeSubmitPrompt": "working",
    "stop": "idle",
    "sessionEnd": "clear",
}
MAX_PAYLOAD = 1024 * 1024
HC_TIMEOUT_SECONDS = 2


def encode_status(state):
    if state not in {"idle", "working", "clear", "error"}:
        raise ValueError("Unsupported status")
    return f"\x1b]7501;state={state}:app={APP}\x1b\\".encode("ascii")


def event_state(event, payload):
    if event not in EVENT_STATES or not isinstance(payload, dict):
        return None
    declared = payload.get("hook_event_name")
    if declared is not None and declared != event:
        return None
    if event == "stop" and payload.get("status") == "error":
        return "error"
    return EVENT_STATES[event]


def terminal_record(terminal_id, environ=None, runner=subprocess.run):
    # The inherited profile socket must already exist: never ask hc to discover
    # or start another Core/profile on behalf of a provider hook.
    environ = os.environ if environ is None else environ
    socket = environ.get("HC_TERMINAL_SOCKET", "")
    if not terminal_id or not socket or not os.path.isabs(socket):
        return None
    try:
        socket_stat = os.lstat(socket)
    except OSError:
        return None
    if not stat.S_ISSOCK(socket_stat.st_mode) or socket_stat.st_uid != os.getuid():
        return None
    try:
        result = runner(
            ["hc", "get", terminal_id, "--json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=HC_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        record = json.loads(result.stdout)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(record, dict) or record.get("address") != terminal_id or record.get("state") != "live":
        return None
    return record


def native_status_allows(record):
    # Our reports use app=cursor. A pre-existing cursor-agent report is treated
    # as native and preserved; reports from every other provider are preserved
    # as well. A future native report also named "cursor" is indistinguishable.
    status = record.get("status")
    if not record.get("reported") or status is None:
        return True
    return isinstance(status, dict) and status.get("app") == APP


def process_tty(pid, proc_root=Path("/proc")):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    directory = proc_root / str(pid)
    try:
        if directory.stat().st_uid != os.getuid():
            return None
        raw = (directory / "stat").read_text()
    except OSError:
        return None
    end = raw.rfind(")")
    if end < 0:
        return None
    fields = raw[end + 2 :].split()
    # After comm, fields[0] is field 3 (state); fields[4] is field 7 (tty_nr).
    if len(fields) < 5:
        return None
    try:
        tty = int(fields[4])
    except ValueError:
        return None
    return tty if tty > 0 else None


def own_pty_fd(expected_tty):
    """Return an inherited writable PTY fd or a newly opened controlling tty.

    A descriptor qualifies only when its device equals the controlling PTY of
    the root process for the exact HC_TERMINAL_ID. No /proc/PID/fd write occurs.
    """
    if not expected_tty:
        return None, False
    for fd in (1, 2):
        try:
            if os.isatty(fd) and stat.S_ISCHR(os.fstat(fd).st_mode) and os.fstat(fd).st_rdev == expected_tty:
                return fd, False
        except OSError:
            continue
    flags = os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    try:
        fd = os.open("/dev/tty", flags)
    except OSError:
        return None, False
    try:
        info = os.fstat(fd)
        if stat.S_ISCHR(info.st_mode) and info.st_rdev == expected_tty:
            return fd, True
    except OSError:
        pass
    os.close(fd)
    return None, False


def deliver(event, payload, environ=None):
    environ = os.environ if environ is None else environ
    terminal_id = environ.get("HC_TERMINAL_ID", "")
    state = event_state(event, payload)
    if state is None or not terminal_id or not environ.get("HC_TERMINAL_SOCKET"):
        return False
    record = terminal_record(terminal_id, environ)
    if record is None or not native_status_allows(record):
        return False
    expected_tty = process_tty(record.get("pid"))
    fd, close = own_pty_fd(expected_tty)
    if fd is None:
        return False
    sequence = encode_status(state)
    try:
        # Require a writable descriptor before the small fixed-size write.
        if not select.select([], [fd], [], 0.25)[1]:
            return False
        return os.write(fd, sequence) == len(sequence)
    except OSError:
        return False
    finally:
        if close:
            os.close(fd)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2 or argv[0] != "cursor" or argv[1] not in EVENT_STATES:
        return 0  # A reporting hook must never change the provider's decision.
    try:
        raw = sys.stdin.buffer.read(MAX_PAYLOAD + 1)
        if len(raw) > MAX_PAYLOAD:
            return 0
        payload = json.loads(raw or b"{}")
        deliver(argv[1], payload)
    except Exception:
        # Hook input may contain private prompts/model metadata. Never echo it
        # or a traceback; fail open and leave process-presence fallback in use.
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
