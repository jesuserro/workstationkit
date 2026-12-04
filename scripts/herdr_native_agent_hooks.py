#!/usr/bin/env python3
"""Opt-in, additive Cursor hook installation for native Herdr Agents status."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shlex
import stat
import tempfile

EVENTS = ("sessionStart", "beforeSubmitPrompt", "stop", "sessionEnd")
HELPER_MARKER = "native_agent_status.py"
MAX_CONFIG = 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode()


def atomic_write(path, data, mode=0o600):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_bytes(path):
    return path.read_bytes() if path.exists() else None


def load_config(path):
    if path.is_symlink():
        raise ValueError("Cursor hooks must not be a symlink.")
    before = read_bytes(path)
    if before is None:
        return None, {"version": 1, "hooks": {}}
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or len(before) > MAX_CONFIG:
        raise ValueError("Expected a small regular Cursor hooks file owned by the current user.")
    try:
        config = json.loads(before)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Cursor hooks are not valid JSON.") from error
    if not isinstance(config, dict) or config.get("version") != 1 or not isinstance(config.get("hooks"), dict):
        raise ValueError("Expected Cursor hooks schema version 1.")
    for event, entries in config["hooks"].items():
        if not isinstance(event, str) or not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            raise ValueError("Expected each Cursor hook event to contain an array of objects.")
    return before, config


def command(helper, event):
    return f"python3 {shlex.quote(str(helper))} cursor {event}"


def merge_config(config, helper):
    expected = {event: command(helper, event) for event in EVENTS}
    for event, entries in config["hooks"].items():
        own_commands = 0
        for entry in entries:
            value = entry.get("command")
            if not isinstance(value, str):
                continue
            if HELPER_MARKER in value:
                own_commands += 1
                if event not in expected or value != expected[event]:
                    raise ValueError("A different WorkstationKit Cursor hook is installed; roll it back before changing paths.")
            if HELPER_MARKER not in value and any(marker in value for marker in (
                "7501", "herdr-desktop-status", "herdr-cursor-status",
            )):
                raise ValueError("A possible native Cursor OSC hook already exists; refusing duplicate status writers.")
        if own_commands > 1:
            raise ValueError("Duplicate WorkstationKit Cursor hooks already exist; refusing another writer.")

    merged = copy.deepcopy(config)
    added = 0
    present = 0
    for event, value in expected.items():
        entries = merged["hooks"].setdefault(event, [])
        if any(entry.get("command") == value for entry in entries):
            present += 1
            continue
        # Existing entries, including the legacy HERDR_ENV TUI hook, stay in
        # their original order. The native HC_* adapter is only appended.
        entries.append({"command": value, "timeout": 5})
        added += 1
    return merged, added, present


def validate_helper(helper):
    if helper.name != HELPER_MARKER or not helper.is_absolute() or helper.is_symlink() or not helper.is_file():
        raise ValueError("Use an absolute, regular native_agent_status.py helper installed by the WSK profile.")


def validate_backup(backup, target):
    if backup.exists() or backup.is_symlink():
        raise ValueError("Choose a new hook backup directory.")
    if backup == target or backup in target.parents or target in backup.parents:
        raise ValueError("Keep the hook backup separate from the hooks file.")


def install(target, helper, backup, dry_run):
    target = target.absolute()
    helper = helper.absolute()
    backup = backup.absolute()
    validate_helper(helper)
    before, config = load_config(target)
    merged, added, present = merge_config(config, helper)
    print(f"Cursor hooks: {added} to add, {present} already present; existing entries preserved.")
    if dry_run or not added:
        return
    validate_backup(backup, target)
    after = json_bytes(merged)
    mode = stat.S_IMODE(target.stat().st_mode) if before is not None else 0o600
    backup.mkdir(mode=0o700, parents=True)
    if stat.S_IMODE(backup.stat().st_mode) & 0o077:
        raise ValueError("The hook backup directory must be owner-only.")
    if before is not None:
        atomic_write(backup / "before.json", before)
    atomic_write(backup / "manifest.json", json_bytes({
        "version": 1,
        "target": str(target),
        "before_sha256": digest(before),
        "after_sha256": digest(after),
        "mode": mode,
    }))
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if read_bytes(target) != before:
        raise ValueError("Cursor hooks changed during installation; no write attempted.")
    atomic_write(target, after, mode)
    print(f"Installed additive Cursor hooks. Rollback backup: {backup}")


def private_file(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("Expected an owner-only regular hook backup file.")


def rollback(target, backup):
    target = target.absolute()
    backup = backup.absolute()
    if backup.is_symlink() or not backup.is_dir() or stat.S_IMODE(backup.stat().st_mode) & 0o077:
        raise ValueError("Expected an owner-only hook backup directory.")
    manifest_path = backup / "manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("Hook backup manifest must not be a symlink.")
    private_file(manifest_path)
    manifest = json.loads(manifest_path.read_bytes())
    if manifest.get("version") != 1 or manifest.get("target") != str(target):
        raise ValueError("Hook backup belongs to a different target.")
    after = read_bytes(target)
    if digest(after) != manifest.get("after_sha256"):
        raise ValueError("Cursor hooks changed since installation; refusing to overwrite them.")
    before_hash = manifest.get("before_sha256")
    if before_hash is None:
        target.unlink(missing_ok=True)
    else:
        before_path = backup / "before.json"
        if before_path.is_symlink():
            raise ValueError("Hook backup content must not be a symlink.")
        private_file(before_path)
        before = before_path.read_bytes()
        if digest(before) != before_hash:
            raise ValueError("Hook backup content is damaged.")
        atomic_write(target, before, manifest["mode"])
    print("Restored the exact pre-install Cursor hooks.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "apply", "rollback"))
    parser.add_argument("--hooks", required=True, type=Path, help="Explicit Cursor hooks.json path")
    parser.add_argument("--helper", type=Path, help="Absolute WSK-profile native_agent_status.py path")
    parser.add_argument("--backup", type=Path, help="New owner-only backup directory")
    args = parser.parse_args(argv)
    try:
        if args.action == "rollback":
            if args.backup is None:
                parser.error("--backup is required for rollback")
            rollback(args.hooks, args.backup)
            return
        if args.helper is None or (args.action == "apply" and args.backup is None):
            parser.error("--helper is required; apply also requires --backup")
        install(args.hooks, args.helper, args.backup or args.hooks.with_name("unused-plan-backup"),
                dry_run=args.action == "plan")
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.exit(1, f"Herdr Cursor hooks: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
