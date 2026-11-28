#!/usr/bin/env python3
"""Inspect one leftover Docker Desktop completion link; deletion is opt-in."""

import argparse
import os
import stat
import subprocess
from pathlib import Path

DIRECTORY = Path("/usr/share/zsh/vendor-completions")
TARGET = "/mnt/wsl/docker-desktop/cli-tools/usr/share/zsh/vendor-completions/_docker"


def cleanup(directory: Path, apply: bool = False) -> str:
    """Only remove the root-owned, unowned duplicate of the known vendor link."""
    backup = directory / "_docker.broken-backup"
    main = directory / "_docker"
    if not backup.is_symlink() and not backup.exists():
        return "Backup absent; no changes."
    identities = {}
    for path in (main, backup):
        info = path.lstat()
        if (
            not stat.S_ISLNK(info.st_mode)
            or info.st_uid != 0
            or os.readlink(path) != TARGET
        ):
            raise ValueError(f"Refusing unexpected owner/type/target: {path}")
        identities[path] = info
        owned = subprocess.run(
            ["dpkg-query", "-S", str(path)], capture_output=True, text=True, check=False
        )
        if owned.returncode != 1 or owned.stdout.strip():
            raise ValueError(
                f"Refusing package-owned link or uncertain ownership: {path}"
            )
    if not apply:
        return f"Would unlink only {backup}; rerun with sudo and --apply."
    if os.geteuid() != 0:
        raise PermissionError("--apply requires sudo/root.")
    for path, before in identities.items():
        after = path.lstat()
        if (before.st_dev, before.st_ino, before.st_ctime_ns) != (
            after.st_dev,
            after.st_ino,
            after.st_ctime_ns,
        ):
            raise ValueError(f"Link changed during inspection: {path}")
    backup.unlink()
    return f"Removed {backup}; preserved {main}."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.apply and args.dry_run:
        parser.error("--apply and --dry-run are mutually exclusive")
    try:
        print(cleanup(DIRECTORY, args.apply))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
