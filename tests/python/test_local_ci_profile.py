"""Layout, upgrade, mod and notifier-host contracts for Local CI (synthetic targets only)."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

sys.dont_write_bytecode = True  # keep __pycache__ out of the shipped mod folder

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("herdr_app_profile_lci", ROOT / "scripts/herdr_app_profile.py")
assert SPEC and SPEC.loader
profile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(profile)

ASSETS = profile.ASSETS
MOD = ASSETS / "mods/local-ci"
NOTIFIER = ASSETS / "local-ci-notifier"
BASELINE = json.loads((ROOT / "tests/fixtures/local_ci/capacity-before-local-ci.json").read_text())


def nodes(layout):
    yield layout
    for child in layout.get("children", []):
        yield from nodes(child)


def sidebar_lists(layout):
    return next(node for node in nodes(layout) if node["id"] == "sidebar-lists")


# ------------------------------------------------------------------ layout acceptance


def test_local_ci_sits_between_agents_and_pipelines_in_the_sidebar():
    layout = json.loads((ASSETS / "layouts/capacity.json").read_text())
    ids = [node["id"] for node in sidebar_lists(layout)["children"]]
    assert ids == ["spaces", "agents", "local-ci", "delivery-pipelines", "ci-runs"]
    block = next(node for node in nodes(layout) if node["id"] == "local-ci")
    assert block["content"] == {"mod": "local-ci"} and block["type"] == "block"
    assert block["size"] == {"weight": 1}


def test_only_the_local_ci_block_was_added_to_the_approved_capacity_layout():
    layout = json.loads((ASSETS / "layouts/capacity.json").read_text())
    stripped = copy.deepcopy(layout)
    lists = sidebar_lists(stripped)
    lists["children"] = [c for c in lists["children"] if c["id"] != "local-ci"]
    assert stripped == BASELINE
    assert profile.add_local_ci(copy.deepcopy(BASELINE)) == layout


def test_center_stays_fifty_fifty_and_every_widget_is_preserved():
    layout = json.loads((ASSETS / "layouts/capacity.json").read_text())
    sidebar, work = layout["children"]
    sections = {node["id"]: node for node in work["children"]}
    assert sections["history-graph"]["size"] == {"weight": 1} == sections["work-body"]["size"]
    assert sections["history-graph"]["content"] == {"mod": "git-graph"}
    assert sidebar["size"] == {"px": 290} and sidebar["resizable"] is False
    mods = [node["content"]["mod"] for node in nodes(layout) if isinstance(node.get("content"), dict) and "mod" in node["content"]]
    baseline_mods = [node["content"]["mod"] for node in nodes(BASELINE)
                     if isinstance(node.get("content"), dict) and "mod" in node["content"]]
    assert sorted(mods) == sorted([*baseline_mods, "local-ci"])
    for required in ("spaces", "agents", "pipelines", "ci-dash", "monitor", "usage-bar", "opencode-usage",
                     "git-graph", "tabs", "files", "changes", "workspace-status"):
        assert required in mods


def test_lab_layouts_and_key_bindings_are_unchanged_by_this_feature():
    for name in profile.CAPACITY_LABS:
        text = (ASSETS / f"layouts/{name}.json").read_text()
        assert "local-ci" not in text
    keys = json.loads((ASSETS / "keys.json").read_text())["global"]
    assert [keys[f"ctrl-shift-f{n}"] for n in range(7, 11)] == [
        f"layout.switch:{name}" for name in ("metro", "capacity", "supervision", "mission-control")]


def test_add_local_ci_is_idempotent_and_refuses_ambiguous_placement():
    once = profile.add_local_ci(copy.deepcopy(BASELINE))
    assert profile.add_local_ci(copy.deepcopy(once)) == once
    odd = copy.deepcopy(BASELINE)
    lists = sidebar_lists(odd)
    lists["children"].insert(2, {"id": "private-widget", "type": "block", "content": {"mod": "private"}})
    with pytest.raises(ValueError, match="between Agents and Pipelines"):
        profile.add_local_ci(odd)
    missing = copy.deepcopy(BASELINE)
    sidebar_lists(missing)["children"] = [c for c in sidebar_lists(missing)["children"] if c["id"] != "agents"]
    with pytest.raises(ValueError, match="Agents and Pipelines"):
        profile.add_local_ci(missing)


# ------------------------------------------------------------------ inventory and mod contract


def test_inventory_matches_the_shipped_mod_files():
    listed = sorted(profile.local_ci_inventory())
    assert listed == sorted(path.name for path in MOD.iterdir() if path.is_file() and path.suffix != ".pyc")
    assert json.loads((MOD / "mod.json").read_text())["place"] == "none"
    assert sorted(path.name for path in NOTIFIER.iterdir()) == sorted(profile.NOTIFIER_FILES)


def test_mod_is_bound_to_the_registered_machine_and_collector():
    bound = profile.local_ci_mod(Path("/mnt/c/Users/Fixture/.config/herdr-app"), 'ma"chine')
    main = bound["mods/local-ci/main.js"].decode()
    assert "@WSL_" not in main
    assert 'const MACHINE = "ma\\"chine";' in main
    assert '"/mnt/c/Users/Fixture/.config/herdr-app"' in main
    assert bound["mods/local-ci/collect.py"] == (MOD / "collect.py").read_bytes()


def test_bound_mod_has_valid_javascript_syntax(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available")
    main = profile.local_ci_mod(Path("/mnt/c/app"), "wsl")["mods/local-ci/main.js"]
    target = tmp_path / "main.mjs"
    target.write_bytes(main)
    result = subprocess.run([node, "--check", str(target)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_mod_is_read_only_and_has_no_in_app_notifications_or_html():
    source = (MOD / "main.js").read_text()
    for forbidden in ("writeTextFile", "readTextFile", "innerHTML", "document.", "fetch(", "http://", "https://"):
        assert forbidden not in source
    herdr_import = next(line for line in source.splitlines() if line.endswith('from "herdr";'))
    assert "notify" not in herdr_import and "playSound" not in herdr_import  # no in-app toast channel
    assert 'exec("python3"' in source and "{ on: MACHINE" in source
    # The panel only asks the collector for snapshots and preferences; it never runs CI.
    commands = set(re.findall(r'"(snapshot|prefs|notify|roots)"', source))
    assert commands <= {"snapshot", "prefs"}
    assert "devxkit" not in source.lower().replace("devxkit local ci", "")
    assert not list(MOD.glob("*.html"))


def test_collector_and_mod_ship_without_secrets_or_private_paths():
    for path in (*MOD.iterdir(), *NOTIFIER.iterdir()):
        if not path.is_file() or path.suffix == ".pyc":
            continue
        text = path.read_text()
        assert not re.search(r"(?i)(secret|password|api[_-]?key)\s*[:=]", text), path
        assert "/home/" not in text and "C:\\Users" not in text, path


# ------------------------------------------------------------------ the Windows notifier host script


def test_notifier_script_contract():
    text = (NOTIFIER / "Herdr-LocalCI-Notifier.ps1").read_text()
    assert "--exec python3" in text and "Invoke-Expression" not in text and "iex " not in text.lower()
    assert 'silent="true"' in text  # sound is off unless the collector preference says so
    assert "ms-winsoundevent:Notification.Default" in text
    # No activation target is registered: the toast is not clickable and nothing can be launched from it.
    for forbidden in ("activationType", "launch=", "protocol", "Start-Process", "Register-ScheduledTask", "reg add"):
        assert forbidden not in text
    assert "--dry-run" in text and "TestToast" in text
    assert "[string]$ConfigPath," in text
    assert text.index("if ($TestToast)") < text.index("$ConfigPath = Join-Path $root")
    assert "Local\\WorkstationKit.HerdrLocalCI.Notifier" in text  # single instance
    assert "Herdr" not in re.sub(r"(?s)<#.*?#>", "", text).replace("Herdr-LocalCI", "").replace("HerdrLocalCI", "")
    cmd = (NOTIFIER / "Herdr-LocalCI-Notifier.cmd").read_text()
    assert "-WindowStyle Hidden" in cmd and "Bypass" not in cmd
    assert '-ConfigPath "%~dp0notifier.json"' in cmd


def test_notifier_vbs_starts_hidden_and_returns_child_status():
    text = (NOTIFIER / "Herdr-LocalCI-Notifier.vbs").read_text()
    assert 'GetParentFolderName(WScript.ScriptFullName)' in text
    assert 'powershell.exe -NoProfile -NonInteractive -File' in text
    assert r'folder & "\Herdr-LocalCI-Notifier.ps1"""' in text
    assert r'folder & "\notifier.json"""' in text
    assert 'WScript.Quit shell.Run(command, 0, True)' in text
    assert 'Bypass' not in text


