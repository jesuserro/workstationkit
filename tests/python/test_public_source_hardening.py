"""Public trust boundaries and local-only preservation, using synthetic paths."""

import importlib.util
import json
import runpy
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_public_codex_trust_has_only_reviewed_workstation_roots():
    template = tomllib.loads((ROOT / "config/home/codex-config.toml").read_text())
    assert template["projects"] == {
        path: {"trust_level": "trusted"}
        for path in (
            "/home/jesus/workstationkit",
            "/home/jesus/dotfiles",
            "/home/jesus/.local/share/firstmate-src",
            "/home/jesus/.local/state/firstmate/dotfiles/projects/dotfiles",
        )
    }


def test_codex_generator_keeps_only_public_template_trust():
    generator = runpy.run_path(str(ROOT / "scripts/generate-mcp-configs.py"))
    template = (ROOT / "config/home/codex-config.toml").read_text()
    rendered = generator["merge_codex_productive"](
        template, '[mcp_servers.synthetic]\ncommand = "example-server"\n'
    )
    parsed = tomllib.loads(rendered)
    assert parsed["projects"] == tomllib.loads(template)["projects"]
    assert set(parsed["mcp_servers"]) == {"synthetic"}


def run_sync(template, target, *args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/codex-config-sync.py"),
         "--template", str(template), "--target", str(target), *args],
        capture_output=True, text=True, check=False,
    )


def test_local_exact_trust_survives_sync_without_expanding_roots(tmp_path):
    template = tmp_path / "template.toml"
    target = tmp_path / "config.toml"
    template.write_text('model = "new"\n[projects."/srv/workstation"]\ntrust_level = "trusted"\n')
    # Include an escaped path to exercise valid TOML quoting without private data.
    local_path = '/srv/projects/example-site/worktree "two"'
    local = (
        'model = "old"\n[projects."/srv/workstation"]\ntrust_level = "untrusted"\n'
        f'[projects.{json.dumps(local_path)}]\ntrust_level = "trusted"\n'
        '[hooks.state."/srv/projects/example-site/hooks.json:start:0:0"]\n'
        'trusted_hash = "synthetic-approval"\n'
    )
    target.write_text(local)
    result = run_sync(template, target)
    assert result.returncode == 0, result.stderr
    assert target.read_text() == local
    result = run_sync(template, target, "--update")
    assert result.returncode == 0, result.stderr
    updated = tomllib.loads(target.read_text())
    assert updated["model"] == "new"
    assert updated["projects"] == {
        "/srv/workstation": {"trust_level": "untrusted"},
        local_path: {"trust_level": "trusted"},
    }
    assert updated["hooks"]["state"] == tomllib.loads(local)["hooks"]["state"]
    assert local_path not in result.stdout + result.stderr
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    first_update = target.read_bytes()
    assert run_sync(template, target, "--update").returncode == 0
    assert target.read_bytes() == first_update
    assert "example-site" not in template.read_text()
    fresh = tmp_path / "fresh.toml"
    assert run_sync(template, fresh).returncode == 0
    assert tomllib.loads(fresh.read_text())["projects"] == {
        "/srv/workstation": {"trust_level": "trusted"}
    }


def test_legacy_store_migration_preserves_local_trust_and_rollback(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "codex_sync_hardening", ROOT / "scripts/codex-config-sync.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    store = tmp_path / "synthetic-store"
    store.mkdir()
    monkeypatch.setattr(module, "NIX_STORE", store)
    source = store / "config.toml"
    source.write_text('[projects."/srv/projects/example-site/worktree"]\ntrust_level = "trusted"\n')
    target = tmp_path / "config.toml"
    target.symlink_to(source)
    template = tmp_path / "template.toml"
    template.write_text('model = "new"\n')
    assert module.sync(template, target, update=False) == "migrated"
    assert not target.is_symlink()
    assert tomllib.loads(target.read_text())["projects"] == tomllib.loads(source.read_text())["projects"]
    assert source.read_text().startswith('[projects.')
    assert module.rollback(target) == "rolled-back"
    assert target.is_symlink() and target.resolve() == source


@pytest.mark.parametrize("local", [
    '[projects."relative"]\ntrust_level = "trusted"\n',
    '[projects."/srv/example"]\ntrust_level = "unknown"\n',
    '[projects."/srv/example"\n',
])
def test_invalid_local_trust_fails_without_changing_operational_config(tmp_path, local):
    template = tmp_path / "template.toml"
    target = tmp_path / "config.toml"
    template.write_text('model = "new"\n')
    target.write_text(local)
    assert run_sync(template, target, "--update").returncode != 0
    assert target.read_text() == local


def test_dynamic_mcp_dependencies_are_disclosed():
    config = tomllib.loads((ROOT / "config/home/codex-config.toml").read_text())
    docs = (ROOT / "docs/DEPENDENCIES.md").read_text()
    dynamic = {
        "context7": "@upstash/context7-mcp",
        "sequential-thinking": "@modelcontextprotocol/server-sequential-thinking",
        "obsidian": "@bitbonsai/mcpvault",
        "playwright": "@executeautomation/playwright-mcp-server",
        "fetch": "mcp-server-fetch",
        "opentelemetry": "opentelemetry-mcp",
        "excalidraw_canvas": "ghcr.io/yctimlin/mcp_excalidraw:latest",
    }
    for server, package in dynamic.items():
        assert package in config["mcp_servers"][server]["args"]
        assert package in docs
    assert "operator-reviewed dynamic boundary" in docs
    assert "no pin guarantee" in docs


def test_unattributed_legacy_networking_snippet_is_retired():
    assert not (ROOT / "wsl2tolan").exists()
    assert "wsl2tolan" in (ROOT / "docs/WORKSTATION_CUTOVER.md").read_text()
