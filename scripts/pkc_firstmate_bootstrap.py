#!/usr/bin/env python3
"""Bounded first-job readiness in an explicitly identified, visible Herdr pane.

Herdr owns launch/input; FirstMate owns lock acquisition and watcher continuity.
No work body is injected. Follow success with pkc-firstmate-note and native receipts.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path


class Refused(RuntimeError):
    pass


@contextlib.contextmanager
def exclusive(home):
    # Never remove the inode: concurrent callers must contend on the same file.
    with (home / "state/.pkc-first-job-bootstrap.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refused("bootstrap already in progress; inspect readiness later") from error
        yield


def command(argv, env, timeout=20, allow_empty=False):
    try:
        result = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout)
        # Herdr 0.9.5 pane run acknowledges dispatch with exit 0 and no body.
        # Subsequent native identity/readiness checks remain mandatory.
        if allow_empty and result.returncode == 0 and not result.stdout.strip():
            return {"result": {}}
        payload = json.loads(result.stdout)
    except subprocess.TimeoutExpired as error:
        raise Refused("timeout; delivery/start may have occurred; inspect before retrying") from error
    except (OSError, ValueError) as error:
        raise Refused("native command unavailable or returned invalid JSON") from error
    if result.returncode or "error" in payload:
        code = (payload.get("error") or {}).get("code", "native_failure")
        raise Refused(f"native command refused: {code}; inspect before retrying")
    return payload


def process(pid):
    """Read only ownership fields, never expose arbitrary environment/arguments."""
    try:
        root = Path("/proc") / str(int(pid))
        stat = (root / "stat").read_text().rsplit(")", 1)[1].split()
        env = dict(item.split(b"=", 1) for item in (root / "environ").read_bytes().split(b"\0") if b"=" in item)
        return {
            "pid": int(pid), "start": stat[19], "state": stat[0],
            "home": os.fsdecode(env.get(b"FM_HOME", b"")),
            "cwd": str((root / "cwd").resolve(strict=True)),
            "overrides": any(env.get(key.encode()) for key in ("FM_STATE_OVERRIDE", "FM_ROOT_OVERRIDE", "FM_CONFIG_OVERRIDE", "FM_DATA_OVERRIDE")),
        }
    except (OSError, ValueError, IndexError) as error:
        raise Refused("process ownership uncertain") from error


class Bootstrap:
    def __init__(self, args):
        self.args = args
        self.home = Path(args.home).resolve(strict=True)
        self.source = Path(args.source).resolve(strict=True)
        self.env = {**os.environ, "FM_HOME": str(self.home), "FM_BACKEND": "herdr"}
        self.inbox = str(self.source / "bin/fm-inbox.sh")

    def herdr(self, *args):
        return command(["herdr", "--session", self.args.session, *args], self.env, allow_empty=args[:2] == ("pane", "run"))["result"]

    def ready(self):
        return command([self.inbox, "ready"], self.env)

    def snapshot(self):
        pane = self.herdr("pane", "get", self.args.pane)["pane"]
        if pane.get("terminal_id") != self.args.terminal or pane.get("pane_id") != self.args.pane:
            raise Refused("pane/terminal identity changed")
        info = self.herdr("pane", "process-info", "--pane", self.args.pane)["process_info"]
        agents = self.herdr("agent", "list")["agents"]
        matches = [a for a in agents if a.get("pane_id") == self.args.pane]
        if len(matches) > 1 or info.get("pane_id") != self.args.pane:
            raise Refused("ambiguous pane ownership")
        return pane, info, matches[0] if matches else None

    def owner(self, pane, info, agent, ready):
        lock = ready.get("lock") or {}
        if lock.get("state") != "held" or lock.get("live_harness") is not True:
            raise Refused("existing agent lacks a verified live primary lock")
        pid = lock.get("pid")
        if not agent or agent.get("agent") != "pi" or agent.get("terminal_id") != pane["terminal_id"]:
            raise Refused("primary is not the expected Pi in this terminal")
        # Native pane-run discovery omits interactive_ready on Herdr 0.9.5.
        # Explicit false/unknown still refuses; status + process/lock evidence
        # below are required when that optional field is absent.
        # Herdr "done" is a completed turn; native readiness still decides health.
        if agent.get("agent_status") not in ("idle", "working", "done") or ("interactive_ready" in agent and agent["interactive_ready"] is not True):
            raise Refused("blocked/unknown/unready agent; preserve its owner")
        if not any(str(p.get("pid")) == str(pid) and p.get("name") == "pi" for p in info.get("foreground_processes", [])):
            raise Refused("lock PID is not this pane's foreground Pi")
        identity = process(pid)
        if identity["state"] == "Z" or identity.get("overrides") or identity["home"] != str(self.home) or identity["cwd"] != str(self.source):
            raise Refused("wrong home/cwd or dead primary")
        identity.pop("state")
        return identity

    def await_owner(self):
        deadline = time.monotonic() + self.args.wait_seconds
        while True:
            ready = self.ready()
            if (ready.get("lock") or {}).get("state") == "held":
                return ready
            if time.monotonic() >= deadline:
                raise Refused("startup ownership not confirmed; preserve possible live Pi, do not relaunch")
            time.sleep(0.25)

    def launch_record(self, phase=None):
        path = self.home / "state/.pkc-first-job-bootstrap-attempt.json"
        if phase is None:
            if path.exists() and json.loads(path.read_text()).get("phase") != "complete":
                raise Refused("earlier launch may have been delivered; reconcile it before another cold start")
            return
        # Persist before dispatch. An interrupted/corrupt write also refuses a
        # later cold start. This is a delivery guard, never a task queue.
        with path.open("w") as record:
            json.dump({"phase": phase, "pane": self.args.pane, "terminal": self.args.terminal}, record)
            record.flush()
            os.fsync(record.fileno())

    def await_pi(self):
        deadline = time.monotonic() + self.args.wait_seconds
        while True:
            pane, info, agent = self.snapshot()
            if agent:
                foreground = info.get("foreground_processes") or []
                if agent.get("agent") != "pi" or agent.get("agent_status") not in ("idle", "unknown") or agent.get("terminal_id") != pane["terminal_id"]:
                    raise Refused("started agent identity unconfirmed; preserve possible live Pi")
                if agent.get("agent_status") == "idle" and ("interactive_ready" not in agent or agent["interactive_ready"] is True):
                    if len(foreground) != 1 or foreground[0].get("name") != "pi":
                        raise Refused("started Pi foreground ownership uncertain")
                    identity = process(foreground[0]["pid"])
                    if identity["state"] == "Z" or identity.get("overrides") or identity["home"] != str(self.home) or identity["cwd"] != str(self.source):
                        raise Refused("started Pi has wrong home/cwd; no startup input sent")
                    return
            if time.monotonic() >= deadline:
                raise Refused("launch delivery possible but Pi unconfirmed; do not repeat pane run")
            time.sleep(0.25)

    def extension(self, pid):
        marker = (self.home / "state/.pi-watch-extension-loaded").read_text().splitlines()
        expected = "sha256:" + hashlib.sha256((self.source / ".pi/extensions/fm-primary-pi-watch.ts").read_bytes()).hexdigest()
        if len(marker) != 3 or marker[0] != expected or marker[1] != str(pid) or not marker[2].endswith(" phase=active"):
            raise Refused("matching active native Pi extension not proven; no slash input sent")

    def run(self):
        with exclusive(self.home):
            ready = self.ready()
            pane, info, agent = self.snapshot()
            started = False
            if agent is None:
                if not self.args.allow_start:
                    raise Refused("no existing primary; cold start requires --allow-start")
                lock = ready.get("lock") or {}
                state = lock.get("state")
                if state not in ("free", "stale") or lock.get("live_harness") is not False:
                    raise Refused("missing/dead owner not proven; refusing duplicate")
                if state == "free" and lock.get("pid") is not None:
                    raise Refused("free lock contains an unexpected PID")
                if state == "stale":
                    pid = lock.get("pid")
                    if not str(pid).isdigit() or int(pid) <= 0 or Path(f"/proc/{pid}").exists():
                        raise Refused("stale PID is live or uncertain")
                    try:
                        os.kill(int(pid), 0)
                    except ProcessLookupError:
                        pass
                    except OSError as error:
                        raise Refused("stale PID liveness uncertain") from error
                    else:
                        raise Refused("stale PID still exists")
                    status = subprocess.run([str(self.source / "bin/fm-lock.sh"), "status"], env=self.env, capture_output=True, text=True, timeout=10)
                    if status.returncode or not (status.stdout.strip() == "lock: free" or status.stdout.strip().startswith("lock: stale (")):
                        raise Refused("native lock status does not corroborate reclaim")
                shell = info.get("shell_pid")
                foreground = info.get("foreground_processes") or []
                if len(foreground) != 1 or foreground[0].get("pid") != shell or foreground[0].get("name") not in ("bash", "zsh", "fish"):
                    raise Refused("pane is occupied or shell readiness is uncertain")
                identity = process(shell)
                if identity["state"] == "Z" or identity.get("overrides") or identity["home"] not in ("", str(self.home.parent), str(self.home)) or identity["cwd"] != str(Path(self.args.project_cwd).resolve(strict=True)):
                    raise Refused("wrong project shell/home; refusing launch into another owner")
                if self.home.name != self.args.project or self.home.parent.name != "firstmate":
                    raise Refused("home must match …/firstmate/<project> for the existing scoped launcher")
                self.launch_record()
                # The existing launcher owns scoped FM_HOME, source cwd and
                # duplicate-primary refusal. The ordinary shell needs no setup.
                launch = shlex.join(["env", "XDG_STATE_HOME=" + str(self.home.parent.parent), "FIRSTMATE_SRC=" + str(self.source), str(Path(self.args.launcher).resolve(strict=True)), "--project", self.args.project])
                self.launch_record("possible")
                self.herdr("pane", "run", self.args.pane, launch)
                self.await_pi()
                self.herdr("agent", "prompt", self.args.pane, "!" + shlex.quote(str(self.source / "bin/fm-session-start.sh")))
                ready = self.await_owner()
                pane, info, agent = self.snapshot()
                started = True
            identity = self.owner(pane, info, agent, ready)
            if ready.get("can_receive") is not True:
                if agent["agent_status"] != "idle":
                    raise Refused("owner is not idle and consumer is unhealthy; do not inject input")
                # Re-read immediately before any input; preserve the same process.
                current_pane, current_info, current_agent = self.snapshot()
                if self.owner(current_pane, current_info, current_agent, self.ready()) != identity or current_agent["agent_status"] != "idle":
                    raise Refused("owner changed before repair")
                self.extension(identity["pid"])
                self.herdr("agent", "prompt", self.args.pane, "/fm-watch-arm-pi")
                deadline = time.monotonic() + self.args.wait_seconds
                while True:
                    ready = self.ready()
                    current_pane, current_info, current_agent = self.snapshot()
                    if self.owner(current_pane, current_info, current_agent, ready) != identity:
                        raise Refused("owner changed during repair")
                    if ready.get("can_receive") is True:
                        break
                    if time.monotonic() >= deadline:
                        raise Refused("repair delivery possible but readiness unconfirmed; no work submitted")
                    time.sleep(0.25)
            if started:
                self.launch_record("complete")
            return {"schema": "pkc-firstmate-bootstrap.v1", "ready": True, "started": started,
                    "work_submitted": False, "execution_confirmed": False,
                    "next": "pkc-firstmate-note --request-id <stable-id>; inspect native receipts"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, help="Exact existing project-scoped FM_HOME")
    parser.add_argument("--source", default=os.environ.get("FIRSTMATE_SRC", str(Path.home() / ".local/share/firstmate-src")))
    parser.add_argument("--session", required=True)
    parser.add_argument("--pane", required=True)
    parser.add_argument("--terminal", required=True)
    parser.add_argument("--confirm-visible", action="store_true", required=True, help="Operator attests this is the existing visible pane")
    parser.add_argument("--allow-start", action="store_true", help="Permit native Pi start in a verified empty shell")
    parser.add_argument("--project", help="Scoped project ID (required for --allow-start)")
    parser.add_argument("--project-cwd", help="Expected ordinary project shell cwd (required for --allow-start)")
    parser.add_argument("--launcher", default=shutil.which("pkc-firstmate-visible"), help="Existing scoped visible launcher; defaults to PATH")
    parser.add_argument("--wait-seconds", type=int, default=30, choices=range(1, 121), metavar="1..120")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.session) or not args.pane or not args.terminal:
            raise Refused("explicit session/pane/terminal identity required")
        if any(os.environ.get(key) for key in ("FM_STATE_OVERRIDE", "FM_ROOT_OVERRIDE", "FM_CONFIG_OVERRIDE", "FM_DATA_OVERRIDE")):
            raise Refused("FM path overrides defeat scoped ownership")
        if not Path(args.home).is_absolute() or not (Path(args.home) / "state").is_dir() or (Path(args.home) / "state").is_symlink():
            raise Refused("explicit existing home/state required")
        if not (Path(args.source) / ".git").exists():
            raise Refused("verified FirstMate source checkout required")
        if args.allow_start and (not args.project or ".." in args.project or not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?", args.project) or not args.project_cwd or not Path(args.project_cwd).is_absolute() or not args.launcher):
            raise Refused("cold start requires project ID, absolute project cwd and existing scoped launcher")
        result = Bootstrap(args).run()
    except (Refused, OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        print(json.dumps({"ready": False, "work_submitted": False, "error": str(error)}))
        return 3
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
