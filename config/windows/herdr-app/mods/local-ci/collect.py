#!/usr/bin/env python3
"""Read-only Local CI collector for the Herdr Capacity panel and the Windows notifier.

It runs on the WSL Core that owns the worktrees and the DevXKit evidence. For every
registered Git worktree it calls ``devxkit ci observe --limit 10`` (DevXKit observation
schema v1 or v2, the canonical contract) as the same user, normalizes the allowlisted
fields and derives display states without inventing success. It never runs CI, reads
receipts or logs directly, or writes to a worktree. It persists only its own private
preferences, remembered roots (plus the DevXKit repository inventory, read-only), a short-lived snapshot cache and the notification dedup
state under XDG directories (mode 0600/0700). Output carries no commands, logs,
environments or absolute paths. Standard library only.

Commands (one JSON document on stdout)::

    snapshot [--root PATH]...      cached read-only view for the panel
    notify [--dry-run]             evaluate transitions, claim new events once
    prefs show|set K=V...|mute P|unmute P
    roots list|add PATH|remove PATH
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

COLLECTOR_VERSION = 1
SNAPSHOT_SCHEMA = 1
NOTIFY_SCHEMA = 1
HISTORY_LIMIT = 10
OBSERVE_TIMEOUT = 25.0
MAX_OBSERVE_BYTES = 8 * 1024 * 1024
MAX_WORKERS = 4
MAX_ROOTS = 100
MAX_WORKTREES = 200
MAX_STEPS = 300
SNAPSHOT_TTL = 6.0
IDLE_REVALIDATE = 30.0
IDLE_REVALIDATE_HINTED = 180.0
STALE_AFTER = 90.0
MAX_EVENT_AGE = 600.0
FRESH_NEW_WORKTREE = 120.0
MAX_EVENTS_PER_POLL = 5
STATE_RETENTION = 30 * 86400.0
MAX_RUNS_PER_WORKTREE = 200
LOCK_TIMEOUT = 15.0
# A checkout whose observation timed out is shown as UNKNOWN and retried only after this
# delay, so one slow checkout does not make every refresh (and the lock) last OBSERVE_TIMEOUT.
TIMEOUT_RETRY = 60.0
# The panel waits briefly for a refresh owned by another caller, then shows the last snapshot
# if it is still within STALE_AFTER (older evidence stays UNKNOWN).
READER_LOCK_WAIT = 2.0

STATUSES = (
    "IDLE", "RUNNING", "WAITING", "PASS", "FAIL", "CANCELLED", "TIMEOUT",
    "INTERRUPTED", "HOLD", "UNKNOWN",
)
CATEGORIES = ("start", "pass", "fail", "timeout", "cancelled", "interrupted", "hold", "unknown")
MODES = ("full", "selective", "composite")
LEVELS = {
    "start": "info", "pass": "success", "fail": "error", "timeout": "error",
    "cancelled": "warning", "interrupted": "warning", "hold": "error", "unknown": "warning",
}
PRIORITY = {
    "HOLD": 0, "RUNNING": 1, "WAITING": 2, "INTERRUPTED": 3, "FAIL": 4, "TIMEOUT": 4,
    "UNKNOWN": 5, "CANCELLED": 6, "PASS": 7, "IDLE": 8,
}

RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}-[0-9a-f]{6}")
HEAD = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
STEP_UID = re.compile(r"[0-9a-f]{64}:[1-9][0-9]{0,3}")
IDENT = re.compile(r"[a-z][a-z0-9_-]{0,63}")
WORKTREE_ID = re.compile(r"[0-9a-f]{16}")
PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,127}")
BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9/._-]{0,254}")
ISSUE_BRANCH = re.compile(
    r"(?:feature|feat|fix|bugfix|hotfix|chore|docs|refactor|test|issue)/(?:issue[-_]?)?([1-9][0-9]{0,5})(?:[-_/]|$)"
)
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


class CollectorError(Exception):
    """A bounded, secret-free failure code."""


class ObservationError(CollectorError):
    pass


# ---------------------------------------------------------------- normalization


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return round(float(value), 3)


def _text(pattern, value):
    if isinstance(value, str) and pattern.fullmatch(value):
        return value
    return None


def _enum(value, allowed):
    return value if isinstance(value, str) and value in allowed else "unknown"


def _epoch(value):
    if not isinstance(value, str) or not value.endswith("Z") or len(value) > 40:
        return None
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00").timestamp()
    except ValueError:
        return None


def _idents(value, cap=64):
    if not isinstance(value, list):
        return None
    return [item for item in value[:cap] if _text(IDENT, item)]


def clean(value, limit=120):
    text = CONTROL.sub(" ", str(value)).strip()
    return text[:limit]


def _limits(value):
    if not isinstance(value, dict):
        return None
    maximum = value.get("max_parallel")
    if isinstance(maximum, bool) or not isinstance(maximum, int) or not 1 <= maximum <= 1000:
        return None

    def caps(raw):
        out = {}
        if isinstance(raw, dict):
            for key, cap in list(raw.items())[:64]:
                if _text(IDENT, key) and isinstance(cap, int) and not isinstance(cap, bool) and 1 <= cap <= 1000:
                    out[key] = cap
        return out

    return {"max_parallel": maximum, "groups": caps(value.get("groups")), "resources": caps(value.get("resources"))}


STEP_STATES = (
    "running", "pass", "fail", "timeout", "drift", "not_run", "skipped", "reused",
    "cancelled", "interrupted",
)


def parse_step(row):
    if not isinstance(row, dict):
        return None
    index = row.get("index")
    if isinstance(index, bool) or not isinstance(index, int) or not 1 <= index <= 1000:
        return None
    wait = row.get("wait_reason")
    exit_code = row.get("exit_code")
    return {
        "index": index,
        "step_id": _text(IDENT, row.get("step_id")),
        "state": _enum(row.get("state"), STEP_STATES),
        "process_state": _enum(row.get("process_state"), ("live", "stale")),
        "phase": row.get("phase") if row.get("phase") in ("launching", "launched", "stopping") else None,
        "started": _epoch(row.get("started_at")),
        "finished": _epoch(row.get("finished_at")),
        "elapsed": _number(row.get("elapsed_seconds")),
        "executed": _number(row.get("executed_seconds")),
        "reused": _number(row.get("reused_seconds")),
        "reused_from": _text(RUN_ID, row.get("source_run_id")),
        "dependency_wait": _number(row.get("dependency_wait_seconds")),
        "resource_wait": _number(row.get("resource_wait_seconds")),
        "slot_wait": _number(row.get("slot_wait_seconds")),
        "wait_reason": wait if wait in ("dependency", "resource", "slot") else None,
        "needs": _idents(row.get("needs")),
        "group": _text(IDENT, row.get("group")),
        "resources": _idents(row.get("resources")),
        "exit_code": exit_code if isinstance(exit_code, int) and not isinstance(exit_code, bool)
        and -255 <= exit_code <= 255 else None,
    }


def gate_counts(steps, live):
    counts = {"total": len(steps), "passed": 0, "failed": 0, "running": 0, "waiting": 0,
              "skipped": 0, "not_run": 0, "other": 0}
    for step in steps:
        state = step["state"]
        if state in ("pass", "reused"):
            counts["passed"] += 1
        elif state in ("fail", "timeout", "drift"):
            counts["failed"] += 1
        elif state == "running":
            counts["running"] += 1
        elif state == "not_run":
            counts["waiting" if live and step["wait_reason"] else "not_run"] += 1
        elif state == "skipped":
            counts["skipped"] += 1
        else:
            counts["other"] += 1
    return counts


RESULTS = ("incomplete", "pass", "fail", "timeout", "drift", "covered", "cancelled")
RESULT_STATUS = {
    "pass": "PASS", "covered": "PASS", "fail": "FAIL", "drift": "FAIL",
    "timeout": "TIMEOUT", "cancelled": "CANCELLED",
}


def run_status(run):
    """Display state of one run; never PASS without a complete pass/covered result."""
    if run["cleanup"] == "unknown":
        return "HOLD"
    state = run["state"]
    if state == "interrupted":
        return "INTERRUPTED"
    if state == "live":
        steps = run["steps"]
        if any(step["state"] == "running" for step in steps):
            return "RUNNING"
        if any(step["state"] == "not_run" and step["wait_reason"] for step in steps):
            return "WAITING"
        return "RUNNING"
    if state == "complete":
        if any(step["process_state"] == "live" for step in run["steps"]):
            return "UNKNOWN"  # a verified live child contradicts a finished run
        return RESULT_STATUS.get(run["result"], "UNKNOWN")
    return "UNKNOWN"


def parse_run(row, version):
    if not isinstance(row, dict):
        return None
    run_id = _text(RUN_ID, row.get("run_id"))
    head = _text(HEAD, row.get("head"))
    started = _epoch(row.get("started_at"))
    if not run_id or not head or started is None:
        return None
    raw_steps = row.get("steps") if isinstance(row.get("steps"), list) else []
    steps = [step for step in (parse_step(item) for item in raw_steps[:1000]) if step]
    state = _enum(row.get("state"), ("live", "interrupted", "complete"))
    run = {
        "run_id": run_id,
        "head": head[:12],
        "matches_head": row.get("matches_current_head") is True,
        "mode": _enum(row.get("mode"), MODES),
        "execution": _enum(row.get("execution"), ("sequential", "parallel")) if version == 2 else "unknown",
        "state": state,
        "result": _enum(row.get("result"), RESULTS),
        "started": started,
        "finished": _epoch(row.get("finished_at")),
        "wall": _number(row.get("wall_seconds")),
        "elapsed": _number(row.get("elapsed_seconds")),
        "executed": _number(row.get("executed_step_seconds")),
        "reused": _number(row.get("reused_step_seconds")),
        "dag_estimate": _number(row.get("dag_critical_path_seconds")),
        "observed_critical_path": _number(row.get("observed_critical_path_seconds")),
        "cleanup": row.get("cleanup") if version == 2 and row.get("cleanup") in ("verified", "unknown") else None,
        "limits": _limits(row.get("limits")) if version == 2 else None,
        "project": _text(PROJECT, row.get("project")),
        "branch": _text(BRANCH, row.get("branch")),
        "agent": None,
        "steps": steps,
    }
    live_child = any(step["process_state"] == "live" for step in steps)
    run["live_child"] = live_child
    run["counts"] = gate_counts(steps, state == "live")
    run["stopping"] = any(step["phase"] == "stopping" for step in steps)
    run["status"] = run_status(run)
    return run


def parse_observation(document):
    """Validate the DevXKit observation envelope (v1 or v2) and normalize it."""
    if not isinstance(document, dict) or document.get("kind") != "local_ci_observation" \
            or document.get("scope") != "local":
        raise ObservationError("invalid_document")
    version = document.get("schema_version")
    if isinstance(version, bool) or version not in (1, 2):
        raise ObservationError("unsupported_schema")
    head = _text(HEAD, document.get("current_head"))
    if head is None:
        raise ObservationError("invalid_document")
    problems = {}
    if isinstance(document.get("problems"), dict):
        for key, count in list(document["problems"].items())[:16]:
            if isinstance(count, int) and not isinstance(count, bool) and count > 0 and isinstance(key, str):
                problems[clean(key, 48)] = min(count, 1_000_000)

    def runs(rows, cap):
        out = []
        for item in (rows if isinstance(rows, list) else [])[:cap]:
            run = parse_run(item, version)
            if run:
                out.append(run)
            else:
                problems["invalid_run"] = problems.get("invalid_run", 0) + 1
        return out

    history = runs(document.get("history"), 100)
    active = runs(document.get("active"), 200)
    current = parse_run(document.get("current"), version) if document.get("current") is not None else None
    return {
        "schema_version": version,
        "head": head[:12],
        "worktree_id": _text(WORKTREE_ID, document.get("worktree_id")),
        "current": current,
        "active": active,
        "history": history,
        "history_truncated": document.get("history_truncated") is True,
        "scan_truncated": document.get("scan_truncated") is True,
        "problems": problems,
    }


def issue_from_branch(branch):
    """Issue number guessed from a conventional branch name; never proof of attribution."""
    match = ISSUE_BRANCH.match(branch or "")
    return {"number": int(match.group(1)), "source": "branch"} if match else None


def full_gate(run):
    return bool(run and run["mode"] == "full" and run["result"] == "pass"
                and run["state"] == "complete" and run["matches_head"] and run["cleanup"] != "unknown")


def headline(observation):
    """Worktree state: HOLD > active runs > a current-revision result; otherwise IDLE."""
    active, current = observation["active"], observation["current"]
    for run in (*active, current):
        if run and run["status"] == "HOLD":
            return run["status"], run, []
    if active:
        run = min(active, key=lambda item: PRIORITY.get(item["status"], 9))
        return run["status"], run, []
    if current is None:
        return "IDLE", None, []
    if current["matches_head"]:
        return current["status"], current, []
    return "IDLE", current, ["other_revision"]


def display_label(status, run):
    """The token shown to people. Selective and composite evidence is qualified."""
    if run is None or status not in ("PASS",):
        return status
    if run["mode"] == "selective":
        return "PASS selective"
    if run["mode"] == "composite":
        return "COVERED" if run["result"] == "covered" else "PASS composite"
    return status


def lean(run, include_steps):
    """Run row for the panel: no receipt or log references, bounded steps."""
    row = {key: value for key, value in run.items() if key != "steps"}
    row["full_gate"] = full_gate(run)
    row["label"] = display_label(run["status"], run)
    if include_steps:
        row["steps"] = run["steps"][:MAX_STEPS]
        row["steps_truncated"] = len(run["steps"]) > MAX_STEPS
    return row


def build_worktree(discovered, observation, now, reason=None, observed_at=None):
    """Panel entry for one worktree; ``observation`` is None when evidence is unavailable."""
    base = {
        "project": clean(discovered["project"], 64) or "unknown",
        "branch": discovered["branch"],
        "head": (discovered["head"] or "")[:12] or None,
        "label": clean(discovered["label"], 64),
        "observed_at": observed_at if observed_at is not None else now,
    }
    if observation is None:
        return {**base, "id": "wt-" + hashlib.sha256(discovered["path"].encode()).hexdigest()[:12],
                "status": "UNKNOWN", "label_status": "UNKNOWN", "unavailable": reason or "unavailable",
                "issue": issue_from_branch(base["branch"]), "agent": None, "schema_version": None,
                "reasons": [], "runs": {"active": [], "current": None, "history": []},
                "headline_run": None, "problems": {}}
    status, run, reasons = headline(observation)
    current = observation["current"]
    project = (current or {}).get("project") or base["project"]
    branch = (current or {}).get("branch") or base["branch"]
    if run and run.get("project"):
        project = run["project"]
    ident = observation["worktree_id"] or "wt-" + hashlib.sha256(discovered["path"].encode()).hexdigest()[:12]
    return {
        **base,
        "id": ident,
        "project": project,
        "branch": branch,
        "head": observation["head"],
        "status": status,
        "label_status": display_label(status, run),
        "unavailable": None,
        "issue": issue_from_branch(branch),
        "agent": None,
        "schema_version": observation["schema_version"],
        "reasons": reasons + (["scan_truncated"] if observation["scan_truncated"] else []),
        "headline_run": run["run_id"] if run else None,
        "runs": {
            "active": [lean(item, True) for item in observation["active"]],
            "current": lean(current, True) if current else None,
            "history": [lean(item, False) for item in observation["history"][:HISTORY_LIMIT]],
        },
        "history_truncated": observation["history_truncated"],
        "problems": observation["problems"],
    }


# ---------------------------------------------------------------- storage


def _private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = os.lstat(path)
    if not path.is_dir() or path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise CollectorError("unsafe_state_directory")


def _atomic_write(path, data):
    handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, prefix=".tmp-")
    temp = Path(handle.name)
    try:
        with handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _read_json(path, limit=4 * 1024 * 1024):
    try:
        info = os.lstat(path)
        if info.st_size > limit or not path.is_file() or path.is_symlink() or info.st_uid != os.getuid():
            return None
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def _dump(value):
    return (json.dumps(value, indent=1, sort_keys=True, allow_nan=False) + "\n").encode()


DEFAULT_PREFERENCES = {
    "version": 1,
    "enabled": True,
    "sound": False,
    "categories": {name: name != "unknown" for name in CATEGORIES},
    "modes": {name: True for name in MODES},
    "muted_projects": [],
}


def normalize_preferences(raw):
    prefs = json.loads(json.dumps(DEFAULT_PREFERENCES))
    if not isinstance(raw, dict):
        return prefs
    for key in ("enabled", "sound"):
        if isinstance(raw.get(key), bool):
            prefs[key] = raw[key]
    for key, names in (("categories", CATEGORIES), ("modes", MODES)):
        if isinstance(raw.get(key), dict):
            for name in names:
                if isinstance(raw[key].get(name), bool):
                    prefs[key][name] = raw[key][name]
    muted = raw.get("muted_projects")
    if isinstance(muted, list):
        prefs["muted_projects"] = sorted({item for item in muted[:100] if _text(PROJECT, item)})
    return prefs


# ---------------------------------------------------------------- process access


def _search_path(extra=()):
    home = Path.home()
    parts = [*os.environ.get("PATH", "").split(os.pathsep), str(home / ".local/bin"),
             str(home / ".nix-profile/bin"), "/usr/local/bin", "/usr/bin", *extra]
    return os.pathsep.join(dict.fromkeys(part for part in parts if part))


def find_tool(name, override_env=None):
    override = os.environ.get(override_env) if override_env else None
    if override and os.path.isabs(override) and os.access(override, os.X_OK):
        return override
    return shutil.which(name, path=_search_path())


def run_tool(argv, cwd, timeout, limit=MAX_OBSERVE_BYTES):
    """Run a read-only tool; return (returncode, stdout) or raise CollectorError(code)."""
    environment = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "NO_COLOR": "1", "PATH": _search_path()}
    try:
        completed = subprocess.run(
            argv, cwd=cwd, env=environment, capture_output=True, timeout=timeout, check=False,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as error:
        raise CollectorError("timeout") from error
    except OSError as error:
        raise CollectorError("exec_failed") from error
    if len(completed.stdout) > limit:
        raise CollectorError("output_too_large")
    return completed.returncode, completed.stdout


def worktree_paths(git, root):
    """Registered worktrees of the repository containing ``root`` (read-only)."""
    code, out = run_tool([git, "-C", root, "worktree", "list", "--porcelain"], None, 15.0, 1024 * 1024)
    if code != 0:
        raise CollectorError("not_a_repository")
    found, current = [], None
    for raw in out.decode("utf-8", "replace").splitlines():
        key, _, value = raw.partition(" ")
        if key == "worktree":
            current = {"path": value, "head": None, "branch": None, "bare": False, "prunable": False}
            found.append(current)
        elif current is not None:
            if key == "HEAD":
                current["head"] = value
            elif key == "branch":
                current["branch"] = value.removeprefix("refs/heads/")
            elif key == "bare":
                current["bare"] = True
            elif key == "prunable":
                current["prunable"] = True
    return found


def has_ci_contract(root):
    """Cheap discovery hint for inferred roots. DevXKit validates the actual contract."""
    try:
        import tomllib

        contract = Path(root) / ".project.toml"
        if not contract.is_file():
            return False
        with contract.open("rb") as stream:
            data = stream.read(256 * 1024 + 1)
        if len(data) > 256 * 1024:
            return False
        document = tomllib.loads(data.decode())
        commands = document["devxkit"]["agent"]["validation"]["commands"]
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        return False
    return isinstance(commands, list) and bool(commands) and all(
        isinstance(command, str) and command.strip() for command in commands
    )


# ---------------------------------------------------------------- monitor


class Monitor:
    def __init__(self, config_dir, state_dir, *, clock=time.time, devxkit=None, git=None, inventory=None):
        self.inventory = Path(inventory) if inventory else None
        self.config_dir = Path(config_dir)
        self.state_dir = Path(state_dir)
        self.clock = clock
        self._devxkit = devxkit
        self._git = git

    # -- configuration and registry

    @property
    def devxkit(self):
        return self._devxkit or find_tool("devxkit", "WSK_DEVXKIT")

    @property
    def git(self):
        return self._git or find_tool("git", "WSK_GIT")

    def config(self):
        raw = _read_json(self.config_dir / "config.json") or {}
        roots = []
        for item in raw.get("roots", []) if isinstance(raw.get("roots"), list) else []:
            entry = {"path": item, "evidence_dir": None} if isinstance(item, str) else item
            if isinstance(entry, dict) and isinstance(entry.get("path"), str) and os.path.isabs(entry["path"]):
                evidence = entry.get("evidence_dir")
                roots.append({"path": entry["path"],
                              "evidence_dir": evidence if isinstance(evidence, str) and os.path.isabs(evidence) else None})
        evidence = raw.get("evidence_dir")
        return {"roots": roots[:MAX_ROOTS],
                "evidence_dir": evidence if isinstance(evidence, str) and os.path.isabs(evidence) else None}

    def save_config(self, config):
        _private_dir(self.config_dir)
        _atomic_write(self.config_dir / "config.json", _dump(config))

    def preferences(self):
        return normalize_preferences(_read_json(self.config_dir / "preferences.json"))

    def save_preferences(self, prefs):
        _private_dir(self.config_dir)
        _atomic_write(self.config_dir / "preferences.json", _dump(normalize_preferences(prefs)))

    def known_roots(self):
        raw = _read_json(self.state_dir / "known-roots.json") or {}
        now = self.clock()
        out = {}
        for path, seen in (raw.get("roots") or {}).items() if isinstance(raw.get("roots"), dict) else []:
            if isinstance(path, str) and isinstance(seen, (int, float)) and now - seen < STATE_RETENTION \
                    and os.path.isabs(path) and os.path.isdir(path):
                out[path] = seen
        return out

    def remember_roots(self, paths):
        known = self.known_roots()
        for path in paths:
            known[path] = self.clock()
        newest = dict(sorted(known.items(), key=lambda item: -item[1])[:MAX_ROOTS])
        _atomic_write(self.state_dir / "known-roots.json", _dump({"version": 1, "roots": newest}))

    # -- discovery and observation

    def inventory_roots(self, problems):
        """Repositories listed in the DevXKit inventory (``repos.toml``), read-only."""
        if self.inventory is None or not self.inventory.is_file():
            return []
        try:
            import tomllib  # Python 3.11+; older interpreters simply skip the inventory
        except ImportError:
            problems["inventory_unsupported"] = 1
            return []
        try:
            if self.inventory.stat().st_size > 1024 * 1024:
                raise ValueError("inventory too large")
            document = tomllib.loads(self.inventory.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems["inventory_unreadable"] = 1
            return []
        repos = document.get("repos")
        out = []
        for entry in (repos if isinstance(repos, list) else [])[:MAX_ROOTS]:
            path = entry.get("path") if isinstance(entry, dict) else None
            if isinstance(path, str):
                path = os.path.expanduser(path)
                if os.path.isabs(path) and os.path.isdir(path):
                    out.append(path)
        return out

    def collect_roots(self, extra, problems=None):
        configured = self.config()
        entries = {}
        for item in configured["roots"]:
            entries[item["path"]] = (item["evidence_dir"] or configured["evidence_dir"], True)
        inferred = (configured["evidence_dir"], False)
        for path in self.known_roots():
            entries.setdefault(path, inferred)
        for path in self.inventory_roots(problems if problems is not None else {}):
            entries.setdefault(path, inferred)
        for path in extra:
            if isinstance(path, str) and os.path.isabs(path) and os.path.isdir(path):
                entries.setdefault(path, inferred)
        return dict(list(entries.items())[:MAX_ROOTS])

    def discover(self, roots, problems):
        git = self.git
        if not git:
            problems["git_missing"] = 1
            return []
        seen, out = set(), []
        for root, (evidence, explicit) in roots.items():
            try:
                found = worktree_paths(git, root)
            except CollectorError as error:
                problems["root_" + str(error)] = problems.get("root_" + str(error), 0) + 1
                continue
            main_name = Path(found[0]["path"]).name if found else Path(root).name
            for item in found:
                if item["bare"] or item["prunable"]:
                    continue
                real = os.path.realpath(item["path"])
                if real in seen or not os.path.isdir(real):
                    continue
                seen.add(real)
                if not explicit and not has_ci_contract(real):
                    problems["worktrees_without_ci_contract"] = problems.get("worktrees_without_ci_contract", 0) + 1
                    continue
                out.append({
                    "path": real, "head": item["head"], "branch": item["branch"],
                    "project": main_name, "label": Path(real).name, "evidence_dir": evidence,
                })
        return out[:MAX_WORKTREES]

    def observe(self, discovered):
        """Run ``devxkit ci observe`` for one worktree; return (observation|None, reason|None)."""
        devxkit = self.devxkit
        if not devxkit:
            return None, "devxkit_missing"
        argv = [devxkit, "ci", "observe", "--limit", str(HISTORY_LIMIT)]
        if discovered["evidence_dir"]:
            argv += ["--evidence-dir", discovered["evidence_dir"]]
        try:
            code, out = run_tool(argv, discovered["path"], OBSERVE_TIMEOUT)
            document = json.loads(out)
        except CollectorError as error:
            return None, str(error)
        except ValueError:
            return None, "invalid_json"
        if code != 0:
            return None, "refused" if isinstance(document, dict) and document.get("result") == "refused" else f"exit_{code}"
        try:
            return parse_observation(document), None
        except ObservationError as error:
            return None, str(error)

    def evidence_hint(self, observation, evidence_dir):
        """mtime of the documented ``<evidence-base>/<worktree_id>`` directory.

        -1: absent, False: unreadable, None: worktree id not known yet.

        A cheap hint to skip idle worktrees. It is never authoritative: every worktree is
        observed again after IDLE_REVALIDATE_HINTED seconds regardless of the hint.
        """
        if not observation or not observation["worktree_id"]:
            return None
        if evidence_dir:
            base = Path(evidence_dir)
        else:
            state = os.environ.get("XDG_STATE_HOME")
            base = (Path(state) if state and os.path.isabs(state) else Path.home() / ".local/state") / "devxkit/ci"
        try:
            return os.stat(base / observation["worktree_id"]).st_mtime_ns
        except FileNotFoundError:
            return -1  # no evidence yet; a first run creates the directory
        except OSError:
            return False  # cannot be watched: fall back to the short fixed ceiling

    def refresh(self, extra_roots=(), previous=None):
        now = self.clock()
        problems = {}
        roots = self.collect_roots(extra_roots, problems)
        discovered = self.discover(roots, problems)
        cache = {item["key"]: item for item in (previous or {}).get("_cache", []) if isinstance(item, dict)}
        cache_out = []

        def work(item):
            key = hashlib.sha256(item["path"].encode()).hexdigest()[:16]
            prior = cache.get(key)
            if prior and prior.get("reason") == "timeout" and 0 <= now - prior.get("at", 0) < TIMEOUT_RETRY:
                return key, None, "timeout", prior["at"], None
            known = prior.get("observation") if prior else None
            # Stat before reading: a change that lands during the read is seen on the next refresh.
            before = self.evidence_hint(known, item["evidence_dir"])
            if known is not None and not prior.get("live") and prior.get("reason") is None:
                hint = prior.get("hint")
                # None: taken without a pre-read stat, so read once more before trusting any reuse.
                if hint is False and now - prior["at"] < IDLE_REVALIDATE:
                    return key, known, None, prior["at"], hint
                if hint is not None and hint is not False and hint == before \
                        and now - prior["at"] < IDLE_REVALIDATE_HINTED:
                    return key, known, None, prior["at"], hint
            observation, reason = self.observe(item)
            return key, observation, reason, self.clock(), before

        with ThreadPoolExecutor(max_workers=max(1, min(MAX_WORKERS, len(discovered)))) as pool:
            futures = [(item, pool.submit(work, item)) for item in discovered]
            rows = []
            for item, future in futures:
                try:
                    key, observation, reason, at, hint = future.result()
                except Exception:  # noqa: BLE001 - one worktree never stops the snapshot
                    key, observation, reason, at, hint = (
                        hashlib.sha256(item["path"].encode()).hexdigest()[:16], None, "internal_error", now, None)
                rows.append(build_worktree(item, observation, now, reason, at))
                # Evidence with problems (for example a run whose first receipt is not published
                # yet) is never reused as idle.
                live = bool(observation and (observation["active"] or observation["problems"]
                                             or (observation["current"] and observation["current"]["state"] == "live")))
                cache_out.append({"key": key, "at": at, "live": live, "reason": reason,
                                  "observation": observation, "hint": hint})
        rows.sort(key=lambda row: (PRIORITY.get(row["status"], 9), -max(
            [run["started"] for run in (row["runs"]["history"] or [])[:1]] or [0]), row["project"], row["label"]))
        totals = {"worktrees": len(rows)}
        for status in ("RUNNING", "WAITING", "HOLD", "INTERRUPTED", "FAIL", "TIMEOUT", "UNKNOWN"):
            totals[status.lower()] = sum(1 for row in rows if row["status"] == status)
        totals["unavailable"] = sum(1 for row in rows if row["unavailable"])
        return {
            "schema": SNAPSHOT_SCHEMA, "kind": "wsk_local_ci_snapshot",
            "generated_at": now, "collector": {"version": COLLECTOR_VERSION,
                                               "devxkit": "available" if self.devxkit else "missing"},
            "totals": totals, "problems": problems, "worktrees": rows, "_cache": cache_out,
        }

    # -- locking, caching and public views

    @contextlib.contextmanager
    def locked(self, timeout=LOCK_TIMEOUT):
        _private_dir(self.state_dir)
        handle = os.open(self.state_dir / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as error:
                    if time.monotonic() >= deadline:
                        raise CollectorError("lock_timeout") from error
                    time.sleep(0.05)
            yield
        finally:
            os.close(handle)

    def heartbeat(self):
        state = _read_json(self.state_dir / "notifier-state.json") or {}
        beat = state.get("heartbeat")
        return beat if isinstance(beat, (int, float)) else None

    def snapshot(self, extra_roots=(), max_age=SNAPSHOT_TTL, force=False):
        now = self.clock()
        cached = _read_json(self.state_dir / "snapshot.json")
        valid = isinstance(cached, dict) and cached.get("schema") == SNAPSHOT_SCHEMA \
            and isinstance(cached.get("generated_at"), (int, float))
        if valid and not force and 0 <= now - cached["generated_at"] <= max_age:
            return self._publish(cached, now)
        try:
            with self.locked(READER_LOCK_WAIT if valid else LOCK_TIMEOUT):
                fresh = _read_json(self.state_dir / "snapshot.json")
                if isinstance(fresh, dict) and not force and fresh.get("schema") == SNAPSHOT_SCHEMA \
                        and 0 <= self.clock() - fresh.get("generated_at", 0) <= max_age:
                    return self._publish(fresh, self.clock())
                snapshot = self.refresh(extra_roots, fresh if isinstance(fresh, dict) else None)
                with contextlib.suppress(CollectorError, OSError):
                    if extra_roots:
                        self.remember_roots([p for p in extra_roots if isinstance(p, str) and os.path.isabs(p)
                                             and os.path.isdir(p)])
                    _atomic_write(self.state_dir / "snapshot.json", _dump(snapshot))
                return self._publish(snapshot, self.clock())
        except CollectorError as error:
            waited = self.clock()  # the age that matters is the one after the lock wait
            if str(error) == "lock_timeout" and valid and 0 <= waited - cached["generated_at"] <= STALE_AFTER:
                # Another caller owns the refresh. The last snapshot is returned as-is, labelled
                # cached; the panel shows its age and still turns it UNKNOWN after STALE_AFTER.
                # Roots passed only in this call are not added until a later refresh.
                view = self._publish(cached, waited)
                view["refreshing"] = True
                return view
            return self.unavailable(str(error), cached if valid else None, now)

    def _publish(self, snapshot, now):
        view = {key: value for key, value in snapshot.items() if key != "_cache"}
        beat = self.heartbeat()
        view["notifier"] = {"last_poll_at": beat,
                            "alive": beat is not None and now - beat < 3 * 60}
        view["preferences"] = self.preferences()
        view["stale_after"] = STALE_AFTER
        return view

    def unavailable(self, reason, cached, now):
        """Fail closed: unknown evidence, never a carried-over PASS."""
        view = self._publish(cached, now) if cached else {
            "schema": SNAPSHOT_SCHEMA, "kind": "wsk_local_ci_snapshot", "generated_at": now,
            "collector": {"version": COLLECTOR_VERSION, "devxkit": "unknown"}, "totals": {"worktrees": 0},
            "problems": {}, "worktrees": [], "notifier": {"last_poll_at": None, "alive": False},
            "preferences": normalize_preferences(None), "stale_after": STALE_AFTER,
        }
        view["unavailable"] = reason
        for row in view["worktrees"]:
            row["status"], row["label_status"], row["unavailable"] = "UNKNOWN", "UNKNOWN", reason
        return view

    # -- notifications

    def load_state(self):
        path = self.state_dir / "notifier-state.json"
        if not path.exists():
            return None, False
        raw = _read_json(path)
        if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("worktrees"), dict):
            with contextlib.suppress(OSError):
                path.replace(path.with_name("notifier-state.json.corrupt"))
            return None, True
        return raw, False

    def notify(self, extra_roots=(), dry_run=False):
        with self.locked():
            snapshot = self.refresh(extra_roots, _read_json(self.state_dir / "snapshot.json"))
            with contextlib.suppress(OSError):
                _atomic_write(self.state_dir / "snapshot.json", _dump(snapshot))
            state, corrupt = self.load_state()
            events, new_state = evaluate_events(snapshot, state, self.preferences(), self.clock())
            if not dry_run:
                _atomic_write(self.state_dir / "notifier-state.json", _dump(new_state))
        return {"schema": NOTIFY_SCHEMA, "dry_run": dry_run, "baseline": state is None,
                "state_reset": corrupt, "sound": self.preferences()["sound"], "notifications": events,
                "worktrees": len(snapshot["worktrees"]), "problems": snapshot["problems"]}


# ---------------------------------------------------------------- notification events


def run_kinds(run):
    kinds = set()
    if run["cleanup"] == "unknown":
        kinds.add("hold")
    if run["state"] == "live":
        kinds.add("start")
    elif run["state"] == "interrupted":
        kinds.add("interrupted")
    elif run["state"] == "complete":
        kinds.add({"pass": "pass", "covered": "pass", "fail": "fail", "drift": "fail",
                   "timeout": "timeout", "cancelled": "cancelled"}.get(run["result"], "unknown"))
    else:
        kinds.add("unknown")
    return kinds


def fmt_duration(seconds):
    if seconds is None:
        return None
    total = int(round(seconds))
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}m{total % 60:02d}s"
    return f"{total // 3600}h{(total % 3600) // 60:02d}m"


NOUN = {"full": "Local CI", "selective": "Selective check", "composite": "Composite run", "unknown": "Local CI"}


def compose(kind, row, run):
    noun = NOUN.get(run["mode"], "Local CI")
    qualifier = " (not a full gate)" if run["mode"] in ("selective", "composite") else ""
    if kind == "start":
        title = f"{noun} started"
    elif kind == "pass":
        title = ("Composite coverage recorded" if run["mode"] == "composite" and run["result"] == "covered"
                 else f"{noun} passed") + qualifier
    elif kind == "fail":
        title = f"{noun} failed" + (" (drift)" if run["result"] == "drift" else "")
    elif kind == "timeout":
        title = f"{noun} timed out"
    elif kind == "cancelled":
        title = f"{noun} cancelled"
    elif kind == "interrupted":
        title = f"{noun} interrupted"
    elif kind == "hold":
        title = f"{noun} HOLD: cleanup unverified"
    else:
        title = f"{noun} state unknown"
    first = f"{row['project']} · {row['branch'] or 'detached'} @ {run['head'][:7]}"
    counts = run["counts"]
    second = [f"{counts['passed']}/{counts['total']} gates" if counts["total"] else "no gates recorded", run["mode"]]
    if run["execution"] == "parallel":
        second.append("parallel")
    elapsed = run["wall"] if run["wall"] is not None else run["elapsed"]
    if fmt_duration(elapsed) and kind != "start":
        second.append(fmt_duration(elapsed))
    if row.get("issue"):
        second.append(f"#{row['issue']['number']}")
    if kind in ("fail", "timeout"):
        names = [step["step_id"] or f"gate {step['index']}" for step in run.get("steps", [])
                 if step["state"] in ("fail", "timeout", "drift")][:3]
        if names:
            second.append("failed: " + ", ".join(names))
    if kind == "hold":
        second.append("run " + run["run_id"][-6:])
    return clean(title, 80), [clean(first, 120), clean(" · ".join(second), 160)]


def evaluate_events(snapshot, state, prefs, now):
    """Pure transition detector. Returns (events, new_state); None state means baseline."""
    baseline = state is None
    store = json.loads(json.dumps(state)) if state else {"version": 1, "baseline_at": None, "worktrees": {}}
    store["heartbeat"] = now
    events = []
    for row in snapshot["worktrees"]:
        if row["unavailable"]:
            continue
        entry = store["worktrees"].get(row["id"])
        new_worktree = entry is None
        entry = entry or {"first_seen": now, "runs": {}}
        store["worktrees"][row["id"]] = entry
        seen_runs = {}
        for group in (row["runs"]["active"], [row["runs"]["current"]] if row["runs"]["current"] else [],
                      row["runs"]["history"]):
            for run in group:
                seen_runs.setdefault(run["run_id"], run)
        for run_id, run in seen_runs.items():
            record = entry["runs"].get(run_id)
            known = record is not None
            record = record or {"kinds": [], "t": now}
            for kind in sorted(run_kinds(run) - set(record["kinds"])):
                record["kinds"].append(kind)
                if baseline:
                    continue
                if not known:
                    event_time = run["started"] if kind == "start" else (run["finished"] or run["started"])
                    window = FRESH_NEW_WORKTREE if new_worktree else MAX_EVENT_AGE
                    if now - event_time > window:
                        continue
                if not _allowed(kind, row, run, prefs):
                    continue
                title, lines = compose(kind, row, run)
                events.append({
                    "id": hashlib.sha256(f"{row['id']}:{run_id}:{kind}".encode()).hexdigest()[:20],
                    "kind": kind, "category": kind, "level": LEVELS[kind], "title": title, "lines": lines,
                    "mode": run["mode"], "run_id": run_id, "worktree_id": row["id"],
                    "status": run["status"], "at": now,
                })
            record["t"] = now
            entry["runs"][run_id] = record
        keep = sorted(entry["runs"].items(), key=lambda item: -item[1]["t"])[:MAX_RUNS_PER_WORKTREE]
        entry["runs"] = {key: value for key, value in keep if now - value["t"] < STATE_RETENTION}
    for key in [k for k, v in store["worktrees"].items() if now - max(
            [r["t"] for r in v["runs"].values()] or [v["first_seen"]]) > STATE_RETENTION]:
        del store["worktrees"][key]
    if store["baseline_at"] is None:
        store["baseline_at"] = now
    if len(events) > MAX_EVENTS_PER_POLL:
        extra = len(events) - (MAX_EVENTS_PER_POLL - 1)
        events = events[:MAX_EVENTS_PER_POLL - 1] + [{
            "id": hashlib.sha256(("summary:" + ",".join(e["id"] for e in events)).encode()).hexdigest()[:20],
            "kind": "summary", "category": "summary", "level": "info",
            "title": f"Local CI: {extra} more events", "lines": ["Open Herdr Capacity for details"],
            "mode": "unknown", "run_id": None, "worktree_id": None, "status": "UNKNOWN", "at": now,
        }]
    return events, store


def _allowed(kind, row, run, prefs):
    if not prefs["enabled"] or not prefs["categories"].get(kind, False):
        return False
    if not prefs["modes"].get(run["mode"], True) or row["project"] in prefs["muted_projects"]:
        return False
    return True


# ---------------------------------------------------------------- command line


def _dirs(args):
    home = Path.home()
    config = Path(args.config_dir or os.environ.get("WSK_LOCAL_CI_CONFIG_DIR")
                  or Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "workstationkit/local-ci")
    state = Path(args.state_dir or os.environ.get("WSK_LOCAL_CI_STATE_DIR")
                 or Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state") / "workstationkit/local-ci")
    return config, state


def _set_preference(prefs, assignment):
    key, sep, value = assignment.partition("=")
    if not sep or value.lower() not in ("true", "false"):
        raise CollectorError("invalid_preference")
    flag = value.lower() == "true"
    if key in ("enabled", "sound"):
        prefs[key] = flag
        return
    group, _, name = key.partition(".")
    if group == "categories" and name in CATEGORIES or group == "modes" and name in MODES:
        prefs[group][name] = flag
        return
    raise CollectorError("invalid_preference")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config-dir")
    parser.add_argument("--state-dir")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("snapshot", "notify"):
        sub = commands.add_parser(name)
        sub.add_argument("--root", action="append", default=[])
        if name == "snapshot":
            sub.add_argument("--max-age", type=float, default=SNAPSHOT_TTL)
            sub.add_argument("--force", action="store_true")
        else:
            sub.add_argument("--dry-run", action="store_true")
    prefs = commands.add_parser("prefs")
    prefs.add_argument("action", choices=("show", "set", "mute", "unmute"))
    prefs.add_argument("values", nargs="*")
    roots = commands.add_parser("roots")
    roots.add_argument("action", choices=("list", "add", "remove"))
    roots.add_argument("path", nargs="?")
    args = parser.parse_args(argv)
    config_dir, state_dir = _dirs(args)
    inventory = os.environ.get("DEVXKIT_REPOS_FILE") or str(
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "devxkit/repos.toml")
    monitor = Monitor(config_dir, state_dir, inventory=inventory)
    try:
        if args.command == "snapshot":
            result = monitor.snapshot(args.root[:50], max_age=max(0.0, min(args.max_age, 60.0)), force=args.force)
        elif args.command == "notify":
            result = monitor.notify(args.root[:50], dry_run=args.dry_run)
        elif args.command == "prefs":
            current = monitor.preferences()
            if args.action == "set":
                for assignment in args.values:
                    _set_preference(current, assignment)
            elif args.action in ("mute", "unmute"):
                names = {_text(PROJECT, name) or "" for name in args.values} - {""}
                muted = set(current["muted_projects"])
                current["muted_projects"] = sorted(muted | names if args.action == "mute" else muted - names)
            if args.action != "show":
                monitor.save_preferences(current)
                current = monitor.preferences()
            result = current
        else:
            config = monitor.config()
            if args.action != "list":
                if not args.path or not os.path.isabs(args.path) or not os.path.isdir(args.path):
                    raise CollectorError("invalid_root")
                path = os.path.realpath(args.path)
                others = [item for item in config["roots"] if item["path"] != path]
                config["roots"] = others + ([{"path": path, "evidence_dir": None}] if args.action == "add" else [])
                monitor.save_config(config)
            result = {"roots": [item["path"] for item in monitor.config()["roots"]]}
    except CollectorError as error:
        sys.stdout.write(json.dumps({"error": str(error)}) + "\n")
        return 1
    sys.stdout.write(json.dumps(result, sort_keys=True, allow_nan=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
