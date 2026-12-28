"""Deterministic fake-wrapper contracts for the DevXKit delegators (v1.1.0 baseline).

The wrappers exec the pinned DevXKit CLI; these tests never require a real devxkit.
A fake ``devxkit`` on PATH controls version output, captured argv, stdout/stderr
and exit codes. Contracts: docs/runbooks/devxkit-consumer.md.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve()
GATE = ROOT / "scripts" / "lib" / "devxkit_delegator.sh"
GNX_STATUS = ROOT / "scripts" / "gnx-mcp-status.sh"
GNX_DEDUPE = ROOT / "scripts" / "gnx-mcp-dedupe.sh"
WORKSTATION = ROOT / "nix" / "modules" / "workstation.nix"
CUTOVER_VERSION = "1.1.0"
# The helper is the only executable pin authority; finalizing it needs no test edit.
CUTOVER_COMMIT = re.search(
    r'^DEVXKIT_CUTOVER_COMMIT="([0-9a-f]{40})"$', GATE.read_text(), re.MULTILINE
).group(1)
# Keep the gate's own dependencies resolvable while hiding the user uv tool.
BASE_PATH = "/usr/bin:/bin"


def _write_fake_devxkit(
    bin_dir: Path,
    version_line: str = f"devxkit {CUTOVER_VERSION}",
    version_exit: int = 0,
    call_exit: int = 0,
    trace: Path | None = None,
) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    devxkit = bin_dir / "devxkit"
    trace_line = f'printf \'%s\\n\' "$@" > "{trace}"' if trace else "true"
    devxkit.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "--version" ]]; then\n'
        f'  printf \'%s\\n\' "{version_line}"\n'
        f"  exit {version_exit}\n"
        "fi\n"
        f"{trace_line}\n"
        'printf \'fake stdout\\n\'\n'
        'printf \'fake stderr\\n\' >&2\n'
        f"exit {call_exit}\n",
        encoding="utf-8",
    )
    devxkit.chmod(0o755)
    return devxkit


def _run_gate(
    label: str,
    fail_exit: int,
    devxkit_args: list[str],
    path_entries: Path | None,
) -> subprocess.CompletedProcess[str]:
    script = (
        "set -euo pipefail\n"
        f'. "{GATE}"\n'
        f'devxkit_delegator_run {label} {fail_exit} {" ".join(devxkit_args)}'
    )
    env = dict(os.environ)
    env["PATH"] = f"{path_entries}:{BASE_PATH}" if path_entries else BASE_PATH
    return subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


def _run_script(script: Path, path_entries: Path | None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PATH"] = f"{path_entries}:{BASE_PATH}" if path_entries else BASE_PATH
    return subprocess.run(
        ["bash", str(script)],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


def test_gate_fails_closed_when_devxkit_missing() -> None:
    for label, fail_exit, args in (
        ("agent-status", 3, ["agent", "status", "--json"]),
        ("agent-tail", 3, ["agent", "tail", "codex", "--latest"]),
    ):
        result = _run_gate(label, fail_exit, args, path_entries=None)
        assert result.returncode == fail_exit
        assert f"[{label}] DevXKit CLI not found on PATH" in result.stderr
        assert result.stdout == ""
        assert f'devxkit @ git+https://github.com/jesuserro/devxkit.git@{CUTOVER_COMMIT}' in result.stderr
        assert 'devx @' not in result.stderr


def test_gate_fails_closed_on_old_installed_version(tmp_path: Path) -> None:
    # Synthetic legacy version: proves the current minimum rejects the old baseline.
    _write_fake_devxkit(tmp_path / "bin", version_line="devxkit 0.9.15")
    result = _run_gate(
        "agent-status", 3, ["agent", "status"], path_entries=tmp_path / "bin"
    )
    assert result.returncode == 3
    assert f"DevXKit {CUTOVER_VERSION}+ required" in result.stderr
    assert "found: 0.9.15" in result.stderr
    assert "Refusing; no legacy fallback." in result.stderr
    assert CUTOVER_COMMIT in result.stderr
    # The previous v1.0.1 consumer baseline (and any later 1.0.x) is now refused.
    for index, previous in enumerate(("1.0.1", "1.0.99")):
        bin_dir = tmp_path / f"bin-previous-{index}"
        _write_fake_devxkit(bin_dir, version_line=f"devxkit {previous}")
        result = _run_gate(
            "agent-tail", 3, ["agent", "tail", "codex"], path_entries=bin_dir
        )
        assert result.returncode == 3
        assert f"found: {previous}" in result.stderr
        assert result.stdout == ""
    # The gnx scripts keep their own failure exit (1), never the agent code.
    for script in (GNX_STATUS, GNX_DEDUPE):
        result = _run_script(script, path_entries=tmp_path / "bin")
        assert result.returncode == 1
        assert "no legacy fallback" in result.stderr


def test_gate_fails_closed_on_unreadable_version(tmp_path: Path) -> None:
    cases = [
        ("", 0), ("not a version at all", 0), ("boom", 3),
        ("devxkit 1.1.0rc1", 0), ("devxkit 1.1.0.dev1", 0),
        ("devxkit 1.1.0 extra", 0), ("devx 1.1.0", 0),
        ("devxkit 1.1.0", 1), ("devxkit 1.1", 0),
    ]
    for index, (version_line, version_exit) in enumerate(cases):
        bin_dir = tmp_path / f"bin-unreadable-{index}"
        _write_fake_devxkit(bin_dir, version_line=version_line, version_exit=version_exit)
        result = _run_gate(
            "agent-status", 3, ["agent", "status"], path_entries=bin_dir
        )
        assert result.returncode == 3
        assert "refusing" in result.stderr.lower()


def test_gate_execs_exact_argv_output_and_exit_codes(tmp_path: Path) -> None:
    trace = tmp_path / "argv.log"
    for exit_code in (0, 2, 3, 4, 130):
        trace.unlink(missing_ok=True)
        _write_fake_devxkit(
            tmp_path / "bin", call_exit=exit_code, trace=trace
        )
        result = _run_gate(
            "agent-tail",
            3,
            ["agent", "tail", "codex", "--latest", "--follow-log", "--timeout", "60"],
            path_entries=tmp_path / "bin",
        )
        assert result.returncode == exit_code
        assert result.stdout == "fake stdout\n"
        assert result.stderr == "fake stderr\n"
        assert trace.read_text(encoding="utf-8").splitlines() == [
            "agent",
            "tail",
            "codex",
            "--latest",
            "--follow-log",
            "--timeout",
            "60",
        ]


def test_gate_accepts_the_exact_cutover_and_newer_versions(tmp_path: Path) -> None:
    for index, version_line in enumerate(
        (
            f"devxkit {CUTOVER_VERSION}",
            "devxkit 1.1.1",
            "devxkit 1.2.0",
            "devxkit 1.10.0",
            "devxkit 1.22.1",
            "devxkit 1.22.2",
            "devxkit 1.22.14",
            "devxkit 2.0.0",
        )
    ):
        bin_dir = tmp_path / f"bin-accepted-{index}"
        _write_fake_devxkit(bin_dir, version_line=version_line)
        result = _run_gate(
            "agent-status", 3, ["agent", "status", "--json"], path_entries=bin_dir
        )
        assert result.returncode == 0
        assert result.stdout == "fake stdout\n"


def test_gate_pins_the_cutover_and_stays_read_only() -> None:
    gate = GATE.read_text(encoding="utf-8")
    assert f'DEVXKIT_CUTOVER_VERSION="{CUTOVER_VERSION}"' in gate
    assert CUTOVER_COMMIT in gate
    # Executable lines only: no auto refresh/initialization, no recursive
    # override, no legacy fallback.
    code = "\n".join(
        line
        for line in gate.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )
    assert "unset DEVXKIT_DOTFILES_ROOT" in code
    for forbidden in ("refresh", "analyze", "agent_"):
        assert forbidden not in code


def test_runbook_names_the_install_pin_separately_from_the_minimum() -> None:
    runbook = (ROOT / "docs" / "runbooks" / "devxkit-consumer.md").read_text(encoding="utf-8")
    pin_row = next(
        line for line in runbook.splitlines() if line.startswith("| Recommended install pin |")
    )
    min_row = next(
        line for line in runbook.splitlines() if line.startswith("| Minimum accepted version |")
    )
    assert f"`{CUTOVER_COMMIT}`" in pin_row
    assert f"`{CUTOVER_VERSION}`" in min_row


def test_agent_wrappers_delegate_in_both_profiles() -> None:
    ws = WORKSTATION.read_text(encoding="utf-8")
    assert "scripts/lib/devxkit_delegator.sh" in ws
    # One printf template generates both wrappers with argv untouched.
    assert 'devxkit_delegator_run agent-%s 3 agent %s "$@"' in ws
    assert "for cmd in status tail; do" in ws
    for cmd in ("status", "tail"):
        assert f'".local/bin/agent-{cmd}"' in ws
    assert "agent_observability" not in ws
    # Both profiles publish workstation.nix; the office profile must not carry
    # the inventory (checked in test_devxkit_consumer_inventory.py).


def test_gnx_mcp_scripts_are_thin_delegators() -> None:
    for script, devxkit_args in (
        (GNX_STATUS, 'gitnexus mcp-status "$@"'),
        (GNX_DEDUPE, 'gitnexus mcp-dedupe "$@"'),
    ):
        text = script.read_text(encoding="utf-8")
        assert f"devxkit_delegator_run {script.stem} 1 {devxkit_args}" in text
        assert "gitnexus_mcp_diagnostics.sh" not in text
        # Suggestion-only contract survives the delegation.
        assert not re.search(r"(^|[^#].*)\bkill\s", text)


def test_legacy_module_removed_without_code_callers() -> None:
    assert not (ROOT / "scripts" / "agent_observability.py").exists()
    assert not (ROOT / "tests" / "python" / "test_agent_observability.py").exists()
    suffixes = {".py", ".sh", ".bats", ".nix", ".toml"}
    for area in ("nix", "scripts", "tests", "Makefile", "tests/Makefile.tests"):
        base = ROOT / area
        if base.is_file():
            files = [base]
        else:
            files = [
                p
                for p in base.rglob("*")
                if p.is_file()
                and "__pycache__" not in p.parts
                and (p.suffix in suffixes or p.name.startswith("Makefile"))
            ]
        for path in files:
            if path == SELF:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            assert "agent_observability" not in content, f"residual caller: {path}"


if __name__ == "__main__":
    sys.exit(0)


def test_delegation_ignores_inherited_legacy_override(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "devxkit"
    fake.write_text(
        '#!/bin/bash\n'
        f'if [[ "$1" == --version ]]; then echo "devxkit {CUTOVER_VERSION}"; exit 0; fi\n'
        '[[ ! -v DEVXKIT_DOTFILES_ROOT && ! -v DEVX_DOTFILES_ROOT ]] || exit 99\n'
        'printf "%s\\n" "$@"\n', encoding="utf-8"
    )
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{BASE_PATH}", "DEVXKIT_DOTFILES_ROOT": str(ROOT), "DEVX_DOTFILES_ROOT": str(ROOT)}
    for script, subcommand in ((GNX_STATUS, "mcp-status"), (GNX_DEDUPE, "mcp-dedupe")):
        result = subprocess.run(["bash", str(script)], env=env, text=True, capture_output=True, timeout=30)
        assert result.returncode == 0
        assert result.stdout.splitlines() == ["gitnexus", subcommand]
