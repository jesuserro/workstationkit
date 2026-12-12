"""Contracts for the opt-in profile, using only synthetic targets."""

import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/herdr_app_profile.py"
SPEC = importlib.util.spec_from_file_location("herdr_app_profile", SCRIPT)
assert SPEC and SPEC.loader
profile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(profile)


def test_layout_chooser_javascript_fixtures():
    result = subprocess.run(
        ["node", "--test", "tests/js/herdr_layout_chooser.test.mjs"],
        cwd=SCRIPT.parents[1],
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture
def targets(tmp_path):
    roots = {"app": tmp_path / "app", "menu": tmp_path / "menu"}
    roots["app"].mkdir()
    (roots["app"] / "settings.json").write_bytes(b'{"appearance":"light"}')
    (roots["app"] / "shared.json").write_bytes(b"unmanaged")
    return roots, tmp_path / "backup", {
        ("app", "settings.json"): b'{"appearance":"dark"}',
        ("menu", "Herdr - Capacity.cmd"): b"launcher",
    }


def test_dry_run_apply_and_retryable_rollback(targets):
    roots, backup, payload = targets
    profile.apply(roots, backup, payload, dry_run=True)
    assert not backup.exists()
    assert not roots["menu"].exists()
    assert (roots["app"] / "settings.json").read_bytes() == b'{"appearance":"light"}'

    profile.apply(roots, backup, payload, dry_run=False)
    for (kind, path), data in payload.items():
        assert (roots[kind] / path).read_bytes() == data

    profile.rollback(roots, backup)
    profile.rollback(roots, backup)
    assert (roots["app"] / "settings.json").read_bytes() == b'{"appearance":"light"}'
    assert (roots["app"] / "shared.json").read_bytes() == b"unmanaged"
    assert not (roots["menu"] / "Herdr - Capacity.cmd").exists()


def test_rollback_preflights_later_edits(targets):
    roots, backup, payload = targets
    profile.apply(roots, backup, payload, dry_run=False)
    launcher = roots["menu"] / "Herdr - Capacity.cmd"
    launcher.write_bytes(b"changed by operator")
    with pytest.raises(ValueError, match="Changed since apply"):
        profile.rollback(roots, backup)
    assert (roots["app"] / "settings.json").read_bytes() == b'{"appearance":"dark"}'
    assert launcher.read_bytes() == b"changed by operator"


def test_rejects_symlink_before_writing(targets, tmp_path):
    roots, backup, payload = targets
    outside = tmp_path / "other"
    outside.mkdir()
    roots["menu"].mkdir()
    launcher = roots["menu"] / "Herdr - Capacity.cmd"
    launcher.symlink_to(outside / "launcher")
    with pytest.raises(ValueError, match="Linked profile path"):
        profile.apply(roots, backup, payload, dry_run=False)
    assert not backup.exists()
    assert not (outside / "launcher").exists()


def test_partial_apply_can_be_reversed(targets, monkeypatch):
    roots, backup, payload = targets
    write = profile.write

    def fail_launcher(path, data):
        if path.name == "Herdr - Capacity.cmd":
            raise OSError("fixture: write failed")
        write(path, data)

    monkeypatch.setattr(profile, "write", fail_launcher)
    with pytest.raises(OSError, match="write failed"):
        profile.apply(roots, backup, payload, dry_run=False)
    assert (roots["app"] / "settings.json").read_bytes() == b'{"appearance":"dark"}'
    profile.rollback(roots, backup)
    assert (roots["app"] / "settings.json").read_bytes() == b'{"appearance":"light"}'


def test_source_retrieval_uses_committed_bytes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", repo], check=True)
    source = repo / "LICENSE"
    source.write_text("fixture license")
    subprocess.run(["git", "-C", repo, "add", "LICENSE"], check=True)
    subprocess.run([
        "git", "-C", repo, "-c", "core.hooksPath=/dev/null", "-c", "user.name=Fixture",
        "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "fixture",
    ], check=True)
    revision = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    source.write_text("dirty override")
    stage = tmp_path / "stage"
    profile.retrieve(stage, {"revision": revision, "paths": ["LICENSE"]}, repo)
    assert (stage / "LICENSE").read_text() == "fixture license"


def test_capacity_retains_approved_switch_bindings():
    keys = json.loads((profile.ASSETS / "keys.json").read_text())["global"]
    assert [keys[f"ctrl-shift-f{key}"] for key in range(7, 11)] == [
        f"layout.switch:{name}" for name in ("metro", "capacity", "supervision", "mission-control")
    ]
    capacity = json.loads((profile.ASSETS / "layouts/capacity.json").read_text())
    assert capacity["titlebar"] == "system"
    work = next(child for child in capacity["children"] if child["id"] == "work")
    profile.transform_layout(capacity, usage_bar=True)
    assert any(node.get("content", {}).get("mod") == "usage-bar" for node in work["children"])
    profile.transform_layout(capacity, usage_bar=False)
    assert all(node.get("content", {}).get("mod") != "usage-bar" for node in work["children"])


@pytest.fixture
def personal_app(tmp_path):
    app = tmp_path / "app"
    (app / "layouts").mkdir(parents=True)
    layout = {"children": [{"content": {"mod": name}} for name in ("usage-bar", "opencode-usage")]}
    for name in profile.LAYOUTS:
        (app / f"layouts/{name}.json").write_text(json.dumps(layout if name == "capacity" else {}))
    (app / "keys.json").write_text('{"global":{}}')
    (app / "settings.json").write_text('{"fixture-secret-setting":"example-secret-value"}')
    for name in ("shared.json", "view.json", "data", "auth", "telemetry", "logs"):
        # A symlink would cause inspection errors if a generic tree scan followed it.
        (app / name).symlink_to(tmp_path / "outside")
    for name, sources in profile.CAPACITY_USAGE_MODS.items():
        folder = app / "mods" / name
        folder.mkdir(parents=True)
        for source in sources:
            (folder / source).write_text("synthetic static asset")
        (folder / "mod.json").write_text('{"place":"none"}')
    (app / "mods/usage-bar/main.js").write_text(
        '["codex","cursor","openai","openai-codex","opencode-go","auth","check","--no-refresh","--json"]'
    )
    (app / "mods/opencode-usage/main.js").write_text("go-quota.mjs providerChip collect_claude.py")
    return app


def test_adoption_is_hash_only_and_detects_drift(personal_app, tmp_path):
    manifest = tmp_path / "adoption.json"
    files_before = {path: path.read_bytes() for path in personal_app.rglob("*")
                    if path.is_file() and not path.is_symlink()}
    profile.preserve(personal_app, manifest, verify=False)
    assert manifest.stat().st_mode & 0o777 == 0o600
    assert b"example-secret-value" not in manifest.read_bytes()
    record = json.loads(manifest.read_bytes())
    assert record["sha256"]["settings.json"] == profile.digest(files_before[personal_app / "settings.json"])
    assert "shared.json" not in record["sha256"]
    assert files_before == {path: path.read_bytes() for path in files_before}
    profile.preserve(personal_app, manifest, verify=True)
    with pytest.raises(FileExistsError):
        profile.preserve(personal_app, manifest, verify=False)

    (personal_app / "keys.json").write_text('{"global":{"fixture":"changed"}}')
    with pytest.raises(ValueError, match="static assets or App root changed"):
        profile.preserve(personal_app, manifest, verify=True)


@pytest.mark.parametrize("damage", ["missing helper", "incompatible mod"])
def test_adoption_refuses_before_writing(personal_app, tmp_path, damage):
    if damage == "missing helper":
        (personal_app / "mods/opencode-usage/go-quota.mjs").unlink()
    else:
        (personal_app / "mods/usage-bar/main.js").write_text('["--credentials"]')
    manifest = tmp_path / "adoption.json"
    with pytest.raises(ValueError, match="go-quota|approved provider"):
        profile.preserve(personal_app, manifest, verify=False)
    assert not manifest.exists()
    with pytest.raises(ValueError, match="Installed personal Capacity"):
        profile.require_clean_baseline(personal_app)


def test_clean_install_refuses_to_save_unrecognized_settings(targets):
    roots, backup, payload = targets
    (roots["app"] / "settings.json").write_text('{"secret":"fixture-only"}')
    with pytest.raises(ValueError, match="outside the clean-install profile schema"):
        profile.apply(roots, backup, payload, dry_run=False)
    assert not backup.exists()
    assert not roots["menu"].exists()


@pytest.mark.parametrize(("client", "flags"), [
    ("codex", ["--ask-for-approval", "never", "--sandbox", "danger-full-access"]),
    ("claude", ["--permission-mode", "bypassPermissions"]),
    ("opencode", ["--auto"]),
])
def test_named_personal_launch_is_explicit_and_preserves_args(tmp_path, client, flags):
    launcher = SCRIPT.with_name("agent-personal-autonomy.sh")
    fake = tmp_path / client
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    fake.chmod(0o700)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    result = subprocess.run(
        ["bash", launcher, client, "fixture arg"], env=env, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [*flags, "fixture arg"]
    missing = subprocess.run(["bash", launcher], env=env, capture_output=True)
    assert missing.returncode == 2


def test_adoption_manifest_respects_real_checkout_boundary(personal_app, tmp_path):
    checkout = tmp_path / "checkout"
    marker = checkout / ".git"
    marker.mkdir(parents=True)
    (marker / "HEAD").write_text("ref: refs/heads/fixture\n")
    with pytest.raises(ValueError, match="outside the App home and Git checkouts"):
        profile.preserve(personal_app, checkout / "manifest.json", verify=False)
    assert not (checkout / "manifest.json").exists()
    (tmp_path / ".git").mkdir()
    profile.preserve(personal_app, tmp_path / "allowed.json", verify=False)


def test_expanded_capacity_tracks_dependency_files(personal_app, tmp_path):
    inventory = json.loads((profile.ASSETS / "capacity-static.json").read_bytes())
    capacity = personal_app / "layouts/capacity.json"
    capacity.write_bytes((profile.ASSETS / "layouts/capacity.json").read_bytes())
    # The shipped layout includes Local CI, so its mod files are part of the tracked set too.
    for name, sources in {**inventory["capacity"], **inventory["local-ci"]}.items():
        folder = personal_app / "mods" / name
        for source in sources:
            asset = folder / source
            asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_text('{"place":"none"}' if source == "mod.json" else "synthetic static asset")

    manifest = tmp_path / "adoption.json"
    profile.preserve(personal_app, manifest, verify=False)
    (personal_app / "mods/monitor/system.js").write_text("changed dependency")
    with pytest.raises(ValueError, match="static assets or App root changed"):
        profile.preserve(personal_app, manifest, verify=True)


def test_private_restore_verifies_before_writing(personal_app, tmp_path):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir(mode=0o700)
    source = snapshot / "app"
    personal_app.rename(source)
    (source / "settings.json").write_text('{"appearance":"dark"}')
    for name in (*profile.CAPACITY_LABS, "timeline-lab"):
        (source / f"layouts/{name}.json").write_text("{}")
    timeline = source / "mods/timeline-lab"
    timeline.mkdir()
    for name in ("agent-name.js", "main.js", "mod.json", "prompts.py", "timeline.svg"):
        (timeline / name).write_text("{}")
    (source / "shared.json").unlink()
    (source / "shared.json").write_text("synthetic runtime state")
    hashes = {p.relative_to(source).as_posix(): profile.digest(p.read_bytes())
              for p in source.rglob("*") if not p.is_symlink() and p.is_file()}
    manifest = snapshot / "manifest.json"
    manifest.write_text(json.dumps({"version": 1, "layout": "capacity", "static_sha256": hashes}))
    manifest.chmod(0o600)
    app, backup = tmp_path / "destination", tmp_path / "backup"
    app.mkdir()
    keys = app / "keys.json"
    keys.write_text("{}")

    profile.restore_capacity(snapshot, app, backup, dry_run=True)
    assert keys.read_text() == "{}"
    assert not backup.exists()

    layout = source / "layouts/timeline-lab.json"
    layout.write_text('{"tampered":true}')
    with pytest.raises(ValueError, match="Snapshot hash mismatch"):
        profile.restore_capacity(snapshot, app, backup, dry_run=False)
    assert keys.read_text() == "{}"
    assert not backup.exists()
    layout.write_text("{}")

    layout.unlink()
    layout.symlink_to(keys)
    with pytest.raises(ValueError, match="Linked profile path"):
        profile.restore_capacity(snapshot, app, backup, dry_run=False)
    assert not backup.exists()
    layout.unlink()
    layout.write_text("{}")

    profile.restore_capacity(snapshot, app, backup, dry_run=False)
    assert keys.read_bytes() == (source / "keys.json").read_bytes()
    assert not (app / "shared.json").exists()
    profile.rollback({"app": app}, backup)
    assert keys.read_text() == "{}"
    assert not (app / "layouts/capacity.json").exists()


def test_approved_capacity_geometry():
    capacity = json.loads((profile.ASSETS / "layouts/capacity.json").read_bytes())
    sidebar, work = capacity["children"]
    assert sidebar["size"] == {"px": 290}
    assert [node["content"]["mod"] for node in sidebar["children"][1]["children"]] == [
        "spaces", "agents", "local-ci", "pipelines", "ci-dash",
    ]
    assert sidebar["children"][2]["content"]["mod"] == "monitor"
    sections = {node["id"]: node for node in work["children"]}
    assert sections["history-graph"]["content"]["mod"] == "git-graph"
    assert sections["history-graph"]["size"] == {"weight": 1}
    assert sections["work-body"]["size"] == {"weight": 1}


def test_cockpit_upgrade_preserves_layouts_and_rolls_back(tmp_path):
    app, backup = tmp_path / "app", tmp_path / "backup"
    (app / "layouts").mkdir(parents=True)
    capacity = (profile.ASSETS / "layouts/capacity.json").read_bytes()
    for name in (*profile.LAYOUTS, *profile.CAPACITY_LABS, "timeline-lab"):
        (app / f"layouts/{name}.json").write_bytes(capacity)
    original_keys = b'{"global":{"ctrl-q":"app.quit"},"terminal":{"alt-f":"send:test"}}'
    (app / "keys.json").write_bytes(original_keys)
    (app / "shared.json").write_bytes(b"fixture runtime")

    profile.upgrade_cockpit(app, backup, "Fixture Core", dry_run=True)
    assert not backup.exists()
    assert (app / "keys.json").read_bytes() == original_keys
    profile.upgrade_cockpit(app, backup, "Fixture Core", dry_run=False)
    keys = json.loads((app / "keys.json").read_bytes())
    assert keys["terminal"] == {"alt-f": "send:test"}
    assert keys["global"]["ctrl-q"] == "app.quit"
    assert keys["global"]["ctrl-shift-l"] == "mod.open:wsk-layouts"
    primary = {"f7": "metro", "f8": "capacity", "f10": "mission-control", "f11": "operations-lab"}
    for key, layout in primary.items():
        assert key not in keys["global"]
        assert keys["global"][f"ctrl-shift-{key}"] == f"layout.switch:{layout}"


    for name in ("capacity", "metro", "mission-control", "supervision", "git-history-lab", "timeline-lab"):
        current = json.loads((app / f"layouts/{name}.json").read_bytes())
        assert profile.add_layout_selector(current) == current
        parent = next(
            node for node in profile.iter_nodes(current)
            if any(child.get("id") == "wsk-layout-chrome" for child in node.get("children", []))
        )
        chrome = next(child for child in parent["children"] if child["id"] == "wsk-layout-chrome")
        selector, tabs = chrome["children"]
        assert selector["content"] == {"mod": "wsk-layouts"}
        parent["children"][parent["children"].index(chrome)] = {**tabs, "size": chrome["size"]}
        assert current == json.loads(capacity)

    health = json.loads((app / "layouts/operations-lab.json").read_bytes())
    mods = set(profile.layout_mods(health))
    assert {"monitor", "wsk-health", "wsk-layouts", "tabs"} <= mods
    assert not {"local-ci", "pipelines", "ci-dash", "usage-bar", "opencode-usage"} & mods
    assert b'"Fixture Core"' in (app / "mods/wsk-health/main.js").read_bytes()
    assert (app / "mods/wsk-health/storage_health.py").is_file()
    assert (app / "mods/wsk-health/storage-health.ps1").is_file()
    assert (app / "shared.json").read_bytes() == b"fixture runtime"

    profile.rollback({"app": app}, backup)
    assert (app / "keys.json").read_bytes() == original_keys
    assert not (app / "mods/wsk-layouts/main.js").exists()
    assert all(path.read_bytes() == capacity for path in (app / "layouts").glob("*.json"))



def test_capacity_requires_referenced_cockpit_mod(personal_app):
    path = personal_app / "layouts/capacity.json"
    layout = json.loads(path.read_bytes())
    layout["children"].append({"content": {"mod": "wsk-layouts"}})
    path.write_bytes(profile.json_bytes(layout))
    with pytest.raises(ValueError, match=r"mods/wsk-layouts/main.js"):
        profile.approved_capacity(personal_app)

    files = ("main.js", "mod.json")
    for name in files:
        relative = f"mods/wsk-layouts/{name}"
        target = personal_app / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((profile.ASSETS / relative).read_bytes())
    hashes = profile.approved_capacity(personal_app)
    for name in files:
        relative = f"mods/wsk-layouts/{name}"
        assert hashes[relative] == profile.digest((personal_app / relative).read_bytes())


def test_hec_layout_inventory_and_native_fallbacks():
    layouts = {
        file.stem: json.loads(file.read_bytes())
        for file in (profile.HEC / "layouts").glob("*.json")
    }
    assert set(layouts) == set(profile.HEC_LAYOUTS)
    selector = (profile.HEC / "mods/wsk-layouts/main.js").read_text()
    for name in layouts:
        assert f'["{name}",' in selector
        assert "wsk-layouts" in profile.layout_mods(layouts[name])
    assert '"omarchy' not in json.dumps(layouts["metro"])
    assert "spotify" not in json.dumps(layouts["herdr-powertools"])
    sheet = next(node for node in profile.iter_nodes(layouts["herdr-powertools"]) if node.get("id") == "sheet")
    assert sheet["type"] == "column"
    assert [(node["id"], node["size"]) for node in sheet["children"]] == [
        ("panel", {"weight": 45}), ("wsk-fixed-diff", {"weight": 45}), ("main", {"weight": 10}),
    ]
    assert sheet["children"][1]["content"] == {"mod": "git-diff", "props": {"wskFixed": True}}
    changes = next(node for node in profile.iter_nodes(sheet) if node.get("id") == "changes")
    assert changes["content"]["props"]["wskFixedDiff"] is True
    for name, layout in layouts.items():
        if name != "herdr-powertools":
            assert "wskFixed" not in json.dumps(layout)
    power = (profile.ASSETS / "patches/power-hec.patch").read_text()
    assert 'props()?.wskFixedDiff === true && shared("layout") === "herdr-powertools"' in power
    assert "+    this.wskFixed = p.wskFixed === true;" in power
    assert "if (!this.wskFixed || this.req) this.lists(cx);" in power
    bound = profile.bind(selector.encode(), "/fixture/app", "fixture-wsl")
    assert b"@WSL_" not in bound and b'"fixture-wsl"' in bound
    metro_nodes = list(profile.iter_nodes(layouts["metro"]))
    for mod in ("changes", "files"):
        panel = next(node for node in metro_nodes if node.get("content", {}).get("mod") == mod)
        assert panel["hidden"] is True
    assert next(node for node in metro_nodes if node.get("id") == "view")["active"] == "overview"
    work = next(node for node in profile.iter_nodes(layouts["capacity"]) if node.get("id") == "work")
    by_id = {node["id"]: node for node in work["children"]}
    assert by_id["history-graph"]["size"] == by_id["work-body"]["size"] == {"weight": 1}
    profile.transform_layout(layouts["capacity"], usage_bar=False)
    assert "usage-bar" not in profile.layout_mods(layouts["capacity"])
    assert "wsk-agents" in profile.layout_mods(layouts["capacity"])
    keys = json.loads((profile.HEC / "keys.json").read_bytes())
    assert keys["global"]["ctrl-shift-l"] == "mod.open:wsk-layouts"
    assert keys["global"]["ctrl-shift-f8"] == "layout.switch:capacity"
    assert keys["global"]["ctrl-shift-f11"] == "layout.switch:operations-lab"


@pytest.mark.parametrize("name", sorted(profile.GIT_ECONOMY_BASELINE))
def test_git_economy_accepts_baseline_and_candidate_but_refuses_drift(tmp_path, monkeypatch, name):
    previous = b"pinned baseline\n"
    desired = b"pinned candidate\n"
    monkeypatch.setattr(profile, "GIT_ECONOMY_BASELINE", {name: {profile.digest(previous)}})
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    for allowed in (None, previous.replace(b"\n", b"\r\n"), desired):
        if allowed is not None:
            path.write_bytes(allowed)
        profile.verify_git_economy_baseline(tmp_path, {name: desired})

    path.write_bytes(b"local edit")
    with pytest.raises(ValueError, match="Unadopted Git mod drift"):
        profile.verify_git_economy_baseline(tmp_path, {name: desired})
    assert path.read_bytes() == b"local edit"


def test_synology_opt_in_and_rollback_preserve_private_config(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    assert profile.synology_assets(app, "fixture-wsl") == {}

    private = app / "mods/wsk-synology-nas/local.json"
    private.parent.mkdir(parents=True)
    fixture = SCRIPT.parents[1] / "tests/fixtures/herdr/synology-local.json"
    private.write_bytes(fixture.read_bytes())
    original = app / "layouts/synology-nas.json"
    original.parent.mkdir()
    original.write_bytes(b"{}")
    assets = profile.synology_assets(app, "fixture-wsl")
    assert set(assets) == {
        "layouts/synology-nas.json", "mods/wsk-synology-nas/main.js",
        "mods/wsk-synology-nas/mod.json", "mods/wsk-synology-nas/probe.py",
        "mods/wsk-synology-nas/List-Nas.ps1",
    }
    assert b'"fixture-wsl"' in assets["mods/wsk-synology-nas/main.js"]
    assert b'"terminal"' not in assets["layouts/synology-nas.json"]
    backup = tmp_path / "backup"
    profile.apply({"app": app}, backup, {("app", name): data for name, data in assets.items()}, False)
    profile.rollback({"app": app}, backup)
    assert private.read_bytes() == fixture.read_bytes()
    assert original.read_bytes() == b"{}"


def test_synology_probe_uses_bounded_tcp_without_ssh(monkeypatch):
    spec = importlib.util.spec_from_file_location("nas_probe", profile.HEC / "synology-nas/probe.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    calls = []

    def unavailable(endpoint, timeout):
        calls.append((endpoint, timeout))
        raise OSError("fixture: unavailable")

    monkeypatch.setattr(probe.socket, "create_connection", unavailable)
    with pytest.raises(ValueError):
        probe.probe("192.0.2.1")
    assert calls == []
    result = probe.probe("192.168.0.10")
    assert result["ports"] == {"DSM": False, "SMB": False}
    assert result["checkedAt"]
    assert calls == [(("192.168.0.10", 5000), 0.8), (("192.168.0.10", 445), 0.8)]


def test_android_assets_are_opt_in_and_rollback_preserves_capacity(tmp_path, monkeypatch):
    app = tmp_path / "app"
    layouts = app / "layouts"
    layouts.mkdir(parents=True)
    capacity = layouts / "capacity.json"
    original = (profile.HEC / "layouts/capacity.json").read_bytes()
    capacity.write_bytes(original)
    labels = tmp_path / "private-labels.json"
    labels.write_text(json.dumps({"test_123": "Fixture handset"}))
    native = r"C:\Fixture App\mods\wsk-android-devices\Android.ps1"
    monkeypatch.setattr(profile.subprocess, "check_output", lambda *a, **k: native + "\n")

    payload = profile.android_payload(app, labels)
    assert set(payload) == {
        ("app", "layouts/android-devices.json"),
        ("app", "mods/wsk-android-devices/Android.ps1"),
        ("app", "mods/wsk-android-devices/main.js"),
        ("app", "mods/wsk-android-devices/mod.json"),
    }
    assert json.dumps(native).encode() in payload["app", "mods/wsk-android-devices/main.js"]
    assert "android" not in profile.HEC_LAYOUTS

    candidate = json.loads(payload["app", "layouts/android-devices.json"])
    android = next(node for node in profile.iter_nodes(candidate) if node.get("id") == "android-workspace")
    assert android["content"]["props"]["labels"] == {"TEST-123": "Fixture handset"}
    assert candidate["children"][-1]["content"]["tab"] == "active"

    selector = app / "mods/wsk-layouts/main.js"
    selector.parent.mkdir(parents=True)
    custom = b'// personal edit\r\n["Infrastructure", [["operations-lab", "Health", ""]]],\r\n'
    selector.write_bytes(custom)
    payload = profile.android_payload(app, labels, selector=True)
    updated = payload["app", "mods/wsk-layouts/main.js"]
    assert updated.replace(b', ["android-devices", "Android Devices", ""]', b"") == custom

    backup = tmp_path / "backup"
    profile.apply({"app": app}, backup, payload, dry_run=True)
    assert capacity.read_bytes() == original
    assert not backup.exists()
    profile.apply({"app": app}, backup, payload, dry_run=False)
    assert profile.android_payload(app, labels, selector=True) == payload
    mod = app / "mods/wsk-android-devices/main.js"
    mod_original = mod.read_bytes()
    mod.write_bytes(b"locally modified")
    with pytest.raises(ValueError, match="Unadopted Android mod drift"):
        profile.android_payload(app, labels)
    assert mod.read_bytes() == b"locally modified"
    mod.write_bytes(mod_original)
    profile.rollback({"app": app}, backup)
    assert list(layouts.iterdir()) == [capacity]
    assert capacity.read_bytes() == original
    assert selector.read_bytes() == custom


def test_android_winget_import_matches_native_export_contract():
    manifest = json.loads((profile.ASSETS.parent / "android/winget.json").read_bytes())
    assert manifest["$schema"] == "https://aka.ms/winget-packages.schema.2.0.json"
    assert manifest["WinGetVersion"] == "1.30.320"
    source, = manifest["Sources"]
    assert source["SourceDetails"] == {
        "Argument": "https://cdn.winget.microsoft.com/cache",
        "Identifier": "Microsoft.Winget.Source_8wekyb3d8bbwe",
        "Name": "winget",
        "Type": "Microsoft.PreIndexed.Package",
    }
    assert source["Packages"] == [
        {"PackageIdentifier": "Google.PlatformTools", "Version": "37.0.4"},
        {"PackageIdentifier": "Genymobile.scrcpy", "Version": "5.0.1"},
    ]
