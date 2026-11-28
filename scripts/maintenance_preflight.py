#!/usr/bin/env python3
"""Offline preview of approved Home Manager declarations versus active CLIs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from nix_drift import Runner, find_nix, parse_version

# Executable identities only: versions and package ownership come from the flake.
TOOLS = ("ruff", "ty", "uv", "neon", "vercel", "cf")
PROFILE = "jesus@home-wsl"


def collect(repo: Path, runner: Runner | None = None) -> dict:
    runner = runner or Runner()
    git = ("git", "-C", str(repo))
    result = runner.run((*git, "rev-parse", "--verify", "origin/main^{commit}"))
    commit = result.stdout.strip() if result.returncode == 0 else ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return {"error": "UNKNOWN: cached origin/main unavailable; no fetch performed"}
    result = runner.run((*git, "show", f"{commit}:flake.lock"))
    try:
        lock = json.loads(result.stdout)
        if result.returncode or not isinstance(lock["nodes"], dict):
            raise ValueError("invalid lock")
    except (ValueError, KeyError, TypeError):
        return {"error": "UNKNOWN: approved flake.lock unavailable or invalid"}
    lock_hash = hashlib.sha256(result.stdout.encode()).hexdigest()
    approved = []
    notes = []
    nix = find_nix()
    if nix:
        # Query the committed profile, including custom derivations, rather than
        # assuming nixpkgs/latest is the owner. Never realise packages or IFD.
        apply = (
            'ps: map (p: { tool = p.meta.mainProgram or (p.pname or ""); '
            "version = p.version or null; }) (builtins.filter "
            f'(p: builtins.elem (p.meta.mainProgram or (p.pname or "")) '
            f"{json.dumps(list(TOOLS)).replace(',', '')}) ps)"
        )
        with tempfile.TemporaryDirectory(prefix="dotfiles-preflight-") as cache:
            result = runner.run(
                (
                    nix,
                    "eval",
                    "--offline",
                    "--read-only",
                    "--no-eval-cache",
                    "--no-update-lock-file",
                    "--no-write-lock-file",
                    "--option",
                    "allow-import-from-derivation",
                    "false",
                    "--json",
                    f'git+{repo.as_uri()}?rev={commit}#homeConfigurations."{PROFILE}".config.home.packages',
                    "--apply",
                    apply,
                ),
                timeout=45,
                env={**os.environ, "XDG_CACHE_HOME": cache},
            )
        try:
            if result.returncode:
                raise ValueError(
                    (result.stderr or result.stdout).strip() or "nix eval failed"
                )
            approved = json.loads(result.stdout)
            if not isinstance(approved, list) or any(
                not isinstance(p, dict)
                or not isinstance(p.get("tool"), str)
                or not isinstance(p.get("version"), (str, type(None)))
                for p in approved
            ):
                raise ValueError("invalid declaration response")
        except ValueError as exc:
            approved = []
            detail = str(exc).strip().splitlines()[-1]
            notes.append(
                f"UNKNOWN: approved declaration evaluation unavailable: {detail}"
            )
    else:
        notes.append("UNKNOWN: Nix unavailable; approved declarations not evaluated")
    rows = []
    for tool in TOOLS:
        versions = [p.get("version") for p in approved if p["tool"] == tool]
        expected = versions[0] if len(versions) == 1 and versions[0] else "unknown"
        if approved and expected == "unknown":
            notes.append(
                f"UNKNOWN: {tool} has no unique versioned declaration in approved profile"
            )
        executable = shutil.which(tool)
        current = "missing"
        if executable:
            result = runner.run((executable, "--version"), timeout=10)
            current = (
                parse_version(result.stdout or result.stderr)
                if result.returncode == 0
                else "unknown"
            )
            if current == "unknown":
                notes.append(
                    f"UNKNOWN: {tool} --version failed or unparseable (exit={result.returncode})"
                )
        if expected == "unknown" or current == "unknown":
            status = "UNKNOWN"
        elif current == "missing":
            status = "MISSING"
        elif current == expected:
            status = "NOOP"
        else:
            status = "CHANGE"
        rows.append(
            {
                "tool": tool,
                "active": current,
                "approved": expected,
                "status": status,
                "path": executable or "",
            }
        )
    return {
        "commit": commit,
        "lock_sha256": lock_hash,
        "profile": PROFILE,
        "rows": rows,
        "notes": notes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    payload = collect(Path(__file__).resolve().parents[1])
    if args.json:
        print(json.dumps(payload, indent=2))
    elif "error" in payload:
        print(payload["error"])
    else:
        print(f"Approved Git: cached origin/main @ {payload['commit']}")
        print(f"Lock SHA256: {payload['lock_sha256']}")
        print(f"Profile: {payload['profile']} (offline; no fetch/build/activation)")
        print(f"{'Tool':<10}{'Active CLI':<18}{'Approved declaration':<24}Plan")
        for row in payload["rows"]:
            print(
                f"{row['tool']:<10}{row['active']:<18}{row['approved']:<24}{row['status']}"
            )
        for note in payload["notes"]:
            print(note)
        print(
            "NOOP compares tool versions only; installed generation provenance is not inferred."
        )
        print(
            "GitHub approved != installed. Only deliberate make maintenance-run activates; it re-clones main."
        )
    return int(
        "error" in payload
        or any(r["status"] == "UNKNOWN" for r in payload.get("rows", []))
    )


if __name__ == "__main__":
    raise SystemExit(main())
