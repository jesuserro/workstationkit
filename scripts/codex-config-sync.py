#!/usr/bin/env python3
"""Materialize Codex's declarative template without discarding hook trust."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import tomllib
from pathlib import Path


HOOK_STATE = re.compile(
    r"(?ms)^(?:\[hooks\.state\]|\[hooks\.state\.[^\r\n\]]+\]).*?(?=^\[|\Z)"
)
NIX_STORE = Path("/nix/store")


def _hook_state(text: str) -> str:
    """Return Codex's mutable hook-state tables, without inspecting their values."""

    return "".join(HOOK_STATE.findall(text))


def _backup_path(target: Path) -> Path:
    return target.with_name(f"{target.name}.pre-codex-sync")


def _is_under_nix_store(path: Path) -> bool:
    """True only for paths whose resolved location is under /nix/store."""

    try:
        resolved = path if path.is_absolute() else path.resolve()
        resolved.relative_to(NIX_STORE)
        return True
    except (ValueError, OSError):
        return False


def _path_is_inside_nix_store(path: Path) -> bool:
    """True when the path itself (not a HOME symlink) lives under /nix/store."""

    absolute = path if path.is_absolute() else Path(os.path.abspath(path))
    try:
        absolute.relative_to(NIX_STORE)
        return True
    except ValueError:
        return False


def is_nix_store_symlink(path: Path) -> bool:
    """Detect a symlink whose ultimate existing target is under /nix/store.

    Distinct from ordinary mutable files, missing paths, non-store symlinks,
    and lookalike directories such as ``$TMP/nix/store/...``.
    """

    if not path.is_symlink():
        return False
    try:
        ultimate = path.resolve(strict=True)
    except (FileNotFoundError, OSError):
        return False
    return _is_under_nix_store(ultimate)


def _refuse_store_target(target: Path) -> None:
    """Refuse any sync/rollback whose operational path is inside /nix/store."""

    if _path_is_inside_nix_store(target):
        raise ValueError("refusing write into /nix/store")


def _write_atomic(target: Path, content: str) -> None:
    _refuse_store_target(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), 0o600)
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    if target.is_symlink() or _is_under_nix_store(target.resolve()):
        raise RuntimeError("refusing result that remains store-backed")


def _save_backup(target: Path, backup: Path) -> None:
    if backup.exists() or backup.is_symlink():
        backup.unlink()
    if target.is_symlink():
        backup.symlink_to(os.readlink(target))
        return
    shutil.copy2(target, backup)
    os.chmod(backup, 0o600)


def _merge_declarative(declarative: str, existing: str) -> str:
    # Local exact-path decisions override template decisions, including distrust.
    # Preserve trust levels only; other mutable settings retain the existing contract.
    local_projects = tomllib.loads(existing).get("projects", {})
    template_projects = tomllib.loads(declarative).get("projects", {})
    for path, settings in local_projects.items():
        level = settings.get("trust_level")
        if level is None:
            continue
        if not Path(path).is_absolute() or level not in {"trusted", "untrusted"}:
            raise ValueError("local project trust must use an absolute path and a known trust level")
        header = f"[projects.{json.dumps(path, ensure_ascii=False)}]"
        if path in template_projects:
            # The managed template uses one direct trust table per exact path.
            pattern = re.compile(r"(?ms)^" + re.escape(header) + r".*?(?=^\[|\Z)")
            replacement = pattern.sub(lambda _: header + f'\ntrust_level = "{level}"\n\n', declarative)
            if replacement == declarative and template_projects[path].get("trust_level") != level:
                raise ValueError("template project trust table is not in the supported direct form")
            declarative = replacement
        else:
            declarative = declarative.rstrip() + f'\n\n{header}\ntrust_level = "{level}"\n'
    preserved = _hook_state(existing)
    merged = declarative.rstrip() + "\n"
    if preserved:
        merged += "\n" + preserved.rstrip() + "\n"
    tomllib.loads(merged)  # Fail closed before any operational config write.
    return merged


def _read_recoverable_text(path: Path) -> str:
    """Read UTF-8 text when present; non-text store payloads yield no hook state."""

    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ""


def _migrate_store_symlink(template: Path, target: Path, declarative: str) -> str:
    """Replace a Home Manager store symlink with a mutable operational file."""

    _refuse_store_target(target)
    existing = _read_recoverable_text(target)
    backup = _backup_path(target)
    _save_backup(target, backup)
    _write_atomic(target, _merge_declarative(declarative, existing))
    return "migrated"


def rollback(target: Path) -> str:
    """Restore the pre-sync symlink or file from the recorded backup."""

    _refuse_store_target(target)
    backup = _backup_path(target)
    if not backup.exists() and not backup.is_symlink():
        raise FileNotFoundError(f"missing rollback backup: {backup}")
    if target.exists() or target.is_symlink():
        target.unlink()
    if backup.is_symlink():
        target.symlink_to(os.readlink(backup))
    else:
        shutil.copy2(backup, target)
        os.chmod(target, 0o600)
    return "rolled-back"


def sync(template: Path, target: Path, update: bool) -> str:
    _refuse_store_target(target)
    declarative = template.read_text(encoding="utf-8")
    if is_nix_store_symlink(target):
        return _migrate_store_symlink(template, target, declarative)
    if not target.exists() and not target.is_symlink():
        _write_atomic(target, declarative)
        return "initialized"
    if not update:
        return "preserved"

    existing = target.read_text(encoding="utf-8")
    backup = _backup_path(target)
    _save_backup(target, backup)
    _write_atomic(target, _merge_declarative(declarative, existing))
    return "updated"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--template", type=Path, required=False)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    if args.rollback:
        print(rollback(args.target))
        return 0
    if args.template is None:
        parser.error("--template is required unless --rollback is set")
    print(sync(args.template, args.target, args.update))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
