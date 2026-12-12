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
HEC = ASSETS / "hec"
HEC_LAYOUTS = ("capacity", "metro", "mission-control", "herdr-powertools", "herdr-t3",
               "board", "resource-economy", "knowledge", "operations-lab")
LAYOUTS = ("capacity", "metro", "supervision", "mission-control")
CAPACITY_LABS = ("operations-lab", "git-history-lab")
LAUNCHERS = ("Herdr - Capacity.cmd", "Herdr-Capacity.ps1")
LOCAL_CI = "local-ci"
NOTIFIER_FILES = ("Herdr-LocalCI-Notifier.ps1", "Herdr-LocalCI-Notifier.cmd")
DISTRO = re.compile(r"[A-Za-z0-9._-]{1,64}")
# Previous WSK-patched sources and the approved compact Git Graph mod manifest.
GIT_ECONOMY_BASELINE = {
    "mods/git-graph/graph.js": {
        "982efb77d1cd329886e17680d8f08c3b7074cbfabe4374f9ff472f4d5b8ae624",
        "6846ceba5c56b81d1b21d36de881508b684067abedcfcffcb3792f421ce36bf7",
        "2931408144bd16956e9d7c66dd27e3cd3465596b1d01069f8939d77e5c6331fc",
        "d24179fa50eedc805265965d1307d26ee7ed24a55ff9d11542d331d070d3ebd1",
        "a5d71962b8f2b67e2dfb519b6ca006489d677fd25ecacafb5f26e13a34cc8b59",
    },
    "mods/git-graph/execute.js": {"54caaa53f33f2cb0fb761c573514842a23884554b82187a4fcacd1b7facd28fc"},
    "mods/git-graph/mod.json": {"33c61034862bc24f93c6d362614d5fd572699b50b31bf5d3136d03a0a58d3aaf"},
    "mods/git-panel/main.js": {
        "0cb04de031e15f24d6abe5712dbc79408e53893a1ae9eb8c10add62cbb79fea4",
        "e1b364cacf01aec4a1e2482e130fb8bf39dc961f0898fb4d0e43ec0d20df77c1",
    },
}


def verify_git_economy_baseline(app, payload):
    for relative, candidate in sorted(payload.items()):
        if not relative.startswith(("mods/git-graph/", "mods/git-panel/")):
            continue
        existing = read(checked_path(app, relative))
        if existing is None:
            continue
        normalized = existing.replace(b"\r\n", b"\n")
        if normalized != candidate.replace(b"\r\n", b"\n") and digest(normalized) not in GIT_ECONOMY_BASELINE.get(relative, ()):
            raise ValueError(f"Unadopted Git mod drift: {relative}")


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


def bind(data, app_root, machine):
    data = data.replace(b"@WSL_APP_ROOT@", json.dumps(str(app_root)).encode())
    return data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode())


def local_ci_inventory():
    return json.loads((ASSETS / "capacity-static.json").read_bytes())[LOCAL_CI][LOCAL_CI]


def local_ci_mod(app_root, machine):
    """WorkstationKit-owned Local CI mod (read-only panel and collector) for the App."""
    folder = ASSETS / "mods" / LOCAL_CI
    return {f"mods/{LOCAL_CI}/{name}": bind((folder / name).read_bytes(), app_root, machine)
            for name in local_ci_inventory()}


def notifier_payload(app_root, distro):
    """Windows host notifier files and the configuration binding them to the WSL collector."""
    if not DISTRO.fullmatch(distro):
        raise ValueError("Supply a plain WSL distribution name for the notifier.")
    config = {"distro": distro, "collector": f"{app_root}/mods/{LOCAL_CI}/collect.py", "interval_seconds": 10}
    payload = {name: (ASSETS / "local-ci-notifier" / name).read_bytes() for name in NOTIFIER_FILES}
    payload["notifier.json"] = json_bytes(config)
    return payload


def local_ci_block():
    capacity = json.loads((ASSETS / "layouts/capacity.json").read_bytes())
    return next(node for node in iter_nodes(capacity) if node.get("content", {}).get("mod") == LOCAL_CI)


def iter_nodes(node):
    yield node
    for child in node.get("children", []):
        yield from iter_nodes(child)


