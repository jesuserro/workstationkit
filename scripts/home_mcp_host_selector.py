#!/usr/bin/env python3
"""Validate the private HOME tunnel host selector and pass it to Nix."""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
from pathlib import Path

ENV_NAME = "WORKSTATIONKIT_HOME_MCP_HOST"
PLACEHOLDER = "home-host"
HOST_RE = re.compile(r"[A-Za-z0-9-]+")


class SelectorError(ValueError):
    """A safe-to-report selector validation failure."""


def default_selector_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if config_home:
        return Path(config_home) / "workstation" / "home-mcp-tunnel-hostname"
    return Path.home() / ".config" / "workstation" / "home-mcp-tunnel-hostname"


def load_selector(path: Path, *, current_hostname: str | None = None) -> str:
    """Return an explicit authorized hostname without exposing it in errors."""
    try:
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise SelectorError("private selector is missing") from exc
    if not stat.S_ISREG(metadata.st_mode):
        raise SelectorError("private selector must be a regular file, not a symlink")
    if metadata.st_uid != os.getuid():
        raise SelectorError("private selector must be owned by the current user")
    if stat.S_IMODE(metadata.st_mode) != 0o600:
        raise SelectorError("private selector mode must be 0600")

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise SelectorError("private selector is not readable UTF-8 text") from exc
    lines = text.splitlines()
    if len(lines) != 1 or text not in (lines[0], f"{lines[0]}\n"):
        raise SelectorError("private selector must contain exactly one hostname line")
    selector = lines[0]
    if not HOST_RE.fullmatch(selector):
        raise SelectorError("private selector has invalid hostname syntax")
    if selector == PLACEHOLDER:
        raise SelectorError("public placeholder is not an authorized host selector")

    actual = current_hostname if current_hostname is not None else os.uname().nodename
    if selector != actual:
        raise SelectorError("private selector does not match the current host")
    return selector


def validate_generation_unit(path: Path, selector: str) -> None:
    """Require one matching ConditionHost without exposing either value."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise SelectorError("previous generation has no HOME tunnel unit") from exc
    except (OSError, UnicodeError) as exc:
        raise SelectorError(
            "previous generation HOME tunnel unit is unreadable"
        ) from exc
    conditions = [
        line.removeprefix("ConditionHost=")
        for line in text.splitlines()
        if line.startswith("ConditionHost=")
    ]
    if conditions != [selector]:
        raise SelectorError(
            "previous generation HOME tunnel host condition is not compatible"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate the owner-only HOME tunnel host selector without printing it."
    )
    parser.add_argument("--selector", type=Path, default=default_selector_path())
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--check-unit", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        selector = load_selector(args.selector)
    except SelectorError as exc:
        print(f"HOME MCP host selector: BLOCKED ({exc})", file=sys.stderr)
        return 78

    if args.check:
        if args.command:
            print(
                "HOME MCP host selector: --check cannot run a command", file=sys.stderr
            )
            return 2
        print("HOME MCP host selector: ready")
        return 0
    if args.check_unit is not None:
        if args.command:
            print(
                "HOME MCP host selector: --check-unit cannot run a command",
                file=sys.stderr,
            )
            return 2
        try:
            validate_generation_unit(args.check_unit, selector)
        except SelectorError as exc:
            print(f"HOME MCP host selector: BLOCKED ({exc})", file=sys.stderr)
            return 78
        print("HOME MCP host selector: previous generation is compatible")
        return 0
    if not args.command:
        print("HOME MCP host selector: command required after --", file=sys.stderr)
        return 2
    if args.command[0] == "--":
        args.command = args.command[1:]
    if not args.command:
        print("HOME MCP host selector: command required after --", file=sys.stderr)
        return 2

    environment = os.environ.copy()
    environment[ENV_NAME] = selector
    os.execvpe(args.command[0], args.command, environment)
    return 127


if __name__ == "__main__":
    raise SystemExit(main())
