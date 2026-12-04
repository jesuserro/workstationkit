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
    for name in ("fallback.js", "main.js"):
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
    main = (MOD / "main.js").read_text()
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
    assert json.loads((MOD / "mod.json").read_text()) == {"place": "none", "title": "Agent processes"}


def test_osc_adapter_has_no_cross_process_or_hidden_console_delivery():
    source = (MOD / "native_agent_status.py").read_text()
    assert 'os.open("/dev/tty"' in source
    assert '["hc", "get", terminal_id, "--json"]' in source
    assert "AttachConsole" not in source
    assert "CONOUT$" not in source
    assert "FreeConsole" not in source
    assert 'os.open("/proc' not in source
    assert "shell=True" not in source
