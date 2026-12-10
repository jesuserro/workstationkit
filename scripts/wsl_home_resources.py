#!/usr/bin/env python3
"""Plan, apply or roll back the opt-in HOME ThinkPad .wslconfig settings."""

import argparse
import json
from pathlib import Path
import re
import socket

from herdr_app_profile import apply, checked_path, rollback

PROFILE = Path(__file__).resolve().parents[1] / "config/wsl/home/resource-economy.json"
SYSCTL = PROFILE.with_name("90-local-wsl-memory.conf")
SECTION = re.compile(r"\s*\[([^\[\]]+)\]\s*")
KEY = re.compile(r"(\s*([\w.-]+)\s*=\s*)(.*)")


def render(original):
    """Edit the owned values while retaining unrelated lines and formatting."""
    desired = json.loads(PROFILE.read_bytes())
    text = original.decode("utf-8-sig")
    if "\x00" in text or "\r" in text.replace("\r\n", ""):
        raise ValueError("Unsupported .wslconfig encoding or line endings")
    newline = "\r\n" if "\r\n" in text else "\n"
    if newline == "\r\n" and "\n" in text.replace("\r\n", ""):
        raise ValueError("Mixed .wslconfig line endings")
    lines = text.split(newline)
    parsed = {}
    sections = {}
    current = None
    for index, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith(("#", ";")):
            continue
        header = SECTION.fullmatch(line)
        if header:
            current = header[1].strip().lower()
            if not current or current in sections:
                raise ValueError(f"Empty or duplicate .wslconfig section at line {index + 1}")
            sections[current] = index
            continue
        assignment = KEY.fullmatch(line)
        if not current or not assignment:
            raise ValueError(f"Unrecognized .wslconfig syntax at line {index + 1}")
        key = current, assignment[2].lower()
        if key in parsed:
            raise ValueError(f"Duplicate .wslconfig key: {key[0]}.{key[1]}")
        parsed[key] = index, assignment

    mode = parsed.get(("wsl2", "networkingmode"))
    if mode and mode[1][3].strip().lower() != "nat":
        raise ValueError("The HOME profile requires NAT or an absent networkingMode")

    remove = parsed.get(("experimental", "hostaddressloopback"))
    if remove:
        if remove[1][3].strip().lower() not in {"true", "false"}:
            raise ValueError("Unrecognized hostAddressLoopback value")
        lines[remove[0]] = None

    for section, values in sorted(desired.items(), key=lambda item: sections.get(item[0], -1), reverse=True):
        missing = []
        for key, value in values.items():
            previous = parsed.get((section, key.lower()))
            if previous is None:
                missing.append(f"{key}={value}")
            else:
                index, assignment = previous
                if "#" in assignment[3] or ";" in assignment[3]:
                    raise ValueError(f"Ambiguous managed value: {section}.{key}")
                trailing = re.search(r"\s*$", assignment[3])[0]
                lines[index] = assignment[1] + value + trailing
        if not missing:
            continue
        if section in sections:
            index = sections[section] + 1
            lines[index:index] = missing
        else:
            if lines[-1] == "":
                lines.pop()
            if lines:
                lines.append("")
            lines.extend([f"[{section}]", *missing, ""])

    result = newline.join(line for line in lines if line is not None).encode()
    return (b"\xef\xbb\xbf" if original.startswith(b"\xef\xbb\xbf") else b"") + result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "apply", "rollback"))
    parser.add_argument("--home-host", required=True, help="Operator-recorded hostname of the HOME WSL Core")
    parser.add_argument("--windows-home", required=True, type=Path)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--sysctl-dir", type=Path, help="Also manage the dedicated drop-in in this directory")
    args = parser.parse_args()
    try:
        if socket.gethostname().casefold() != args.home_host.casefold():
            raise ValueError("This WSL hostname does not match the operator's HOME host binding")
        home = args.windows_home.absolute()
        backup = args.backup.absolute()
        if home.resolve() != home or not home.is_dir():
            raise ValueError("Supply the existing, unlinked Windows user home")
        if backup.resolve() != backup or any((parent / ".git").exists() for parent in backup.parents):
            raise ValueError("Keep the backup at an unlinked path outside Git")
        roots = {"windows-home": home}
        if args.sysctl_dir is not None:
            directory = args.sysctl_dir.absolute()
            if directory.resolve() != directory or not directory.is_dir():
                raise ValueError("Supply the existing, unlinked sysctl directory")
            roots["sysctl"] = directory
        if args.action == "rollback":
            rollback(roots, backup)
        else:
            config = checked_path(home, ".wslconfig")
            if config.exists() and not config.is_file():
                raise ValueError("Expected a regular .wslconfig file")
            original = config.read_bytes() if config.exists() else b""
            payload = {("windows-home", ".wslconfig"): render(original)}
            if "sysctl" in roots:
                target = checked_path(roots["sysctl"], SYSCTL.name)
                desired = SYSCTL.read_bytes()
                if target.exists():
                    if not target.is_file() or target.read_bytes().replace(b"\r\n", b"\n") != desired:
                        raise ValueError("Existing HOME sysctl drop-in differs from the profile")
                else:
                    payload["sysctl", SYSCTL.name] = desired
            apply(roots, backup, payload, dry_run=args.action == "plan")
    except (OSError, ValueError) as error:
        parser.exit(1, f"HOME WSL resources: {error}\n")


if __name__ == "__main__":
    main()
