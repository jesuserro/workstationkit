#!/usr/bin/env python3
"""Deterministic contracts for make tooling-open / tooling_open.py."""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "maintenance" / "tooling_open.py"
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "tooling-open"


def _load():
    spec = importlib.util.spec_from_file_location("tooling_open", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_markdown_to_safe_html_escapes_and_csp() -> None:
    mod = _load()
    md = (FIXTURE_ROOT / "runs" / "20260101T000000Z-1" / "tooling.md").read_text(encoding="utf-8")
    out = mod.markdown_to_safe_html(md, title='evil<title>&"')
    assert "Content-Security-Policy" in out
    assert "default-src 'none'" in out
    assert "<script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<td>Codex</td>" in out
    assert "<td>gitnexus</td>" in out
    assert "<td>serena</td>" in out
    assert "evil|pipe" in out
    assert "evil&lt;title&gt;&amp;" in out
    assert "style-src" in out


def test_windows_path_to_file_url_handles_drive_and_unc() -> None:
    mod = _load()
    assert mod.windows_path_to_file_url(r"C:\Users\x\tooling.html") == "file:///C:/Users/x/tooling.html"
    assert mod.windows_path_to_file_url(r"\\wsl$\Ubuntu\home\j\tooling.html") == (
        "file://wsl$/Ubuntu/home/j/tooling.html"
    )


def test_resolve_latest_prefers_latest_tsv_then_scan(tmp_path: Path) -> None:
    mod = _load()
    older = tmp_path / "runs" / "20250101T000000Z-1"
    newer = tmp_path / "runs" / "20260101T000000Z-2"
    older.mkdir(parents=True)
    newer.mkdir(parents=True)
    (older / "tooling.md").write_text("| a |\n| --- |\n| 1 |\n", encoding="utf-8")
    (newer / "tooling.md").write_text("| b |\n| --- |\n| 2 |\n", encoding="utf-8")
    assert mod.resolve_latest_tooling_md(tmp_path) == newer / "tooling.md"
    (tmp_path / "latest.tsv").write_text(
        f"status=PASS\nrun={older}\nexit=0\n",
        encoding="utf-8",
    )
    assert mod.resolve_latest_tooling_md(tmp_path) == older / "tooling.md"


def test_cli_never_run_and_writes_html_without_open(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["XDG_STATE_HOME"] = str(tmp_path / "empty")
    res = subprocess.run(
        ["python3", str(MODULE_PATH), "--no-open"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
        env=env,
    )
    assert res.returncode == 0
    assert "tooling=never-run" in res.stdout
    assert not (tmp_path / "empty").exists() or not any((tmp_path / "empty").rglob("*"))

    state = tmp_path / "state" / "dotfiles" / "manual-maintenance"
    run = state / "runs" / "20260101T000000Z-1"
    run.mkdir(parents=True)
    sample = FIXTURE_ROOT / "runs" / "20260101T000000Z-1" / "tooling.md"
    (run / "tooling.md").write_text(sample.read_text(encoding="utf-8"), encoding="utf-8")
    (state / "latest.tsv").write_text(f"run={run}\nstatus=PASS\n", encoding="utf-8")
    env["XDG_STATE_HOME"] = str(tmp_path / "state")
    res = subprocess.run(
        ["python3", str(MODULE_PATH), "--no-open", "--print-url"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
        env=env,
    )
    assert res.returncode == 0, res.stderr
    assert f"TOOLING_MD={run / 'tooling.md'}" in res.stdout
    html_path = run / "tooling.html"
    assert html_path.is_file()
    body = html_path.read_text(encoding="utf-8")
    assert "&lt;script&gt;" in body
    assert "<script>" not in body
    assert "Content-Security-Policy" in body
    assert "TOOLING_URL=" in res.stdout


def test_makefile_and_docs_wire_tooling_open_and_pin_frozen() -> None:
    makefile = (ROOT / "maintenance.mk").read_text(encoding="utf-8")
    help_text = (ROOT / "tests" / "Makefile.tests").read_text(encoding="utf-8")
    manual = (ROOT / "docs" / "MANUAL_MAINTENANCE.md").read_text(encoding="utf-8")
    tooling = (ROOT / "docs" / "WSL_TOOLING_REPORT.md").read_text(encoding="utf-8")
    pkc = (ROOT / "docs" / "PKC_TOOLCHAIN.md").read_text(encoding="utf-8")
    mcp = (ROOT / "docs" / "MCP_QUICKREF.md").read_text(encoding="utf-8")
    assert "tooling-open:" in makefile
    assert "tooling-open" in help_text
    assert "tooling.md" in manual and "tooling-open" in manual
    assert "PIN-FROZEN" in manual and "PIN-FROZEN" in pkc
    assert "single source" in tooling.lower() or "única fuente" in manual.lower()
    assert "Serena" in mcp and "GitNexus" in mcp
    assert "tooling-open" in tooling


def test_status_mapping_counters_filter_and_injection_safety():
    mod = _load()
    statuses = [
        ("version changed", "updated", "false"),
        ("no baseline; WinGet updated -> 2.0 (verified)", "updated", "false"),
        ("no baseline; WinGet updated -> unknown/not verified (verified)", "unknown", "true"),
        ("unchanged", "unchanged", "false"),
        ("missing", "missing", "true"),
        ("unchanged; WinGet FAILED exit=1; candidate 2", "error", "true"),
        ("version changed; WinGet held: intentional pin; candidate 2 not applied", "hold", "true"),
        ("unknown", "unknown", "true"),
        ("project-local", "project-local", "false"),
        ("devshell-only", "devshell-only", "false"),
        ("optional", "optional", "false"),
        ('updated\" onclick=\"alert(1)', "unknown", "true"),
        ("unchanged; update available, not applied", "unchanged", "false"),
    ]
    md = "| Tool | Status |\n| --- | --- |\n" + "\n".join(
        f"| &lt;img src=x onerror=alert(1)&gt; | {status} |" for status, _, _ in statuses
    )
    out = mod.markdown_to_safe_html(md)
    for _, status, attention in statuses:
        assert f'class="status-{status}" data-attention="{attention}"' in out
    assert "UPDATED: 2" in out and "UNKNOWN: 3" in out and "UNCHANGED: 2" in out
    assert '<img ' not in out and '<script' not in out and 'onclick="' not in out
    assert "&lt;img src=x onerror=alert(1)&gt;" in out
    assert '<label for="attention-only">' in out
    assert '#attention-only:checked~.report tr[data-attention=false]{display:none}' in out
    # No classification from unrelated table cells or from tables without Status.
    plain = mod.markdown_to_safe_html("| Tool | Note |\n| --- | --- |\n| ERROR | UPDATED |")
    assert '<tr class="status-' not in plain
    assert "UPDATED: 0" in plain


def test_missing_transition_and_malformed_rows_are_not_successes():
    mod = _load()
    header = ["Before", "Current (after)", "Status"]
    assert mod._row_status(header, ["1", "missing", "availability changed"])[1] == "missing"
    assert mod._row_status(header, ["missing", "1", "availability changed"])[1] == "unknown"
    assert mod._row_status(header, ["1"])[1] == "unknown"
    assert mod._row_status(None, ["updated"]) is None


def test_accessibility_contrast_dark_mode_and_small_screen_contracts():
    import re

    out = _load().markdown_to_safe_html("| Tool | Status |\n| --- | --- |\n| sample | missing |")
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in out
    assert 'scope="col"' in out and 'tabindex="0"' in out
    assert 'aria-hidden="true"' in out and '> MISSING</strong>' in out
    assert "position:sticky;top:0" in out and "overflow:auto" in out
    assert "@media(max-width:600px)" in out and "overflow-wrap:anywhere" in out
    assert ":focus-visible" in out

    def luminance(color):
        channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels]
        return sum(c * weight for c, weight in zip(linear, (.2126, .7152, .0722)))

    palettes = re.findall(r":root\{([^}]+)\}", out)
    assert len(palettes) == 2  # default light and explicit dark preference
    for palette in palettes:
        colors = dict(re.findall(r"--([a-z-]+):(#[0-9a-f]{6})", palette))
        for foreground, background in [("fg", "bg"), ("fg", "head"), ("fg", "grey-bg"),
                                       ("green", "green-bg"), ("amber", "amber-bg"),
                                       ("red", "red-bg"), ("muted", "grey-bg"), ("muted", "bg")]:
            light, dark = sorted([luminance(colors[foreground]), luminance(colors[background])], reverse=True)
            assert (light + .05) / (dark + .05) >= 4.5, (foreground, background, palette)