def test_notifier_script_parses_on_windows_powershell_when_available():
    powershell = shutil.which("powershell.exe")
    if powershell is None:
        pytest.skip("Windows PowerShell is not reachable from this environment")
    script = (NOTIFIER / "Herdr-LocalCI-Notifier.ps1").read_bytes()
    command = ("$t=[Console]::In.ReadToEnd(); $e=$null; $k=$null; "
               "$null=[System.Management.Automation.Language.Parser]::ParseInput($t,[ref]$k,[ref]$e); @($e).Count")
    result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", command],
                            input=script, capture_output=True, check=False, timeout=60)
    assert result.stdout.decode().strip() == "0"


def test_notifier_configuration_binds_distro_and_collector_and_rejects_bad_names():
    payload = profile.notifier_payload(Path("/mnt/c/Users/Fixture/.config/herdr-app"), "Ubuntu")
    config = json.loads(payload["notifier.json"])
    assert config == {"distro": "Ubuntu", "interval_seconds": 10,
                      "collector": "/mnt/c/Users/Fixture/.config/herdr-app/mods/local-ci/collect.py"}
    assert set(payload) == {*profile.NOTIFIER_FILES, "notifier.json"}
    for bad in ('Ub"untu', "a b", "", "x" * 65, "$(id)"):
        with pytest.raises(ValueError, match="distribution name"):
            profile.notifier_payload(Path("/mnt/c/app"), bad)


