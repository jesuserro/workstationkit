#!/usr/bin/env python3
"""Stage and reconcile the opt-in Windows Herdr App profile from WSL."""

import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile

ASSETS = Path(__file__).resolve().parents[1] / "config/windows/herdr-app"
LAYOUTS = ("capacity", "metro", "supervision", "mission-control")
LAUNCHERS = ("Herdr - Capacity.cmd", "Herdr-Capacity.ps1")


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", *args], timeout=120)


def retrieve(stage, pin, local):
    stage.mkdir()
    with tempfile.TemporaryDirectory() as temporary:
        repo = local
        if repo is None:
            repo = Path(temporary)
            git("-C", repo, "init", "--bare", "--quiet")
            git("-C", repo, "fetch", "--quiet", "--depth=1", pin["url"], pin["revision"])
        archive = git("-C", repo, "archive", pin["revision"], *pin["paths"])
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            for entry in files:
                path = PurePosixPath(entry.name)
                if path.is_absolute() or ".." in path.parts or "\\" in entry.name:
                    raise ValueError(f"Unsafe archive path: {entry.name}")
                if entry.isdir():
                    continue
                if not entry.isfile():
                    raise ValueError(f"Unsupported archive entry: {entry.name}")
                stream = files.extractfile(entry)
                assert stream is not None
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(stream.read())


def transform_layout(node, usage_bar):
    if "children" in node:
        node["children"] = [
            child for child in node["children"]
            if usage_bar or child.get("content", {}).get("mod") != "usage-bar"
        ]
        for child in node["children"]:
            transform_layout(child, usage_bar)


def render(stage, app_root, machine, local, usage_bar):
    pins = json.loads((ASSETS / "sources.json").read_text())
    payload = {}
    mods_paths = {
        "metro": "mods",
        "over9k": "over9k-sidebar/mods",
        "opencode": "mods",
        "mission": "mission-control-github/mods",
    }
    for key, pin in pins.items():
        source = stage / key
        retrieve(source, pin, local.get(key))
        patches = sorted((ASSETS / "patches").glob(f"{key}-*.patch"))
        if patches:
            git("-C", source, "apply", "--", *patches)
        for file in sorted((source / mods_paths[key]).rglob("*")):
            if file.is_file():
                data = file.read_bytes()
                if file.suffix == ".js":
                    data = data.replace(b"@WSL_APP_ROOT@", json.dumps(str(app_root)).encode())
                    data = data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode())
                payload["mods/" + file.relative_to(source / mods_paths[key]).as_posix()] = data
        for notice in ("LICENSE", "NOTICE.md"):
            if (source / notice).is_file():
                payload[f"workstationkit-licenses/{key}/{notice}"] = (source / notice).read_bytes()

    for name in LAYOUTS:
        relative = f"layouts/{name}.json"
        source = stage / "metro" if name == "metro" else ASSETS
        layout = json.loads((source / relative).read_text())
        if name == "metro":
            layout["titlebar"] = "system"
            layout.pop("preview", None)
            for mod in ("changes", "files"):
                layout["children"].append({
                    "id": f"metro-{mod}-panel", "type": "block",
                    "content": {"mod": mod}, "size": {"px": 368},
                })
        transform_layout(layout, usage_bar)
        payload[relative] = json_bytes(layout)
    for name in ("keys.json", "settings.json"):
        payload[name] = (ASSETS / name).read_bytes()
    return payload


def checked_path(root, relative):
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or "\\" in relative:
        raise ValueError(f"Unsafe profile path: {relative}")
    target = root
    for part in path.parts:
        target = target / part
        if target.is_symlink() or target.resolve() != target:
            raise ValueError(f"Linked profile path: {target}")
    return target