def add_local_ci(layout):
    """Insert the Local CI block directly after Agents; replace a stale copy. Nothing else changes."""
    lists = next((node for node in iter_nodes(layout) if node.get("id") == "sidebar-lists"), None)
    if lists is None:
        raise ValueError("Capacity has no sidebar lists to extend.")
    children = [child for child in lists["children"] if child.get("content", {}).get("mod") != LOCAL_CI]
    names = [child.get("content", {}).get("mod") for child in children]
    agent_mods = [name for name in names if name in ("agents", "wsk-agents")]
    if len(agent_mods) != 1 or "pipelines" not in names:
        raise ValueError("Capacity needs its Agents and Pipelines blocks for Local CI placement.")
    at = names.index(agent_mods[0]) + 1
    if names[at] != "pipelines":
        raise ValueError("Capacity places something between Agents and Pipelines; resolve before upgrading.")
    lists["children"] = [*children[:at], local_ci_block(), *children[at:]]
    return layout


def add_layout_selector(layout):
    if any(node.get("id") == "wsk-layout-selector" for node in iter_nodes(layout)):
        return layout
    for parent in iter_nodes(layout):
        for index, tabs in enumerate(parent.get("children", [])):
            if tabs.get("id") != "tabs" or tabs.get("type") != "block":
                continue
            tabs = dict(tabs)
            size = tabs.pop("size")
            parent["children"][index] = {
                "id": "wsk-layout-chrome", "type": "row", "size": size,
                "children": [
                    {"id": "wsk-layout-selector", "type": "block", "size": {"px": 138},
                     "content": {"mod": "wsk-layouts"}},
                    tabs,
                ],
            }
            return layout
    raise ValueError("Expected a tabs block for cockpit layout navigation.")


def cockpit_assets(app, machine):
    payload = {}
    for mod in ("wsk-layouts", "wsk-health"):
        for name in ("main.js", "mod.json"):
            relative = f"mods/{mod}/{name}"
            payload[relative] = bind((ASSETS / relative).read_bytes(), app, machine)
    maintenance = ASSETS.parents[2] / "scripts/maintenance"
    for name in ("storage_health.py", "storage-health.ps1"):
        payload[f"mods/wsk-health/{name}"] = (maintenance / name).read_bytes()
    return payload


def upgrade_cockpit(app, backup, machine, dry_run):
    payload = cockpit_assets(app, machine)
    for name in (*LAYOUTS, *CAPACITY_LABS, "timeline-lab"):
        relative = f"layouts/{name}.json"
        target = checked_path(app, relative)
        if name == "operations-lab":
            target = ASSETS / relative
        elif name == "timeline-lab" and not target.exists():
            continue
        payload[relative] = json_bytes(add_layout_selector(json.loads(target.read_bytes())))
    keys = json.loads(checked_path(app, "keys.json").read_bytes())
    bindings = json.loads((ASSETS / "keys.json").read_bytes())["global"]
    for key in ("ctrl-shift-l", *(f"ctrl-shift-f{n}" for n in range(7, 13))):
        keys.setdefault("global", {})[key] = bindings[key]
    payload["keys.json"] = json_bytes(keys)
    apply({"app": app}, backup, {("app", name): data for name, data in payload.items()}, dry_run)


def synology_assets(app_root, machine):
    # Private configuration opts in and is outside the managed payload.
    mod = "mods/wsk-synology-nas"
    if not checked_path(app_root, f"{mod}/local.json").is_file():
        return {}
    source = HEC / "synology-nas"
    payload = {f"{mod}/{name}": (source / name).read_bytes()
               for name in ("main.js", "mod.json", "probe.py", "List-Nas.ps1")}
    payload[f"{mod}/main.js"] = bind(payload[f"{mod}/main.js"], app_root, machine)
    payload["layouts/synology-nas.json"] = (source / "layout.json").read_bytes()
    return payload