# ------------------------------------------------------------------ upgrading an installed Capacity profile


@pytest.fixture
def installed(tmp_path):
    """A synthetic approved personal Capacity profile with private data that must survive."""
    app = tmp_path / "app"
    (app / "layouts").mkdir(parents=True)
    (app / "layouts/capacity.json").write_text(json.dumps(BASELINE, indent=2) + "\n")
    for name in profile.LAYOUTS:
        if name != "capacity":
            (app / f"layouts/{name}.json").write_text("{}")
    for name in profile.CAPACITY_LABS:
        (app / f"layouts/{name}.json").write_text('{"private": "lab"}')
    (app / "keys.json").write_text('{"global":{"fixture":"key"}}')
    (app / "settings.json").write_text('{"appearance":"dark","fixture-private-setting":"example-private-value"}')
    for name in ("shared.json", "view.json", "installed.json", "seen.json"):
        (app / name).write_text(f"synthetic private {name}")
    for name, sources in profile.CAPACITY_USAGE_MODS.items():
        folder = app / "mods" / name
        folder.mkdir(parents=True)
        for source in sources:
            (folder / source).write_text("synthetic static asset")
        (folder / "mod.json").write_text('{"place":"none"}')
    (app / "mods/usage-bar/main.js").write_text(
        '["codex","cursor","openai","openai-codex","opencode-go","auth","check","--no-refresh","--json"]')
    (app / "mods/opencode-usage/main.js").write_text("go-quota.mjs providerChip collect_claude.py")
    inventory = json.loads((ASSETS / "capacity-static.json").read_bytes())
    for name, sources in inventory["capacity"].items():
        for source in sources:
            target = app / "mods" / name / source
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('{"place":"none"}' if source == "mod.json" else "synthetic static asset")
    (app / "mods/private-extra").mkdir()
    (app / "mods/private-extra/main.js").write_text("private mod not in the profile")
    return app


def tree_digest(root, skip=()):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.relative_to(root).as_posix() not in skip}


def test_dry_run_changes_nothing_and_lists_exactly_the_additions(installed, tmp_path, capsys):
    before = tree_digest(installed)
    profile.upgrade_local_ci(installed, None, tmp_path / "backup", "wsl", None, dry_run=True)
    assert tree_digest(installed) == before and not (tmp_path / "backup").exists()
    planned = capsys.readouterr().out.splitlines()
    assert planned[0] == "replace app/layouts/capacity.json"
    assert sorted(planned[1:]) == sorted(f"create app/mods/local-ci/{name}" for name in profile.local_ci_inventory())


