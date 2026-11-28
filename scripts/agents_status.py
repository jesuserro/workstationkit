#!/usr/bin/env python3
"""Report agent CLI versions, paths, and ownership without starting sessions."""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

VERSION_TIMEOUT_SECONDS = 5.0


@dataclasses.dataclass(frozen=True)
class AgentSpec:
    name: str
    executable: str
    expected_owner: str


AGENTS = (
    AgentSpec("Codex", "codex", "Nix/Home Manager (nixpkgs-unstable)"),
    AgentSpec("Cursor Agent", "cursor-agent", "external (~/.local/bin)"),
    AgentSpec("OpenCode", "opencode", "Nix/Home Manager (nixpkgs-unstable)"),
)


@dataclasses.dataclass(frozen=True)
class CommandResult:
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


class Runner(Protocol):
    def run(self, args: Sequence[str], timeout: float) -> CommandResult: ...


class VersionRunner:
    """Run only the non-interactive version flag with a minimal environment."""

    def run(self, args: Sequence[str], timeout: float) -> CommandResult:
        try:
            completed = subprocess.run(
                list(args),
                check=False,
                capture_output=True,
                cwd="/",
                env={
                    "LANG": "C.UTF-8",
                    "LC_ALL": "C.UTF-8",
                    "NO_COLOR": "1",
                    "PATH": os.environ.get("PATH", ""),
                },
                text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            if isinstance(exc, subprocess.TimeoutExpired):
                return CommandResult(None, timed_out=True)
            return CommandResult(127, stderr=str(exc))
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)


def _first_line(result: CommandResult) -> str:
    for stream in (result.stdout, result.stderr):
        for line in stream.replace("\r", "\n").splitlines():
            cleaned = "".join(char for char in line.strip() if char.isprintable())
            if cleaned:
                return cleaned[:160]
    return ""


def classify_owner(path: str, expected_owner: str, *, home: Path | None = None) -> str:
    if not path:
        return f"missing; expected {expected_owner}"

    home = home or Path.home()
    normalized = Path(path).as_posix()
    try:
        resolved = Path(path).resolve(strict=False).as_posix()
    except OSError:
        resolved = normalized

    nix_profile = (home / ".nix-profile" / "bin").as_posix() + "/"
    local_bin = (home / ".local" / "bin").as_posix() + "/"
    if normalized.startswith(nix_profile) or resolved.startswith("/nix/store/"):
        return expected_owner
    if normalized.startswith(local_bin) or resolved.startswith(local_bin):
        return "external (~/.local/bin)"
    return f"unexpected PATH owner; expected {expected_owner}"


def collect_status(runner: Runner | None = None) -> list[dict[str, str]]:
    runner = runner or VersionRunner()
    rows = []
    for spec in AGENTS:
        path = shutil.which(spec.executable) or ""
        if not path:
            version = "missing"
        else:
            # Never invoke an agent without the informational --version flag.
            result = runner.run((path, "--version"), timeout=VERSION_TIMEOUT_SECONDS)
            if result.timed_out:
                version = "version probe timed out"
            else:
                version = _first_line(result) or f"version probe failed ({result.returncode})"
        rows.append(
            {
                "agent": spec.name,
                "version": version,
                "path": path or "not found",
                "ownership": classify_owner(path, spec.expected_owner),
            }
        )
    return rows


def render(rows: list[dict[str, str]]) -> str:
    headers = {"agent": "Agent", "version": "Version", "path": "Path", "ownership": "Ownership"}
    keys = tuple(headers)
    widths = {
        key: max(len(headers[key]), *(len(row[key]) for row in rows))
        for key in keys
    }
    lines = [
        "  ".join(headers[key].ljust(widths[key]) for key in keys),
        "  ".join("-" * widths[key] for key in keys),
    ]
    lines.extend("  ".join(row[key].ljust(widths[key]) for key in keys) for row in rows)
    return "\n".join(lines)


def main() -> int:
    print(render(collect_status()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