def render(stage, app_root, machine, local, usage_bar, *, reconcile=False):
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
        directories = pin.get("mods", mods_paths.get(key))
        if isinstance(directories, str):
            directories = [directories]
        for directory in directories:
            mods = source / directory
            for file in sorted(mods.rglob("*")):
                if (not file.is_file() or file.name in {".gitignore", "settings.example.json"}
                        or file.name.endswith((".test.js", ".test.mjs"))):
                    continue
                data = file.read_bytes()
                if file.suffix == ".js":
                    data = bind(data, app_root, machine)
                    data = data.replace(b"@WSL_HOME@", json.dumps(str(Path.home())).encode())
                relative = "mods/" + file.relative_to(mods).as_posix()
                if relative in payload:
                    raise ValueError(f"Multiple sources supply {relative}")
                payload[relative] = data
        for notice in ("LICENSE", "NOTICE", "NOTICE.md", "THIRD_PARTY_NOTICES.md"):
            if (source / notice).is_file():
                payload[f"workstationkit-licenses/{key}/{notice}"] = (source / notice).read_bytes()

    for name in (*HEC_LAYOUTS, "supervision", "git-history-lab"):
        if reconcile and name not in HEC_LAYOUTS:
            continue
        relative = f"layouts/{name}.json"
        source = HEC if name in HEC_LAYOUTS else ASSETS
        layout = json.loads((source / relative).read_text())
        transform_layout(layout, usage_bar)
        payload[relative] = json_bytes(add_layout_selector(layout))
    payload.update(cockpit_assets(app_root, machine))
    for file in sorted((HEC / "mods").glob("*/*")):
        data = bind(file.read_bytes(), app_root, machine)
        data = data.replace(b"@WSL_REPO@", json.dumps(str(ASSETS.parents[2])).encode())
        payload[file.relative_to(HEC).as_posix()] = data
    payload.update(synology_assets(app_root, machine))
    folder = ASSETS / "agent-processes"
    original = checked_path(app_root, "mods/agents/main.js").read_bytes()
    payload.update({
        "mods/wsk-agents/main.js": patch_native_agents(original),
        "mods/wsk-agents/mod.json": b'{"place":"none","title":"Agents"}\n',
        "mods/wsk-agents/wsk-fallback.js": (folder / "fallback.js").read_bytes(),
        "mods/wsk-agents/wsk-presence.js": bind((folder / "presence.js").read_bytes(), app_root, machine),
        "mods/wsk-agents/native_agent_status.py": (folder / "native_agent_status.py").read_bytes(),
    })
    payload.update(local_ci_mod(app_root, machine))
    keys = json.loads((HEC / "keys.json").read_bytes())
    if reconcile:
        # Leave an independently managed local OpenCode provider fallback in place.
        if checked_path(app_root, "mods/opencode-usage/go-quota.mjs").is_file():
            payload = {name: data for name, data in payload.items()
                       if not name.startswith("mods/opencode-usage/")}
        current = json.loads(read(checked_path(app_root, "keys.json")) or b"{}")
        for scope, bindings in keys.items():
            if scope in ("layout:omarchy", "mod:over9k-switcher", "terminal"):
                continue
            target = current.setdefault(scope, {})
            for key, value in bindings.items():
                if scope != "global" or value == "mod.open:wsk-layouts" or (
                    value.startswith("layout.switch:") and value.split(":", 1)[1] in HEC_LAYOUTS
                ):
                    target[key] = value
                elif not value.startswith("layout.switch:"):
                    target.setdefault(key, value)
        keys = current
    else:
        payload["settings.json"] = (ASSETS / "settings.json").read_bytes()
    payload["keys.json"] = json_bytes(keys)
    if reconcile:
        verify_git_economy_baseline(app_root, payload)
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
    optional = {**inventory.get(LOCAL_CI, {}), **inventory.get("agents-compat", {}), **inventory["cockpit"]}
    if layout_dependencies - native.keys() - CAPACITY_USAGE_MODS.keys() - new_mods.keys() - optional.keys():
        raise ValueError("Capacity refers to mods outside the preservation allowlist.")
    if expanded:
        for name in CAPACITY_LABS:
            relative = f"layouts/{name}.json"
            if not checked_path(app, relative).exists():
                continue
            lab = json.loads(required(relative))
            if not isinstance(lab, dict):
                raise ValueError(f"Expected a JSON object in {relative}")
            if name == "operations-lab" and "wsk-health" in layout_mods(lab):
                for source in inventory["health"]["wsk-health"]:
                    required(f"mods/wsk-health/{source}")
    for name in layout_dependencies & native.keys():
        # App-shipped mods can be supplied internally. Fingerprint local overrides.
        if checked_path(app, f"mods/{name}").exists():
            sources = native[name] if expanded else ("main.js", "mod.json")
            for source in sources:
                relative = f"mods/{name}/{source}"
                if source in ("main.js", "mod.json") or checked_path(app, relative).exists():
                    required(relative)
    embedded = {**CAPACITY_USAGE_MODS, **new_mods} if expanded else CAPACITY_USAGE_MODS
    # Local CI is an optional addition: a profile without it stays valid, one with it needs every file.
    embedded = {**embedded, **{name: files for name, files in optional.items() if name in layout_dependencies}}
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


