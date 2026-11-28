#!/usr/bin/env python3
"""Read-only FirstMate consumer health (Dotfiles PKC, previous review).

Native passthrough: fm-inbox.sh ready/receipts/status, fm-crew-state.sh.
Never kills PIDs, never teardown/wake-drain, never starts a primary.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA = "pkc-firstmate-health.v1"
SEVERITY = {"ok": 0, "info": 1, "attention": 2, "critical": 3}
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$")
RECOVERY = [
    "Never kill the lock PID or delete lock files from Dotfiles wrappers.",
    "For a live primary: use /quit in the visible Herdr pane, then confirm ready.lock.state is not held.",
    "Recover with pkc-fm-cursor <project> (or pkc-firstmate-visible --project <id> --cursor-auto) in the same visible pane.",
    "Teardown/pane lifecycle stays on native fm-teardown.sh after landed work; this health tool never invokes it.",
    "If remote PR HEAD is missing locally: git fetch the PR ref/branch before claiming unreachable.",
    "Unresolved upstream: mid-cycle wake requires a reviewed upstream FirstMate fix.",
    "Healthy watcher + can_receive alone is not delivery PASS; require consumed/ACK or matching reply.",
]


class Findings:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.worst = "ok"

    def note(
        self, level: str, code: str, message: str, evidence: Any | None = None
    ) -> None:
        if SEVERITY[level] > SEVERITY[self.worst]:
            self.worst = level
        item: dict[str, Any] = {"level": level, "code": code, "message": message}
        if evidence is not None:
            item["evidence"] = evidence
        self.items.append(item)


def _run_text(cmd: list[str], *, env: dict[str, str] | None = None) -> str | None:
    try:
        completed = subprocess.run(
            cmd,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
    except (FileNotFoundError, OSError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def _git(path: Path, *args: str) -> str | None:
    if not path.exists():
        return None
    out = _run_text(["git", "-C", str(path), "rev-parse", *args])
    return out.strip() if out else None


def _real(path: Path) -> str | None:
    try:
        return str(path.resolve())
    except OSError:
        return None


def _abs_common(base: Path | None, common: str | None) -> str | None:
    if not common or base is None:
        return None
    p = Path(common)
    p = (base / p).resolve() if not p.is_absolute() else p.resolve()
    return str(p)


def _read_pin(dotfiles_root: Path | None) -> str:
    if not dotfiles_root:
        return ""
    pin_file = dotfiles_root / "config" / "firstmate-pin"
    if not pin_file.is_file():
        return ""
    for line in pin_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("SHA="):
            return line.split("=", 1)[1].strip()
    return ""


def resolve_dotfiles_root(
    *,
    environ: dict[str, str],
    fm_home: str | None = None,
    project_guess: str = "dotfiles",
    installed_file: Path | None = None,
) -> Path | None:
    """Locate Dotfiles root for config/firstmate-pin without assuming HM store layout.

    Order:
      1. DOTFILES_ROOT env (explicit)
      2. Source-tree only: ``…/scripts/pkc_firstmate_health.py`` → repo root
         (skipped when the file is a Home Manager /nix/store install)
      3. FM project clone: ``$FM_HOME/projects/<id>``
      4. Human checkout: ``~/dotfiles`` (or PKC_HUMAN_CHECKOUT)
    """
    explicit = environ.get("DOTFILES_ROOT")
    if explicit:
        root = Path(explicit)
        if (root / "config" / "firstmate-pin").is_file():
            return root.resolve()

    here = (installed_file or Path(__file__)).resolve()
    # Source checkout: …/scripts/<this>.py — not hm_*.py under /nix/store.
    if here.parent.name == "scripts" and "/nix/store/" not in str(here):
        candidate = here.parent.parent
        if (candidate / "config" / "firstmate-pin").is_file():
            return candidate

    candidates: list[Path] = []
    if fm_home:
        candidates.append(Path(fm_home) / "projects" / project_guess)
    human = environ.get("PKC_HUMAN_CHECKOUT") or str(Path.home() / "dotfiles")
    candidates.append(Path(human))

    for candidate in candidates:
        if (candidate / "config" / "firstmate-pin").is_file():
            return candidate.resolve()
    return None


class UsageError(Exception):
    """CLI usage / scoping refusal (exit 2)."""


class HealthError(Exception):
    """Runtime diagnostic failure (exit 1)."""


def _validate_project_id(project_id: str) -> None:
    if not project_id:
        raise UsageError("ERROR: --project requires a non-empty project id.")
    if "/" in project_id or "\\" in project_id or ".." in project_id:
        raise UsageError(
            f"ERROR: invalid project id '{project_id}' (no slashes, backslashes, or '..')."
        )
    if not PROJECT_ID_RE.match(project_id):
        raise UsageError(
            f"ERROR: invalid project id '{project_id}' "
            "(allowed: [A-Za-z0-9._-], must start/end alphanumeric)."
        )


def resolve_fm_home(project: str | None, environ: dict[str, str]) -> tuple[str, str]:
    """Return (fm_home, project_guess)."""
    state_root = Path(environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "firstmate"
    if project:
        _validate_project_id(project)
        scoped = state_root / project
        if not scoped.is_dir():
            raise UsageError(
                f"ERROR: project FirstMate home missing at {scoped} "
                "(refusing generic FM_HOME fallback)."
            )
        return str(scoped), project
    fm_home = environ.get("FM_HOME")
    if not fm_home:
        raise UsageError(
            "ERROR: set FM_HOME or pass --project <id>; refusing unscoped generic health."
        )
    guess = Path(fm_home).name if Path(fm_home).parent == state_root else "dotfiles"
    return fm_home, guess or "dotfiles"


def classify(
    *,
    ready: dict[str, Any],
    receipts: dict[str, Any],
    status_text: str,
    crew_line: str,
    status_last: str,
    fm_home: Path,
    firstmate_src: Path,
    pin_sha: str,
    checkout_sha: str,
    task_id: str,
    human_checkout: Path,
    fm_clone: Path,
    dotfiles_root: Path,
    cwd: Path | None = None,
) -> dict[str, Any]:
    findings = Findings()
    cwd = cwd or Path.cwd()

    lock = ready.get("lock") or {}
    wake = ready.get("wake_consumer") or {}
    lock_state = lock.get("state") or "unknown"
    lock_pid = lock.get("pid")
    live_harness = lock.get("live_harness")
    pid_live: bool | None = None
    if lock_pid not in (None, ""):
        try:
            pid_live = Path(f"/proc/{int(lock_pid)}").exists()
        except (TypeError, ValueError):
            pid_live = False

    if lock_state == "held":
        if pid_live is True and live_harness is True:
            findings.note(
                "ok",
                "lock.held_live",
                "Primary lock held by a live harness PID.",
                {"pid": lock_pid, "live_harness": live_harness, "proc_exists": pid_live},
            )
        elif pid_live is False:
            findings.note(
                "critical",
                "lock.held_dead_pid",
                "Lock reports held but PID is not live; refuse blind kill — "
                "recover with /quit or native FirstMate lock recovery.",
                {"pid": lock_pid, "proc_exists": pid_live, "live_harness": live_harness},
            )
        else:
            findings.note(
                "attention",
                "lock.held_unverified",
                "Lock held but live PID evidence is incomplete.",
                {"pid": lock_pid, "proc_exists": pid_live, "live_harness": live_harness},
            )
    elif lock_state == "stale":
        findings.note(
            "attention",
            "lock.stale",
            "Native ready reports stale lock; do not delete locks here — "
            "use clean /quit and native recovery.",
            {"pid": lock_pid, "live_harness": live_harness},
        )
    elif lock_state in ("free", "absent", "none"):
        findings.note(
            "info", "lock.free", "No held primary lock for this FM_HOME.", {"state": lock_state}
        )
    else:
        findings.note(
            "attention", "lock.unknown", f"Unrecognized lock state: {lock_state}.", lock
        )

    wake_state = wake.get("state") or "unknown"
    can_receive = ready.get("can_receive")
    if wake_state == "healthy" and can_receive is True:
        findings.note(
            "ok",
            "inbox.can_receive",
            "Wake consumer healthy and can_receive=true.",
            {"wake_consumer": wake, "can_receive": can_receive},
        )
    elif can_receive is False:
        findings.note(
            "attention",
            "inbox.cannot_receive",
            "Primary not ready to receive inbox notes; start/recover visible primary "
            "before pkc-firstmate-note.",
            {"wake_consumer": wake, "can_receive": can_receive},
        )
    else:
        findings.note(
            "attention",
            "inbox.wake_uncertain",
            "Wake consumer / can_receive not fully healthy.",
            {"wake_consumer": wake, "can_receive": can_receive},
        )

    pending = receipts.get("pending") or []
    handled = receipts.get("handled") or []
    notes_waiting = next(
        (line.strip() for line in status_text.splitlines() if "note(s) waiting" in line),
        None,
    )
    findings.note(
        "info",
        "inbox.receipts",
        "Queued-vs-handled receipt snapshot (read-only).",
        {
            "pending_count": len(pending),
            "handled_count": len(handled),
            "status_line": notes_waiting,
            "schema": receipts.get("schema"),
        },
    )
    # previous review: readiness alone must not be treated as delivery PASS.
    if (
        len(pending) > 0
        and can_receive is True
        and (wake_state in (None, "healthy") or wake_state == "healthy")
    ):
        findings.note(
            "attention",
            "inbox.queued_not_consumed",
            "Pending inbox note(s) while wake consumer looks healthy — "
            "announced/queued is not consumed; do not claim delivery PASS "
            "(upstream FirstMate wake limitation; verify the pinned revision).",
            {
                "pending_count": len(pending),
                "can_receive": can_receive,
                "wake_consumer": wake,
            },
        )

    if pin_sha and checkout_sha and pin_sha == checkout_sha:
        findings.note(
            "ok",
            "pin.match",
            "FIRSTMATE_SRC HEAD matches config/firstmate-pin.",
            {"pin": pin_sha, "checkout": checkout_sha},
        )
    elif pin_sha and checkout_sha:
        findings.note(
            "critical",
            "pin.mismatch",
            "FIRSTMATE_SRC HEAD differs from pin; run make firstmate-check.",
            {"pin": pin_sha, "checkout": checkout_sha},
        )
    elif not pin_sha:
        findings.note("attention", "pin.missing", "Could not read SHA from config/firstmate-pin.")
    else:
        findings.note(
            "attention",
            "pin.checkout_missing",
            "FIRSTMATE_SRC checkout SHA unavailable.",
            {"src": str(firstmate_src)},
        )

    human_real = _real(human_checkout)
    fm_real = _real(fm_clone) if fm_clone.exists() else None
    cwd_top = _git(cwd, "--show-toplevel")
    human_common_abs = _abs_common(
        human_checkout if human_checkout.exists() else None,
        _git(human_checkout, "--git-common-dir"),
    )
    fm_common_abs = _abs_common(
        fm_clone if fm_clone.exists() else None,
        _git(fm_clone, "--git-common-dir") if fm_clone.exists() else None,
    )
    cwd_common_abs = _abs_common(Path(cwd_top) if cwd_top else cwd, _git(cwd, "--git-common-dir"))

    identity = {
        "human_checkout": human_real,
        "fm_project_clone": fm_real,
        "cwd_toplevel": cwd_top,
        "human_git_common": human_common_abs,
        "fm_git_common": fm_common_abs,
        "cwd_git_common": cwd_common_abs,
        "dotfiles_root": str(dotfiles_root.resolve()),
    }

    if human_real and fm_real and human_real == fm_real:
        findings.note(
            "critical",
            "identity.collapsed",
            "Human checkout and FM project clone resolve to the same path; keep them separate.",
            identity,
        )
    elif human_common_abs and fm_common_abs and human_common_abs == fm_common_abs:
        findings.note(
            "critical",
            "identity.shared_git",
            "Human checkout and FM project clone share a git common-dir; "
            "refuse edits that blur ownership.",
            identity,
        )
    elif not fm_real:
        findings.note(
            "info",
            "identity.fm_clone_absent",
            "FM project clone path not present yet; identity check skipped for clone.",
            identity,
        )
    else:
        findings.note(
            "ok",
            "identity.separated",
            "Human checkout and FM project clone are distinct paths/git commons.",
            identity,
        )

    # Read-only diagnostic may be invoked from ~/dotfiles; that is informational,
    # never release-blocking critical by itself.
    if (
        cwd_top
        and human_real
        and Path(cwd_top).resolve() == Path(human_real).resolve()
    ):
        findings.note(
            "info",
            "identity.cwd_is_human",
            "CWD is the human checkout; fine for read-only health. "
            "FM ship writers still belong in Treehouse/FM-clone worktrees.",
            identity,
        )
    elif (
        cwd_common_abs
        and human_common_abs
        and cwd_common_abs == human_common_abs
        and cwd_top
        and human_real
        and Path(cwd_top).resolve() != Path(human_real).resolve()
    ):
        findings.note(
            "info",
            "identity.cwd_shares_human_git",
            "CWD shares the human checkout git common-dir; prefer FM project-clone "
            "Treehouse worktrees for ship writers.",
            identity,
        )

    crew: dict[str, Any] | None = None
    if task_id:
        crew = {
            "task_id": task_id,
            "crew_state_line": crew_line or None,
            "status_last_event": status_last or None,
        }
        crew_state = None
        if crew_line.startswith("state:"):
            try:
                crew_state = crew_line.split("·", 1)[0].split(":", 1)[1].strip()
            except IndexError:
                crew_state = None
        log_state = None
        if status_last:
            first = status_last.split(" ", 1)[0].split("[", 1)[0]
            if first in {
                "working",
                "done",
                "failed",
                "blocked",
                "paused",
                "needs-decision",
                "resolved",
            }:
                log_state = first
        crew["parsed_crew_state"] = crew_state
        crew["parsed_status_event"] = log_state

        if crew_state and log_state and crew_state != log_state:
            if log_state == "working" and crew_state in {
                "done",
                "failed",
                "blocked",
                "paused",
            }:
                findings.note(
                    "attention",
                    "crew.false_stale_log",
                    "Status-log last event looks active but fm-crew-state is "
                    "terminal/gated — treat log tail as history, not current state.",
                    crew,
                )
            elif log_state in {"done", "failed"} and crew_state == "working":
                findings.note(
                    "info",
                    "crew.resumed_after_terminal_event",
                    "Status log shows a terminal event but fm-crew-state says working "
                    "(resume after gate).",
                    crew,
                )
            else:
                findings.note(
                    "info",
                    "crew.state_vs_log_diverge",
                    "fm-crew-state and status-log last event differ; prefer fm-crew-state.",
                    crew,
                )
        elif crew_state:
            findings.note(
                "ok",
                "crew.state_classified",
                "Crew state classified from native fm-crew-state.",
                crew,
            )
        else:
            findings.note(
                "info",
                "crew.state_unavailable",
                "fm-crew-state unavailable or unparsed for task.",
                crew,
            )

    return {
        "schema": SCHEMA,
        "fm_home": str(fm_home),
        "firstmate_src": str(firstmate_src),
        "pin_sha": pin_sha or None,
        "checkout_sha": checkout_sha or None,
        "ready": ready,
        "inbox": {
            "pending_count": len(pending),
            "handled_count": len(handled),
            "status_excerpt": notes_waiting,
        },
        "identity": identity,
        "crew": crew,
        "findings": findings.items,
        "worst": findings.worst,
        "recovery": list(RECOVERY),
        "side_effects": "none-read-only",
    }


def gather_native(
    *,
    fm_home: str,
    firstmate_src: Path,
    task_id: str,
    environ: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any], str, str, str]:
    inbox = firstmate_src / "bin" / "fm-inbox.sh"
    if not os.access(inbox, os.X_OK):
        raise HealthError(
            f"ERROR: FirstMate inbox missing at {inbox}; run make firstmate-reconcile."
        )
    env = {**environ, "FM_HOME": fm_home, "FIRSTMATE_SRC": str(firstmate_src)}
    ready_raw = _run_text([str(inbox), "ready"], env=env)
    if not ready_raw:
        raise HealthError(f"ERROR: could not inspect FirstMate readiness for {fm_home}.")
    ready = json.loads(ready_raw)
    receipts_raw = _run_text(
        [str(inbox), "receipts", "--all-pending", "--all-handled"], env=env
    )
    try:
        receipts = json.loads(receipts_raw) if receipts_raw else {}
    except json.JSONDecodeError:
        receipts = {}
    status_text = _run_text([str(inbox), "status"], env=env) or ""
    crew_line = ""
    status_last = ""
    if task_id:
        crew_bin = firstmate_src / "bin" / "fm-crew-state.sh"
        if os.access(crew_bin, os.X_OK):
            crew_line = (_run_text([str(crew_bin), task_id], env=env) or "").rstrip("\n")
        status_file = Path(fm_home) / "state" / f"{task_id}.status"
        if status_file.is_file():
            lines = status_file.read_text(encoding="utf-8", errors="replace").splitlines()
            status_last = lines[-1] if lines else ""
    return ready, receipts, status_text, crew_line, status_last


def format_human(payload: dict[str, Any]) -> str:
    lines = [
        f"pkc-firstmate-health ({payload['schema']})",
        f"  FM_HOME={payload['fm_home']}",
        f"  FIRSTMATE_SRC={payload['firstmate_src']}",
        f"  pin={payload.get('pin_sha') or '?'} checkout={payload.get('checkout_sha') or '?'}",
    ]
    ready = payload.get("ready") or {}
    lock = ready.get("lock") or {}
    wake = ready.get("wake_consumer") or {}
    lines.append(
        f"  lock.state={lock.get('state')} pid={lock.get('pid')} "
        f"live_harness={lock.get('live_harness')}"
    )
    lines.append(f"  wake={wake.get('state')} can_receive={ready.get('can_receive')}")
    inbox = payload.get("inbox") or {}
    lines.append(
        f"  inbox pending={inbox.get('pending_count')} "
        f"handled={inbox.get('handled_count')} ({inbox.get('status_excerpt') or 'n/a'})"
    )
    ident = payload.get("identity") or {}
    lines.append(f"  human_checkout={ident.get('human_checkout')}")
    lines.append(f"  fm_project_clone={ident.get('fm_project_clone')}")
    lines.append(f"  cwd_toplevel={ident.get('cwd_toplevel')}")
    crew = payload.get("crew")
    if crew:
        lines.append(f"  crew: {crew.get('crew_state_line') or 'n/a'}")
        lines.append(f"  status_last: {crew.get('status_last_event') or 'n/a'}")
    lines.append(f"  worst={payload.get('worst')}")
    lines.append("  findings:")
    for finding in payload.get("findings") or []:
        lines.append(
            f"    - [{finding['level']}] {finding['code']}: {finding['message']}"
        )
    lines.append("  recovery (manual; not executed):")
    for tip in payload.get("recovery") or []:
        lines.append(f"    - {tip}")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pkc-firstmate-health",
        description="Read-only native FirstMate health classification (Dotfiles consumer).",
    )
    p.add_argument("--project", help="Scope FM_HOME to …/firstmate/<id>")
    p.add_argument("--task", help="Also classify crew via fm-crew-state.sh")
    p.add_argument("--json", action="store_true", help="Emit pkc-firstmate-health.v1 JSON")
    p.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 when worst is attention/critical (still read-only)",
    )
    p.add_argument(
        "--human-checkout",
        default=None,
        help="Override human checkout path (default: ~/dotfiles)",
    )
    p.add_argument(
        "--fm-clone",
        default=None,
        help="Override FM project clone path",
    )
    return p


def main(argv: list[str] | None = None, environ: dict[str, str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    env = dict(environ or os.environ)
    try:
        fm_home, project_guess = resolve_fm_home(args.project, env)
    except UsageError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    firstmate_src = Path(
        env.get("FIRSTMATE_SRC")
        or Path(env.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "firstmate-src"
    )
    env["FM_HOME"] = fm_home
    env.setdefault("FM_BACKEND", "herdr")

    human_checkout = Path(
        args.human_checkout
        or env.get("PKC_HUMAN_CHECKOUT")
        or Path.home() / "dotfiles"
    )
    fm_clone = Path(args.fm_clone or Path(fm_home) / "projects" / project_guess)
    dotfiles_root = resolve_dotfiles_root(
        environ=env,
        fm_home=fm_home,
        project_guess=project_guess,
        installed_file=Path(__file__),
    )

    try:
        ready, receipts, status_text, crew_line, status_last = gather_native(
            fm_home=fm_home,
            firstmate_src=firstmate_src,
            task_id=args.task or "",
            environ=env,
        )
    except HealthError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    checkout_sha = ""
    if (firstmate_src / ".git").exists():
        checkout_sha = _git(firstmate_src, "HEAD") or ""

    payload = classify(
        ready=ready,
        receipts=receipts,
        status_text=status_text,
        crew_line=crew_line,
        status_last=status_last,
        fm_home=Path(fm_home),
        firstmate_src=firstmate_src,
        pin_sha=_read_pin(dotfiles_root),
        checkout_sha=checkout_sha,
        task_id=args.task or "",
        human_checkout=human_checkout,
        fm_clone=fm_clone,
        dotfiles_root=dotfiles_root or Path.home() / "dotfiles",
    )

    if args.json:
        sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    else:
        sys.stdout.write(format_human(payload))

    if args.check and payload["worst"] not in ("ok", "info"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