def read(target):
    return target.read_bytes() if target.exists() else None


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def write(target, data):
    if data is None:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(data)
        temp.replace(target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def apply(roots, backup, payload, dry_run):
    if backup.exists() or backup.is_symlink():
        raise ValueError("Choose a new backup directory for this operation.")
    if any(backup.is_relative_to(root) for root in roots.values()):
        raise ValueError("Keep the backup outside the managed directories.")
    changes = []
    for (kind, relative), after in sorted(payload.items()):
        target = checked_path(roots[kind], relative)
        before = read(target)
        if before == after:
            continue
        print(f"{'create' if before is None else 'replace'} {kind}/{relative}")
        changes.append((kind, relative, target, before, after))

    if dry_run or not changes:
        return
    backup.mkdir(mode=0o700, parents=True)
    entries = []
    for index, (kind, relative, _, before, after) in enumerate(changes):
        if before is not None:
            write(backup / str(index), before)
        entries.append([kind, relative, digest(before), digest(after)])
    write(backup / "manifest.json", json_bytes({
        "roots": {name: str(path) for name, path in roots.items()}, "entries": entries,
    }))
    print(f"Rollback backup: {backup}", flush=True)
    for _, _, target, before, after in changes:
        if read(target) != before:
            raise ValueError(f"Concurrent profile edit: {target}")
        write(target, after)


def rollback(roots, backup):
    manifest = json.loads(checked_path(backup, "manifest.json").read_bytes())
    if manifest["roots"] != {name: str(path) for name, path in roots.items()}:
        raise ValueError("Backup belongs to different target directories.")
    changes = []
    for index, (kind, relative, before, after) in enumerate(manifest["entries"]):
        target = checked_path(roots[kind], relative)
        current = digest(read(target))
        if current == before:
            continue
        if current != after:
            raise ValueError(f"Changed since apply: {target}")
        saved = read(checked_path(backup, str(index))) if before is not None else None
        if digest(saved) != before:
            raise ValueError(f"Missing or damaged backup for {target}")
        changes.append((target, after, saved))
    for target, after, saved in changes:
        if digest(read(target)) != after:
            raise ValueError(f"Concurrent profile edit: {target}")
        write(target, saved)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("dry-run", "apply", "rollback"))
    parser.add_argument("--app-root", required=True, type=Path)
    parser.add_argument("--start-menu", required=True, type=Path)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--wsl-machine", help="Exact machine name reported by Herdr App")
    parser.add_argument("--sources", type=Path, help="Local Git clones named by sources.json keys")
    parser.add_argument("--keep-usage-bar", action="store_true", help="Keep slots for a separately supplied Usage Bar")
    args = parser.parse_args()
    roots = {"app": args.app_root.resolve(), "menu": args.start_menu.resolve()}
    backup = args.backup.resolve()
    try:
        app, menu = roots["app"], roots["menu"]
        if app.is_relative_to(menu) or menu.is_relative_to(app):
            raise ValueError("App and Start menu directories must be separate.")
        if args.action == "rollback":
            rollback(roots, backup)
            return
        if not args.wsl_machine or not args.wsl_machine.strip() or not re.fullmatch(r"[^\x00-\x1f]{1,128}", args.wsl_machine):
            raise ValueError("Supply the exact Herdr WSL machine name.")
        if args.keep_usage_bar and not checked_path(roots["app"], "mods/usage-bar/mod.json").is_file():
            raise ValueError("The separately supplied Usage Bar is missing.")
        keys = json.loads((ASSETS / "sources.json").read_text())
        local = {key: args.sources / key for key in keys} if args.sources else {}
        with tempfile.TemporaryDirectory() as temporary:
            payload = {("app", name): data for name, data in
                       render(Path(temporary), roots["app"], args.wsl_machine, local, args.keep_usage_bar).items()}
            payload.update({("menu", name): (ASSETS / name).read_bytes() for name in LAUNCHERS})
            apply(roots, backup, payload, dry_run=args.action == "dry-run")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Herdr profile: {error}\n")


if __name__ == "__main__":
    main()
