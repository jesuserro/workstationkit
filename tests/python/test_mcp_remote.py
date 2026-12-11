"""Remote MCP generation: read-only OAuth shape, no credentials, strict drift."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclass resolution needs the registered module
    spec.loader.exec_module(module)
    return module


g = load("generate_mcp_configs", "scripts/generate-mcp-configs.py")
r = load("neon_readiness_mcp", "scripts/neon_readiness.py")
URL = "https://mcp.neon.tech/mcp?readonly=true"


def test_generated_neon_entries_are_exactly_read_only_oauth():
    import tomllib

    home = ROOT / "config/home"
    assert json.loads((home / "cursor-mcp.json").read_text())["mcpServers"]["neon"] == {"url": URL}
    assert tomllib.loads((home / "codex-config.toml").read_text())["mcp_servers"]["neon"] == {
        "url": URL, "scopes": ["read"], "enabled": True}
    assert json.loads((home / "opencode.json").read_text())["mcp"]["servers"]["neon"] == {
        "type": "remote", "url": URL, "oauth": {"scope": "read"}}
    assert r.declared_mcp() == dict.fromkeys(("cursor", "codex", "opencode"), "READ_ONLY")


def test_existing_postgres_mcp_is_preserved():
    launcher = "/home/jesus/.local/bin/mcp-postgres-launcher"
    home = ROOT / "config/home"
    assert json.loads((home / "cursor-mcp.json").read_text())["mcpServers"]["postgres"]["command"] == launcher
    assert json.loads((home / "opencode.json").read_text())["mcp"]["servers"]["postgres"]["command"] == [launcher]
    assert f'[mcp_servers.postgres]\ncommand = "{launcher}"' in (home / "codex-config.toml").read_text()


@pytest.mark.parametrize("surface,change", [
    ("cursor", {"url": "https://mcp.neon.tech/mcp"}),
    ("cursor", {"headers": {"Authorization": "x"}}),
    ("codex", {"bearer_token_env_var": "NEON_API_KEY"}),
    ("codex", {"scopes": ["read", "write"]}),
    ("opencode", {"oauth": {"scope": "read", "clientSecret": "x"}}),
])
def test_any_remote_auth_or_scope_change_is_unexpected_drift(surface, change):
    recipe = g.MCP_SURFACE_RECIPES["neon"][surface]
    normalize = getattr(g, f"normalize_{surface}_entry")
    entry = {"id": "neon", "surfaces": {surface: {"enabled": True}}}
    rendered = getattr(g, f"norm_from_recipe_{surface}")(recipe)

    def findings(template):
        return g.classify_drift_surface(surface, [entry], {"neon"}, {"neon": normalize(template)}, {"neon": rendered})

    assert findings({**recipe, "enabled": True}) == []
    (finding,) = findings({**recipe, **change, "enabled": True})
    assert (finding.category, finding.bucket) == ("remote_mismatch", "UNEXPECTED_DRIFT")


def test_readiness_flags_unsafe_and_missing_declarations(tmp_path):
    home = tmp_path / "config/home"
    shutil.copytree(ROOT / "config/home", home)
    cursor = home / "cursor-mcp.json"
    cursor.write_text(cursor.read_text().replace("?readonly=true", ""))
    codex = home / "codex-config.toml"
    codex.write_text(codex.read_text().replace('scopes = ["read"]', 'bearer_token_env_var = "X"'))
    opencode = home / "opencode.json"
    data = json.loads(opencode.read_text())
    del data["mcp"]["servers"]["neon"]
    opencode.write_text(json.dumps(data))
    assert r.declared_mcp(tmp_path) == {"cursor": "UNSAFE", "codex": "UNSAFE", "opencode": "MISSING"}


def test_manifest_rejects_embedded_neon_api_keys():
    v = load("validate_mcp_manifest", "scripts/validate-mcp-manifest.py")
    assert v.scan_strings_for_leaks({"notes": "napi_" + "a" * 24})
    assert "neon" in v.EXPECTED_IDS


def test_opencode_v2_disabled_and_legacy_config_are_not_active(tmp_path):
    entry = g.normalize_opencode_entry({"type": "remote", "url": URL, "disabled": True})
    assert not entry.enabled
    path = tmp_path / "opencode.json"
    path.write_text(json.dumps({"mcp": {"neon": {"type": "remote", "url": URL}}}))
    with pytest.raises(ValueError, match="mcp.servers"):
        g.parse_opencode_template(path)


@pytest.mark.parametrize("body", ["a" * 36, "Ab._-" * 103 + "Z"], ids=["legacy", "stateless"])
def test_manifest_flags_github_app_tokens_without_echoing_them(body):
    validator = load("validate_mcp_manifest", "scripts/validate-mcp-manifest.py")
    token = "ghs_" + body
    values = [token, f"Authorization: Bearer {token}", f'GITHUB_TOKEN="{token}"']
    assert validator.scan_strings_for_leaks(values, "notes") == [
        f"possible token pattern in value at notes[{index}]" for index in range(len(values))
    ]