def upgrade_local_ci(app, notifier, backup, machine, distro, dry_run):
    """Add Local CI to an installed, adopted Capacity profile and keep everything else as it is.

    The installed layout is edited in place (one block after Agents) rather than replaced, so
    private tweaks, settings, keys, mod settings, machine bindings and runtime state stay
    untouched. The App must be closed. Roll back with the same backup.
    """
    if not machine or not re.fullmatch(r"[^\x00-\x1f]{1,128}", machine):
        raise ValueError("Supply the exact Herdr WSL machine name.")
    approved_capacity(app)
    original = json.loads(checked_path(app, "layouts/capacity.json").read_bytes())
    upgraded = add_local_ci(json.loads(json.dumps(original)))
    payload = {} if upgraded == original else {("app", "layouts/capacity.json"): json_bytes(upgraded)}
    payload.update({("app", name): data for name, data in local_ci_mod(app, machine).items()})
    roots = {"app": app}
    if notifier is not None:
        if notifier.is_relative_to(app) or app.is_relative_to(notifier):
            raise ValueError("Keep the notifier directory separate from the App home.")
        roots["notifier"] = notifier
        payload.update({("notifier", name): data for name, data in notifier_payload(app, distro or machine).items()})
    apply(roots, backup, payload, dry_run)


# Herdr App v0.1.20, upstream defaults/mods/agents/main.js (Apache-2.0).
# Verify the normalized upstream bytes before applying three bounded edits.
AGENTS_NATIVE_HASH = "ba9aedf9a3c6f5180800dab7318ee3193bef44a6aa40fe2381df6fd1a6ecba4f"
AGENTS_MARKER = 'import { initPresence, presenceRows } from "./wsk-presence.js";'


def patch_native_agents(original):
    normalized = original.replace(b"\r\n", b"\n")
    if digest(normalized) != AGENTS_NATIVE_HASH:
        raise ValueError("Native Agents source differs from verified Herdr App v0.1.20; refusing patch.")
    source = normalized.decode()
    edits = [
        ('function find(node, id) {', AGENTS_MARKER + '\n\nfunction find(node, id) {'),
        ('    this.folded = new Set();', '    this.folded = new Set();\n    initPresence(this, cx);'),
        ('    return v_flex()\n      .size_full()\n      .min_h(0)\n      .bg(t.chrome)',
         '    const presence = presenceRows(this, t, collapsed);\n'
         '    rows.push(...presence);\n    return v_flex()\n      .size_full()\n      .min_h(0)\n      .bg(t.chrome)'),
        ('list.length === 0 && !collapsed', 'rows.length === 0 && !collapsed'),
    ]
    for before, after in edits:
        if source.count(before) != 1:
            raise ValueError("Unexpected upstream Agents patch anchor.")
        source = source.replace(before, after)
    return source.encode()


def upgrade_agents(app, backup, machine, dry_run):
    """Opt-in single Agents list; preserve geometry and all upstream mods."""
    if not machine or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", machine):
        raise ValueError("Supply the exact Herdr WSL machine name.")
    approved_capacity(app)
    original = checked_path(app, "mods/agents/main.js").read_bytes()
    layout = json.loads(checked_path(app, "layouts/capacity.json").read_bytes())
    blocks = [n for n in iter_nodes(layout) if n.get("id") == "agents"]
    if len(blocks) != 1 or blocks[0].get("content") != {"mod": "agents"}:
        raise ValueError("Expected the approved native Agents block; roll back before reapplying.")
    blocks[0]["content"] = {"mod": "wsk-agents"}
    folder = ASSETS / "agent-processes"
    payload = {
        ("app", "layouts/capacity.json"): json_bytes(layout),
        ("app", "mods/wsk-agents/main.js"): patch_native_agents(original),
        ("app", "mods/wsk-agents/mod.json"): b'{"place":"none","title":"Agents"}\n',
        ("app", "mods/wsk-agents/wsk-fallback.js"): (folder / "fallback.js").read_bytes(),
        ("app", "mods/wsk-agents/wsk-presence.js"): bind((folder / "presence.js").read_bytes(), app, machine),
        ("app", "mods/wsk-agents/native_agent_status.py"): (folder / "native_agent_status.py").read_bytes(),
    }
    for kind, relative in payload:
        if relative != "layouts/capacity.json" and checked_path(app, relative).exists():
            raise ValueError("Existing native Agents compatibility asset; refusing overwrite.")
    apply({"app": app}, backup, payload, dry_run)


