"""Native supplemental mod contracts and its dependency-free JS fixtures."""

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
MOD = ROOT / "config/windows/herdr-app/agent-processes"


def test_fallback_javascript_fixtures():
    result = subprocess.run(
        ["node", "--test", "tests/js/herdr_native_agents_fallback.test.mjs"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_mod_javascript_parses_after_profile_machine_substitution():
    for name in ("fallback.js", "presence.js"):
        source = (MOD / name).read_text().replace("@WSL_MACHINE@", json.dumps("fixture-wsl"))
        result = subprocess.run(
            ["node", "--input-type=module", "--check"],
            input=source,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr


def test_supplement_is_read_only_and_never_turns_presence_into_activity():
    main = (MOD / "presence.js").read_text()
    fallback = (MOD / "fallback.js").read_text()
    assert 'exec("devxkit", ["agent", "status", "--json"]' in main
    assert "checking()" in main
    assert "window()?.visible" in main
    assert ".on_click" not in main
    assert 'from "herdr";' in main
    assert " run," not in main and "{ run," not in main
    assert "status: null" in fallback
    assert 'activity: "unknown"' in fallback
    assert "process.env" not in fallback
    assert "argv" not in fallback
    assert "transcript_path" not in fallback


def test_osc_adapter_has_no_cross_process_or_hidden_console_delivery():
    source = (MOD / "native_agent_status.py").read_text()
    assert 'os.open("/dev/tty"' in source
    assert '["hc", "get", terminal_id, "--json"]' in source
    assert "AttachConsole" not in source
    assert "CONOUT$" not in source
    assert "FreeConsole" not in source
    assert 'os.open("/proc' not in source
    assert "shell=True" not in source


def test_native_agents_patch_is_bounded_and_fails_closed(monkeypatch):
    import hashlib
    import importlib.util
    import pytest

    spec = importlib.util.spec_from_file_location("herdr_profile_agents", ROOT / "scripts/herdr_app_profile.py")
    assert spec and spec.loader
    profile = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(profile)
    fixture = b'function find(node, id) {\n    this.folded = new Set();\n    return v_flex()\n      .size_full()\n      .min_h(0)\n      .bg(t.chrome)\n      .when(list.length === 0 && !collapsed, fn);\n'
    monkeypatch.setattr(profile, "AGENTS_NATIVE_HASH", hashlib.sha256(fixture).hexdigest())
    patched = profile.patch_native_agents(fixture)
    assert patched.count(b"initPresence(this, cx)") == 1
    assert patched.count(b"rows.push(...presence)") == 1
    assert b"rows.length === 0 && !collapsed" in patched
    with pytest.raises(ValueError, match="differs from verified"):
        profile.patch_native_agents(fixture + b"// drift")
    assert profile.patch_native_agents(fixture.replace(b"\n", b"\r\n")) == patched


def test_native_presence_is_in_same_panel_and_read_only():
    source = (MOD / "presence.js").read_text().replace("@WSL_MACHINE@", json.dumps("fixture-wsl"))
    result = subprocess.run(["node", "--input-type=module", "--check"], input=source,
                            text=True, capture_output=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    assert "mergeProcessPresence(agents(), terminals()" in source
    assert 'Present · status unknown' in source
    assert ".on_click" not in source
    assert "row.project || row.repo_root || row.terminal" in source
    layout = json.loads((ROOT / "config/windows/herdr-app/layouts/capacity.json").read_text())
    def walk(node):
        yield node
        for child in node.get("children", []):
            yield from walk(child)
    assert [n["id"] for n in next(n for n in walk(layout) if n["id"] == "sidebar-lists")["children"]] == ["spaces", "agents", "local-ci", "delivery-pipelines", "ci-runs"]