def test_upgrade_preserves_private_settings_and_every_other_file(installed, tmp_path):
    before = tree_digest(installed)
    backup = tmp_path / "backup"
    profile.upgrade_local_ci(installed, None, backup, "wsl", None, dry_run=False)
    after = tree_digest(installed)
    changed = {name for name in before if before[name] != after.get(name)}
    assert changed == {"layouts/capacity.json"}
    added = set(after) - set(before)
    assert added == {f"mods/local-ci/{name}" for name in profile.local_ci_inventory()}
    assert (installed / "settings.json").read_text().count("example-private-value") == 1
    assert (installed / "mods/private-extra/main.js").read_text() == "private mod not in the profile"
    layout = json.loads((installed / "layouts/capacity.json").read_text())
    assert [n["id"] for n in sidebar_lists(layout)["children"]] == [
        "spaces", "agents", "local-ci", "delivery-pipelines", "ci-runs"]
    assert layout == json.loads((ASSETS / "layouts/capacity.json").read_text())
    assert 'const MACHINE = "wsl";' in (installed / "mods/local-ci/main.js").read_text()
    assert str(installed) in (installed / "mods/local-ci/main.js").read_text()


def test_upgrade_is_idempotent_and_rolls_back_exactly(installed, tmp_path, capsys):
    before = tree_digest(installed)
    backup = tmp_path / "backup"
    profile.upgrade_local_ci(installed, None, backup, "wsl", None, dry_run=False)
    capsys.readouterr()
    profile.upgrade_local_ci(installed, None, tmp_path / "second", "wsl", None, dry_run=True)
    assert capsys.readouterr().out == ""  # nothing left to change
    profile.rollback({"app": installed}, backup)
    assert tree_digest(installed) == before
    profile.rollback({"app": installed}, backup)  # retryable
    assert tree_digest(installed) == before


def test_rollback_refuses_to_clobber_later_operator_edits(installed, tmp_path):
    backup = tmp_path / "backup"
    profile.upgrade_local_ci(installed, None, backup, "wsl", None, dry_run=False)
    (installed / "layouts/capacity.json").write_text('{"operator": "edit"}')
    with pytest.raises(ValueError, match="Changed since apply"):
        profile.rollback({"app": installed}, backup)
    assert (installed / "layouts/capacity.json").read_text() == '{"operator": "edit"}'


def test_upgrade_with_notifier_installs_host_files_and_rolls_them_back(installed, tmp_path):
    notifier, backup = tmp_path / "notifier", tmp_path / "backup"
    profile.upgrade_local_ci(installed, notifier, backup, "wsl", "Ubuntu", dry_run=False)
    assert sorted(p.name for p in notifier.iterdir()) == sorted([*profile.NOTIFIER_FILES, "notifier.json"])
    assert json.loads((notifier / "notifier.json").read_text())["distro"] == "Ubuntu"
    profile.rollback({"app": installed, "notifier": notifier}, backup)
    assert list(notifier.iterdir()) == []
    with pytest.raises(ValueError, match="different target directories"):
        profile.rollback({"app": installed}, backup)
    with pytest.raises(ValueError, match="separate from the App home"):
        profile.upgrade_local_ci(installed, installed / "nested", tmp_path / "b2", "wsl", None, dry_run=True)


def test_upgrade_refuses_unapproved_profiles_before_writing(installed, tmp_path):
    (installed / "mods/opencode-usage/go-quota.mjs").unlink()
    (installed / "mods/opencode-usage/main.js").write_text("changed")
    with pytest.raises(ValueError, match="Missing or incompatible static asset|local fallback"):
        profile.upgrade_local_ci(installed, None, tmp_path / "backup", "wsl", None, dry_run=False)
    assert not (installed / "mods/local-ci").exists() and not (tmp_path / "backup").exists()


@pytest.mark.parametrize("machine", ["", "   ", "bad\nname", "x" * 129])
def test_upgrade_requires_an_exact_machine_name(installed, tmp_path, machine):
    with pytest.raises(ValueError, match="machine name"):
        profile.upgrade_local_ci(installed, None, tmp_path / "backup", machine.strip(), None, dry_run=False)


