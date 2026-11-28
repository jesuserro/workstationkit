#!/usr/bin/env python3
"""Compare active CLI versions with the exact nixpkgs-unstable Git lock."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

TOOLS = ("ty", "uv", "ruff", "codex", "opencode")
VERSION_RE = re.compile(r"\b\d+(?:\.\d+){1,3}(?:[-+][0-9A-Za-z.-]+)?\b")
NIX_FALLBACK = Path("/nix/var/nix/profiles/default/bin/nix")


@dataclasses.dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class Runner:
    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float = 30.0,
        env: dict[str, str] | None = None,
    ) -> Result:
        try:
            proc = subprocess.run(
                list(args),
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout,
                env=env,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Result(127, "", str(exc))
        return Result(proc.returncode, proc.stdout, proc.stderr)


def find_nix(
    which: Callable[[str], str | None] = shutil.which,
    fallback: Path = NIX_FALLBACK,
) -> str | None:
    found = which("nix")
    if found:
        return found
    if fallback.is_file() and os.access(fallback, os.X_OK):
        return str(fallback)
    return None


def parse_version(output: str) -> str:
    match = VERSION_RE.search(output)
    return match.group(0) if match else "unknown"


def _git(runner: Runner, repo: Path, *args: str) -> Result:
    return runner.run(("git", "-C", str(repo), *args), timeout=5.0)


def _pinned_versions(
    nix: str, revision: str, runner: Runner
) -> tuple[dict[str, str], str]:
    attrs = " ".join(f"{name} = p.{name}.version;" for name in TOOLS)
    expression = (
        f'let p = (builtins.getFlake "github:NixOS/nixpkgs/{revision}")'
        f".legacyPackages.x86_64-linux; in {{ {attrs} }}"
    )
    with tempfile.TemporaryDirectory(prefix="dotfiles-nix-drift-") as cache:
        env = {**os.environ, "XDG_CACHE_HOME": cache}
        result = runner.run(
            (nix, "eval", "--json", "--expr", expression), timeout=90.0, env=env
        )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        return {}, detail[-1] if detail else "nix eval failed"
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}, "nix eval returned invalid JSON"
    return {name: str(payload.get(name, "unknown")) for name in TOOLS}, ""


def collect(repo: Path, git_ref: str, runner: Runner | None = None) -> dict:
    runner = runner or Runner()
    commit_result = _git(runner, repo, "rev-parse", "--verify", f"{git_ref}^{{commit}}")
    commit = commit_result.stdout.strip() if commit_result.returncode == 0 else ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return {
            "status": "error",
            "error": f"Git ref {git_ref!r} is unavailable",
            "rows": [],
        }

    lock_result = _git(runner, repo, "show", f"{commit}:flake.lock")
    try:
        lock = json.loads(lock_result.stdout) if lock_result.returncode == 0 else {}
        revision = lock["nodes"]["nixpkgs-unstable"]["locked"]["rev"]
    except (KeyError, TypeError, json.JSONDecodeError):
        return {
            "status": "error",
            "error": f"{git_ref}:flake.lock has no exact nixpkgs-unstable pin",
            "rows": [],
        }
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        return {
            "status": "error",
            "error": "nixpkgs-unstable revision is not an exact commit",
            "rows": [],
        }

    dirty_result = _git(runner, repo, "status", "--porcelain", "--untracked-files=no")
    dirty = bool(dirty_result.stdout.strip()) if dirty_result.returncode == 0 else None
    nix = find_nix()
    pinned: dict[str, str] = {}
    notes = [
        "The Git ref and its committed flake.lock are authoritative; worktree changes are ignored.",
        "The active Home Manager generation's source lock is not inferred or claimed.",
    ]
    if nix:
        pinned, error = _pinned_versions(nix, revision, runner)
        if error:
            notes.append(f"Pinned package evaluation unavailable: {error}")
    else:
        notes.append(
            "Pinned package evaluation unavailable: nix was not found in PATH or the system profile fallback."
        )

    rows = []
    for name in TOOLS:
        executable = shutil.which(name)
        current = "missing"
        if executable:
            result = runner.run((executable, "--version"), timeout=15.0)
            if result.returncode == 0:
                current = parse_version(result.stdout or result.stderr)
            else:
                current = "probe-failed"
        expected = pinned.get(name, "unknown")
        if current == "missing":
            label = "MISSING"
        elif expected == "unknown":
            label = "UNKNOWN"
        elif current == expected:
            label = "MATCH"
        else:
            label = "DEVIATES"
        rows.append(
            {
                "tool": name,
                "current": current,
                "pinned": expected,
                "status": label,
                "path": executable or "",
            }
        )
    return {
        "status": "ok",
        "git_ref": git_ref,
        "git_commit": commit,
        "worktree_dirty": dirty,
        "nixpkgs_unstable_rev": revision,
        "rows": rows,
        "notes": notes,
    }


def print_report(payload: dict) -> None:
    if payload["status"] != "ok":
        print(f"ERROR: {payload['error']}")
        return
    dirty = "dirty (ignored)" if payload["worktree_dirty"] else "clean"
    if payload["worktree_dirty"] is None:
        dirty = "unknown"
    print("Nix executable drift (read-only)")
    print(f"Git pin: {payload['git_ref']} @ {payload['git_commit'][:12]}")
    print(f"Worktree: {dirty}")
    print(f"nixpkgs-unstable: {payload['nixpkgs_unstable_rev']}")
    print(f"{'Tool':<12}{'Current':<18}{'Git-pinned':<18}Status")
    print(f"{'----':<12}{'-------':<18}{'----------':<18}------")
    for row in payload["rows"]:
        print(
            f"{row['tool']:<12}{row['current']:<18}{row['pinned']:<18}{row['status']}"
        )
    print("Notes:")
    for note in payload["notes"]:
        print(f"- {note}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--git-ref", default=os.environ.get("NIX_DRIFT_GIT_REF", "origin/main")
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[1]
    payload = collect(repo, args.git_ref)
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print_report(payload)
    return 0 if payload["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
