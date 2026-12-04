"""Additive Cursor hook installation and exact rollback with synthetic files."""

import importlib.util
import json
from pathlib import Path
import shlex
import stat

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/herdr_native_agent_hooks.py"
SPEC = importlib.util.spec_from_file_location("herdr_native_agent_hooks", SCRIPT)
assert SPEC and SPEC.loader
hooks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hooks)

LEGACY = 'bash "$HOME/.cursor/herdr-agent-state.sh"'


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "cursor home" / "hooks.json"
    path.parent.mkdir()
    original = {
        "version": 1,
        "hooks": {
            "sessionStart": [{"command": LEGACY}],
            "preToolUse": [{"command": "./hooks/audit.sh", "matcher": "Shell"}],
        },
        "unmanaged": {"keep": True},
    }
    path.write_text(json.dumps(original, indent=4) + "\n")
    path.chmod(0o640)
    return path


@pytest.fixture
def helper(tmp_path):
    path = tmp_path / "profile with spaces" / "native_agent_status.py"
    path.parent.mkdir()
    path.write_text("# synthetic helper\n")
    return path


def test_plan_is_read_only_and_apply_preserves_legacy_then_rolls_back_exactly(
    target, helper, tmp_path, capsys,
):
    original = target.read_bytes()
    plan_backup = tmp_path / "plan backup"
    hooks.install(target, helper, plan_backup, dry_run=True)
    assert target.read_bytes() == original
    assert not plan_backup.exists()
    assert LEGACY not in capsys.readouterr().out

    backup = tmp_path / "private backup"
    hooks.install(target, helper, backup, dry_run=False)
    installed = target.read_bytes()
    config = json.loads(installed)
    assert config["unmanaged"] == {"keep": True}
    assert config["hooks"]["preToolUse"] == [{"command": "./hooks/audit.sh", "matcher": "Shell"}]
    assert config["hooks"]["sessionStart"][0] == {"command": LEGACY}
    assert config["hooks"]["sessionStart"][1] == {
        "command": f"python3 {shlex.quote(str(helper.absolute()))} cursor sessionStart",
        "timeout": 5,
    }
    for event in hooks.EVENTS:
        assert any(entry.get("command", "").endswith(f" cursor {event}")
                   for entry in config["hooks"][event])
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert stat.S_IMODE(backup.stat().st_mode) == 0o700
    assert stat.S_IMODE((backup / "before.json").stat().st_mode) == 0o600

    # Idempotent same-path application creates neither rows nor a backup.
    second = tmp_path / "second backup"
    hooks.install(target, helper, second, dry_run=False)
    assert json.loads(target.read_bytes()) == config
    assert not second.exists()

    target.write_text('{"version":1,"hooks":{},"operator":"later edit"}\n')
    with pytest.raises(ValueError, match="changed since installation"):
        hooks.rollback(target, backup)
    assert json.loads(target.read_bytes())["operator"] == "later edit"
    target.write_bytes(installed)
    hooks.rollback(target, backup)
    assert target.read_bytes() == original
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_new_config_rollback_removes_only_the_installed_file(helper, tmp_path):
    target = tmp_path / "new" / "hooks.json"
    backup = tmp_path / "backup"
    hooks.install(target, helper, backup, dry_run=False)
    assert target.exists()
    hooks.rollback(target, backup)
    assert not target.exists()
    assert not (tmp_path / "new" / "before.json").exists()


@pytest.mark.parametrize("conflict", [
    'node "$HOME/.cursor/herdr-desktop-status/status.mjs" stop',
    'printf "\\033]7501;state=idle:app=cursor\\033\\\\"',
])
def test_refuses_another_native_status_writer_without_changes(target, helper, tmp_path, conflict):
    original = target.read_bytes()
    config = json.loads(original)
    config["hooks"]["stop"] = [{"command": conflict}]
    target.write_text(json.dumps(config))
    original = target.read_bytes()
    with pytest.raises(ValueError, match="possible native Cursor OSC hook"):
        hooks.install(target, helper, tmp_path / "backup", dry_run=False)
    assert target.read_bytes() == original
    assert not (tmp_path / "backup").exists()


def test_refuses_changed_or_misfiled_workstationkit_hook(target, helper, tmp_path):
    config = json.loads(target.read_bytes())
    config["hooks"]["stop"] = [{"command": hooks.command(helper, "sessionStart")}]
    target.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="different WorkstationKit"):
        hooks.install(target, helper, tmp_path / "backup", dry_run=False)

    config["hooks"]["stop"] = [{"command": hooks.command(helper, "stop")}]
    target.write_text(json.dumps(config))
    other = tmp_path / "other" / "native_agent_status.py"
    other.parent.mkdir()
    other.write_text("# synthetic other helper\n")
    with pytest.raises(ValueError, match="different WorkstationKit"):
        hooks.install(target, other, tmp_path / "backup", dry_run=False)


def test_refuses_symlink_and_malformed_configs(target, helper, tmp_path):
    # Replace the regular fixture with a link without following it.
    target.unlink()
    target.symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="symlink"):
        hooks.install(target, helper, tmp_path / "backup", dry_run=False)
    target.unlink()
    target.write_text("not json")
    with pytest.raises(ValueError, match="not valid JSON"):
        hooks.install(target, helper, tmp_path / "backup", dry_run=False)


def test_duplicate_existing_adapter_is_not_replicated(target, helper, tmp_path):
    config = json.loads(target.read_bytes())
    config["hooks"]["stop"] = [
        {"command": hooks.command(helper, "stop")},
        {"command": hooks.command(helper, "stop")},
    ]
    target.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="Duplicate WorkstationKit"):
        hooks.install(target, helper, tmp_path / "backup", dry_run=False)