def test_profile_without_local_ci_stays_adoptable_and_with_it_is_hash_tracked(installed, tmp_path):
    manifest = tmp_path / "before.json"
    profile.preserve(installed, manifest, verify=False)
    profile.upgrade_local_ci(installed, None, tmp_path / "backup", "wsl", None, dry_run=False)
    with pytest.raises(ValueError, match="static assets or App root changed"):
        profile.preserve(installed, manifest, verify=True)  # the layout changed on purpose: re-adopt
    adopted = tmp_path / "after.json"
    profile.preserve(installed, adopted, verify=False)
    record = json.loads(adopted.read_text())["sha256"]
    assert "mods/local-ci/collect.py" in record and "mods/local-ci/main.js" in record
    assert b"example-private-value" not in adopted.read_bytes()
    profile.preserve(installed, adopted, verify=True)
    (installed / "mods/local-ci/collect.py").write_text("tampered")
    with pytest.raises(ValueError, match="static assets or App root changed"):
        profile.preserve(installed, adopted, verify=True)


def test_adoption_requires_every_local_ci_file_once_the_layout_uses_it(installed, tmp_path):
    profile.upgrade_local_ci(installed, None, tmp_path / "backup", "wsl", None, dry_run=False)
    (installed / "mods/local-ci/spinner.svg").unlink()
    with pytest.raises(ValueError, match="Missing or incompatible static asset"):
        profile.preserve(installed, tmp_path / "manifest.json", verify=False)


def test_command_line_upgrade_and_rollback(installed, tmp_path, capsys, monkeypatch):
    backup, notifier = tmp_path / "backup", tmp_path / "notifier"
    argv = ["herdr_app_profile.py", "local-ci-apply", "--app-root", str(installed), "--backup", str(backup),
            "--wsl-machine", "wsl", "--wsl-distro", "Ubuntu", "--notifier-dir", str(notifier)]
    monkeypatch.setattr("sys.argv", argv)
    profile.main()
    assert (installed / "mods/local-ci/main.js").is_file() and (notifier / "notifier.json").is_file()
    monkeypatch.setattr("sys.argv", ["herdr_app_profile.py", "rollback", "--app-root", str(installed),
                                     "--backup", str(backup), "--notifier-dir", str(notifier)])
    profile.main()
    assert not (installed / "mods/local-ci").exists() or not any((installed / "mods/local-ci").iterdir())
    monkeypatch.setattr("sys.argv", ["herdr_app_profile.py", "local-ci-dry-run", "--app-root", str(installed),
                                     "--backup", str(tmp_path / "b3")])
    with pytest.raises(SystemExit) as stopped:
        profile.main()
    assert stopped.value.code == 2  # --wsl-machine is required
    capsys.readouterr()



def test_agents_upgrade_preserves_geometry_and_native_source_and_rolls_back(installed, tmp_path, monkeypatch):
    native = installed / "mods/agents"
    native.mkdir(parents=True)
    fixture = b'function find(node, id) {\n    this.folded = new Set();\n    return v_flex()\n      .size_full()\n      .min_h(0)\n      .bg(t.chrome)\n      .when(list.length === 0 && !collapsed, fn);\n'
    (native / "main.js").write_bytes(fixture)
    (native / "mod.json").write_text('{"place":"none","title":"Agents"}')
    monkeypatch.setattr(profile, "AGENTS_NATIVE_HASH", hashlib.sha256(fixture).hexdigest())
    profile.upgrade_local_ci(installed, None, tmp_path / "local-ci", "wsl", None, dry_run=False)
    before = tree_digest(installed)
    original_layout = json.loads((installed / "layouts/capacity.json").read_bytes())
    backup = tmp_path / "agents-backup"
    profile.upgrade_agents(installed, backup, "wsl", dry_run=True)
    assert tree_digest(installed) == before
    profile.upgrade_agents(installed, backup, "wsl", dry_run=False)
    after = tree_digest(installed)
    assert {name for name in before if before[name] != after.get(name)} == {"layouts/capacity.json"}
    layout = json.loads((installed / "layouts/capacity.json").read_bytes())
    block = next(n for n in nodes(layout) if n["id"] == "agents")
    assert block["content"] == {"mod": "wsk-agents"}
    block["content"] = {"mod": "agents"}
    assert layout == original_layout
    assert (native / "main.js").read_bytes() == fixture
    assert profile.add_local_ci(json.loads((installed / "layouts/capacity.json").read_bytes())) == json.loads((installed / "layouts/capacity.json").read_bytes())
    manifest = tmp_path / "agents-manifest.json"
    profile.preserve(installed, manifest, verify=False)
    assert "mods/wsk-agents/native_agent_status.py" in json.loads(manifest.read_text())["sha256"]
    profile.preserve(installed, manifest, verify=True)
    profile.rollback({"app": installed}, backup)
    assert tree_digest(installed) == before