def require_clean_baseline(app, *, usage_bar=False):
    capacity = read(checked_path(app, "layouts/capacity.json"))
    fallback = checked_path(app, "mods/opencode-usage/go-quota.mjs")
    personal = False
    if capacity:
        installed = json.loads(capacity)
        if "usage-bar" in layout_mods(installed):
            managed = json.loads((HEC / "layouts/capacity.json").read_bytes())
            personal = not usage_bar or installed != managed
    if fallback.exists() or personal:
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


def android_payload(app, labels_file=None, selector=False):
    labels = json.loads(labels_file.read_bytes()) if labels_file else {}
    if (not isinstance(labels, dict) or len(labels) > 12
            or any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", model)
                   or not isinstance(label, str) or not re.fullmatch(r"[^\x00-\x1f]{1,48}", label)
                   or not label.strip() for model, label in labels.items())):
        raise ValueError("Provide up to 12 Android model-to-label mappings.")

    # Use a distinct mod so an earlier standalone preview can roll back independently.
    mod = "wsk-android-devices"
    folder = ASSETS / "android/mods" / mod
    relative = f"mods/{mod}/Android.ps1"
    native = subprocess.check_output(
        ["wslpath", "-w", str(checked_path(app, relative))], text=True, timeout=5,
    ).strip()
    if not re.fullmatch(r"[A-Za-z]:\\[^\r\n]+", native):
        raise ValueError("Android devices require an App home on a Windows drive.")
    payload = {("app", relative): (ASSETS.parent / "android/Android.ps1").read_bytes()}
    for name in ("main.js", "mod.json"):
        path = f"mods/{mod}/{name}"
        payload["app", path] = (folder / name).read_bytes().replace(
            b"@ANDROID_SCRIPT@", json.dumps(native).encode(),
        )
    for (_, path), data in payload.items():
        existing = read(checked_path(app, path))
        if existing is not None and existing != data:
            raise ValueError(f"Unadopted Android mod drift: {path}")

    normalized = {model.upper().replace("_", "-"): label.strip() for model, label in labels.items()}
    if len(normalized) != len(labels):
        raise ValueError("Android labels contain duplicate normalized model names.")
    path = "layouts/android-devices.json"
    layout = json.loads((ASSETS / "android" / path).read_bytes())
    for node in iter_nodes(layout):
        if node.get("id") == "android-workspace":
            node["content"]["props"] = {"labels": normalized}
    candidate = json_bytes(layout)
    existing = read(checked_path(app, path))
    if existing is not None and existing != candidate:
        raise ValueError("Unadopted Android Devices layout drift.")
    payload["app", path] = candidate

    if selector:
        path = "mods/wsk-layouts/main.js"
        existing = read(checked_path(app, path))
        before = b'["Infrastructure", [["operations-lab", "Health", ""]]],'
        after = b'["Infrastructure", [["operations-lab", "Health", ""], ["android-devices", "Android Devices", ""]]],'
        if existing is None or existing.count(before) + existing.count(after) != 1:
            raise ValueError("Cannot safely locate the Infrastructure entry in the installed selector.")
        payload["app", path] = existing.replace(before, after, 1)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("dry-run", "apply", "rollback", "adopt", "verify-adoption",
                                           "restore-dry-run", "restore", "local-ci-dry-run", "local-ci-apply", "agents-dry-run", "agents-apply",
                                           "cockpit-dry-run", "cockpit-apply", "hec-dry-run", "hec-apply",
                                           "android-dry-run", "android-apply"))
    parser.add_argument("--app-root", required=True, type=Path)
    parser.add_argument("--start-menu", type=Path)
    parser.add_argument("--snapshot", type=Path, help="Private approved snapshot directory")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--manifest", type=Path, help="Private hash-only adoption record")
    parser.add_argument("--wsl-machine", help="Exact machine name reported by Herdr App")
    parser.add_argument("--wsl-distro", help="WSL distribution for the Windows notifier (default: the machine name)")
    parser.add_argument("--notifier-dir", type=Path, help="Optional Windows directory for the Local CI notifier files")
    parser.add_argument("--sources", type=Path, help="Local Git clones named by sources.json keys")
    parser.add_argument("--keep-usage-bar", action="store_true", help="Keep slots for a separately supplied Usage Bar")
    parser.add_argument("--android-labels", type=Path, help="Private JSON map from Android models to labels")
    parser.add_argument("--android-selector", action="store_true", help="Add Android Devices to the installed HEC selector")
    args = parser.parse_args()
    app = args.app_root.resolve()
    try:
        if args.action in ("android-dry-run", "android-apply"):
            if args.backup is None:
                parser.error("--backup is required for the Android layout.")
            apply({"app": app}, args.backup.resolve(), android_payload(app, args.android_labels, args.android_selector),
                  dry_run=args.action == "android-dry-run")
            return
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
        if args.action in ("cockpit-dry-run", "cockpit-apply"):
            machine = (args.wsl_machine or "").strip()
            if args.backup is None or not re.fullmatch(r"[^\x00-\x1f]{1,128}", machine):
                parser.error("--backup and an exact --wsl-machine are required for the cockpit upgrade.")
            upgrade_cockpit(app, args.backup.resolve(), machine, dry_run=args.action == "cockpit-dry-run")
            return
        if args.action in ("local-ci-dry-run", "local-ci-apply"):
            if args.backup is None or not args.wsl_machine:
                parser.error("--backup and --wsl-machine are required for the Local CI upgrade.")
            notifier = args.notifier_dir.resolve() if args.notifier_dir else None
            upgrade_local_ci(app, notifier, args.backup.resolve(), args.wsl_machine.strip(),
                             args.wsl_distro, dry_run=args.action == "local-ci-dry-run")
            return
        if args.action in ("agents-dry-run", "agents-apply"):
            if args.backup is None or not args.wsl_machine:
                parser.error("--backup and --wsl-machine are required for Agents compatibility.")
            upgrade_agents(app, args.backup.resolve(), args.wsl_machine.strip(),
                           dry_run=args.action == "agents-dry-run")
            return
        if args.action == "rollback" and args.start_menu is None and args.backup is not None:
            roots = {"app": app}
            if args.notifier_dir is not None:
                roots["notifier"] = args.notifier_dir.resolve()
            rollback(roots, args.backup.resolve())
            return
        reconcile = args.action in ("hec-dry-run", "hec-apply")
        if (args.start_menu is None and not reconcile) or args.backup is None:
            parser.error("--start-menu and --backup are required for the clean-install profile.")
        menu = args.start_menu.resolve() if args.start_menu else None
        roots = {"app": app}
        if menu is not None:
            roots["menu"] = menu
        if args.notifier_dir is not None:
            roots["notifier"] = args.notifier_dir.resolve()
            if roots["notifier"].is_relative_to(app) or app.is_relative_to(roots["notifier"]):
                raise ValueError("Keep the notifier directory separate from the App home.")
        backup = args.backup.resolve()
        if menu is not None and (app.is_relative_to(menu) or menu.is_relative_to(app)):
            raise ValueError("App and Start menu directories must be separate.")
        if args.action == "rollback":
            rollback(roots, backup)
            return
        if not reconcile:
            require_clean_baseline(app, usage_bar=args.keep_usage_bar)
        if not args.wsl_machine or not args.wsl_machine.strip() or not re.fullmatch(r"[^\x00-\x1f]{1,128}", args.wsl_machine):
            raise ValueError("Supply the exact Herdr WSL machine name.")
        if args.keep_usage_bar and not checked_path(roots["app"], "mods/usage-bar/mod.json").is_file():
            raise ValueError("The separately supplied Usage Bar is missing.")
        keys = json.loads((ASSETS / "sources.json").read_text())
        local = {key: args.sources / key for key in keys} if args.sources else {}
        with tempfile.TemporaryDirectory() as temporary:
            usage_bar = args.keep_usage_bar or (reconcile and
                                                 checked_path(app, "mods/usage-bar/mod.json").is_file())
            payload = {("app", name): data for name, data in
                       render(Path(temporary), app, args.wsl_machine, local, usage_bar,
                              reconcile=reconcile).items()}
            if menu is not None:
                payload.update({("menu", name): (ASSETS / name).read_bytes() for name in LAUNCHERS})
            if "notifier" in roots:
                payload.update({("notifier", name): data for name, data in
                                notifier_payload(roots["app"], args.wsl_distro or args.wsl_machine).items()})
            apply(roots, backup, payload, dry_run=args.action in ("dry-run", "hec-dry-run"))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Herdr profile: {error}\n")


if __name__ == "__main__":
    main()
