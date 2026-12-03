#!/usr/bin/env python3
"""Stage and reconcile the opt-in Windows Herdr App profile from WSL."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tarfile
import tempfile

ASSETS = Path(__file__).resolve().parents[1] / "config/windows/herdr-app"
LAYOUTS = ("capacity", "metro", "supervision", "mission-control")
CAPACITY_LABS = ("operations-lab", "git-history-lab")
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
        mods = source / (pin["mods"] if "mods" in pin else mods_paths[key])
        for file in sorted(mods.rglob("*")):
            if not file.is_file() or ("mods" in pin and file.name in {".gitignore", "settings.example.json"}):
                continue
            data = file.read_bytes()
            if file.suffix == ".js":
                data = data.replace(b"@WSL_APP_ROOT@", json.dumps(str(app_root)).encode())
                data = data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode())
            payload["mods/" + file.relative_to(mods).as_posix()] = data
        for notice in ("LICENSE", "NOTICE.md", "THIRD_PARTY_NOTICES.md"):
            if (source / notice).is_file():
                payload[f"workstationkit-licenses/{key}/{notice}"] = (source / notice).read_bytes()

    for name in (*LAYOUTS, *CAPACITY_LABS):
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
        if kind == "app" and relative == "settings.json":
            validate_baseline_settings(before)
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


CAPACITY_USAGE_MODS = {
    "usage-bar": ("main.js", "mod.json", "collect.py", "tokens.svg"),
    "opencode-usage": (
        "main.js", "mod.json", "collect.py", "collect_claude.py", "format.js",
        "go-quota.mjs", "go-providers.mjs", "claude.svg", "gauge.svg", "opencode.svg",
        "refresh.svg",
    ),
    "opencode-usage-detail": ("main.js", "mod.json", "format.js"),
}


def layout_mods(value):
    if isinstance(value, dict):
        if isinstance(value.get("mod"), str):
            yield value["mod"]
        for item in value.values():
            yield from layout_mods(item)
    elif isinstance(value, list):
        for item in value:
            yield from layout_mods(item)


def approved_capacity(app):
    inventory = json.loads((ASSETS / "capacity-static.json").read_bytes())
    paths = ["keys.json", "settings.json", *(f"layouts/{name}.json" for name in LAYOUTS)]
    files = {}

    def required(relative):
        target = checked_path(app, relative)
        if not target.is_file() or target.stat().st_size > 4 * 1024 * 1024:
            raise ValueError(f"Missing or incompatible static asset: {relative}")
        content = target.read_bytes()
        if not content:
            raise ValueError(f"Empty static asset: {relative}")
        files[relative] = digest(content)
        return content

    for relative in paths:
        if not isinstance(json.loads(required(relative)), dict):
            raise ValueError(f"Expected a JSON object in {relative}")
    capacity = json.loads(required("layouts/capacity.json"))
    layout_dependencies = set(layout_mods(capacity))
    if not {"usage-bar", "opencode-usage"} <= layout_dependencies:
        raise ValueError("Capacity must include both approved usage rows.")
    # Only the approved Capacity layout may select mod directories for inspection.
    native = inventory["native"]
    new_mods = inventory["capacity"]
    expanded = bool(layout_dependencies & new_mods.keys())
    if expanded and not new_mods.keys() <= layout_dependencies:
        raise ValueError("Capacity must include all four delivery and monitor mods.")
    if layout_dependencies - native.keys() - CAPACITY_USAGE_MODS.keys() - new_mods.keys():
        raise ValueError("Capacity refers to mods outside the preservation allowlist.")
    if expanded:
        for name in CAPACITY_LABS:
            relative = f"layouts/{name}.json"
            if checked_path(app, relative).exists() and not isinstance(json.loads(required(relative)), dict):
                raise ValueError(f"Expected a JSON object in {relative}")
    for name in layout_dependencies & native.keys():
        # App-shipped mods can be supplied internally. Fingerprint local overrides.
        if checked_path(app, f"mods/{name}").exists():
            sources = native[name] if expanded else ("main.js", "mod.json")
            for source in sources:
                relative = f"mods/{name}/{source}"
                if source in ("main.js", "mod.json") or checked_path(app, relative).exists():
                    required(relative)
    embedded = {**CAPACITY_USAGE_MODS, **new_mods} if expanded else CAPACITY_USAGE_MODS
    for name, sources in embedded.items():
        for source in sources:
            required(f"mods/{name}/{source}")
        metadata = json.loads(required(f"mods/{name}/mod.json"))
        if not isinstance(metadata, dict) or metadata.get("place") != "none":
            raise ValueError(f"Incompatible embedded mod: {name}")

    usage = required("mods/usage-bar/main.js")
    opencode = required("mods/opencode-usage/main.js")
    if not all(marker in usage for marker in (
        b'"codex"', b'"cursor"', b'"openai"', b'"openai-codex"', b'"opencode-go"',
        b'"auth"', b'"check"', b'"--no-refresh"', b'"--json"',
    )) or b'"--credentials"' in usage or b"'--credentials'" in usage:
        raise ValueError("Usage Bar lacks the approved provider and Pi status markers.")
    if not all(marker in opencode for marker in (b"go-quota.mjs", b"providerChip", b"collect_claude.py")):
        raise ValueError("OpenCode Usage lacks the local fallback or separate provider chips.")
    return files


def preserve(app, manifest, verify):
    path = checked_path(manifest.parent.resolve(), manifest.name)
    in_checkout = any(
        (parent / ".git").is_file() or (parent / ".git/HEAD").is_file()
        for parent in path.parents
    )
    if path.is_relative_to(app) or in_checkout:
        raise ValueError("Keep the private manifest outside the App home and Git checkouts.")
    snapshot = {"version": 1, "app_root": str(app), "sha256": approved_capacity(app)}
    if verify:
        if not path.is_file() or stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ValueError("Expected a private manifest readable only by its owner.")
        saved = json.loads(path.read_bytes())
        if saved != snapshot:
            raise ValueError("Preservation verification failed: static assets or App root changed.")
        print(f"Verified {len(snapshot['sha256'])} static assets.")
        return
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(json_bytes(snapshot))
    print(f"Recorded {len(snapshot['sha256'])} static hashes in a private manifest.")


def restore_capacity(snapshot, app, backup, dry_run):
    # The operator supplies a trusted, owner-only snapshot and its original manifest.
    if snapshot.is_relative_to(app) or app.is_relative_to(snapshot):
        raise ValueError("Keep the snapshot and destination separate.")
    if any(backup.is_relative_to(root) or root.is_relative_to(backup) for root in (snapshot, app)):
        raise ValueError("Keep the backup separate from the snapshot and destination.")
    for target in (app, backup):
        if any((parent / ".git").exists() for parent in (target, *target.parents)):
            raise ValueError("Keep private snapshot files outside Git checkouts.")

    manifest = checked_path(snapshot, "manifest.json")
    for path in (snapshot, manifest):
        if path.stat().st_uid != os.getuid() or stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ValueError("Expected an owner-only snapshot and manifest.")
    if not manifest.is_file():
        raise ValueError("Expected a regular snapshot manifest.")
    record = json.loads(manifest.read_bytes())
    if not isinstance(record, dict) or record.get("version") != 1 or record.get("layout") != "capacity":
        raise ValueError("Expected a version 1 Capacity snapshot manifest.")
    hashes = record.get("static_sha256")
    if not isinstance(hashes, dict):
        raise ValueError("Missing snapshot hashes.")

    source = checked_path(snapshot, "app")
    paths = set(approved_capacity(source))
    labs = (*CAPACITY_LABS, "timeline-lab")
    paths.update(f"layouts/{name}.json" for name in labs)
    inventory = json.loads((ASSETS / "capacity-static.json").read_bytes())
    paths.update(f"mods/{name}/{file}" for name, files in inventory["timeline"].items() for file in files)
    # Detect missing overrides as well as edited ones, even if a whole mod directory was lost.
    for name, files in inventory["native"].items():
        paths.update(relative for file in files if (relative := f"mods/{name}/{file}") in hashes)

    payload = {}
    for relative in sorted(paths):
        destination = checked_path(app, relative)
        if destination.exists() and not destination.is_file():
            raise ValueError(f"Expected a regular destination file: {relative}")
        path = checked_path(source, relative)
        if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError(f"Missing or incompatible snapshot asset: {relative}")
        content = path.read_bytes()
        if digest(content) != hashes.get(relative):
            raise ValueError(f"Snapshot hash mismatch: {relative}")
        payload["app", relative] = content
    validate_baseline_settings(payload["app", "settings.json"])
    apply({"app": app}, backup, payload, dry_run)


def require_clean_baseline(app):
    capacity = read(checked_path(app, "layouts/capacity.json"))
    fallback = checked_path(app, "mods/opencode-usage/go-quota.mjs")
    if fallback.exists() or (capacity and "usage-bar" in layout_mods(json.loads(capacity))):
        raise ValueError("Installed personal Capacity detected. Use adopt and verify-adoption.")
    validate_baseline_settings(read(checked_path(app, "settings.json")))


def validate_baseline_settings(settings):
    if settings is None:
        return
    # Clean-install rollback may save existing settings. Only allow the static
    # preference schema, including the values of its two nonnumeric settings.
    values = json.loads(settings)
    supported = json.loads((ASSETS / "settings.json").read_bytes())
    if not isinstance(values, dict) or any(
        key not in supported
        or (type(value) not in (int, float) if type(supported[key]) is float
            else type(value) is not type(supported[key]))
        or (key == "appearance" and value not in ("light", "dark", "system"))
        or (key == "sounds" and (set(value) - {"enabled"} or type(value.get("enabled")) is not bool))
        for key, value in values.items()
    ):
        raise ValueError("Existing settings are outside the clean-install profile schema.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("dry-run", "apply", "rollback", "adopt", "verify-adoption",
                                           "restore-dry-run", "restore"))
    parser.add_argument("--app-root", required=True, type=Path)
    parser.add_argument("--start-menu", type=Path)
    parser.add_argument("--snapshot", type=Path, help="Private approved snapshot directory")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--manifest", type=Path, help="Private hash-only adoption record")
    parser.add_argument("--wsl-machine", help="Exact machine name reported by Herdr App")
    parser.add_argument("--sources", type=Path, help="Local Git clones named by sources.json keys")
    parser.add_argument("--keep-usage-bar", action="store_true", help="Keep slots for a separately supplied Usage Bar")
    args = parser.parse_args()
    app = args.app_root.resolve()
    try:
        if args.action in ("adopt", "verify-adoption"):
            if args.manifest is None:
                parser.error("--manifest is required for adoption.")
            preserve(app, args.manifest, verify=args.action == "verify-adoption")
            return
        if args.action in ("restore-dry-run", "restore"):
            if args.snapshot is None or args.backup is None:
                parser.error("--snapshot and --backup are required for restoration.")
            restore_capacity(args.snapshot.resolve(), app, args.backup.resolve(),
                             dry_run=args.action == "restore-dry-run")
            return
        if args.action == "rollback" and args.start_menu is None and args.backup is not None:
            rollback({"app": app}, args.backup.resolve())
            return
        if args.start_menu is None or args.backup is None:
            parser.error("--start-menu and --backup are required for the clean-install profile.")
        menu = args.start_menu.resolve()
        roots = {"app": app, "menu": menu}
        backup = args.backup.resolve()
        if app.is_relative_to(menu) or menu.is_relative_to(app):
            raise ValueError("App and Start menu directories must be separate.")
        if args.action == "rollback":
            rollback(roots, backup)
            return
        require_clean_baseline(app)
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
