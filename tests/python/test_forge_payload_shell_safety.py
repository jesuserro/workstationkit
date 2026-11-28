#!/usr/bin/env python3
"""Regression: Markdown forge payloads must not execute via shell interpolation (previous review).

Proves the unquoted-heredoc hazard class and the preferred body-file / quoted-heredoc
paths keep hostile-but-benign Markdown literal. No network, no real gh/gh-axi calls.
"""

from __future__ import annotations

import os
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

DOTFILES_DIR = Path(__file__).resolve().parents[2]
HOSTILE_FIXTURE = DOTFILES_DIR / "tests/fixtures/forge/hostile-pr-body.md"
AGENTS_POLICY = DOTFILES_DIR / "config/pkc/AGENTS.md"
AGENT_WORKFLOW = DOTFILES_DIR / "docs/AGENT_WORKFLOW.md"
GIT_WORKFLOW = DOTFILES_DIR / "docs/GIT_WORKFLOW.md"

# Minimal payload mirroring the previous review/#254 incident shape (backticks + $()).
HAZARD_SNIPPET = textwrap.dedent(
    """\
    ## Summary
    Run `make update` after review.
    Also documented: $(touch CMD_SUB_EXECUTED)
    Quotes: "don't expand $HOME" and 'keep `ticks`'.
    """
)


def _write_exec(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _trap_env(trap_bin: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PATH"] = f"{trap_bin}{os.pathsep}{env.get('PATH', '')}"
    return env


@pytest.fixture
def trap_make(tmp_path: Path) -> tuple[Path, Path]:
    """PATH stub: `make` only records execution; never runs real make update."""
    trap_bin = tmp_path / "trap-bin"
    trap_bin.mkdir()
    marker = tmp_path / "MAKE_EXECUTED"
    _write_exec(
        trap_bin / "make",
        textwrap.dedent(
            f"""\
            #!/bin/sh
            printf '%s\\n' "$*" > '{marker}'
            exit 0
            """
        ),
    )
    return trap_bin, marker


def test_hostile_fixture_contains_shell_significant_markdown() -> None:
    text = HOSTILE_FIXTURE.read_text(encoding="utf-8")
    assert "`make update`" in text
    assert "$(touch FORGE_PAYLOAD_EXECUTED)" in text
    assert 'echo "double-quoted $(true)"' in text
    assert "\n```bash\n" in text


def test_unquoted_heredoc_expands_backticks_and_command_substitution(
    tmp_path: Path, trap_make: tuple[Path, Path]
) -> None:
    """Negative control: the hazard class that bit the #246 worker."""
    trap_bin, make_marker = trap_make
    cmd_sub_marker = tmp_path / "CMD_SUB_EXECUTED"
    script = tmp_path / "unquoted-heredoc.sh"
    # Script file is data; bash expands the unquoted heredoc body at runtime.
    script.write_text(
        "#!/bin/bash\n"
        "cat <<EOF\n"
        f"{HAZARD_SNIPPET}"
        "EOF\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    completed = subprocess.run(
        ["bash", str(script)],
        cwd=tmp_path,
        env=_trap_env(trap_bin),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert make_marker.is_file(), "unquoted heredoc must expand `make update`"
    assert cmd_sub_marker.is_file(), "unquoted heredoc must expand $(touch …)"


def test_quoted_heredoc_keeps_payload_literal(
    tmp_path: Path, trap_make: tuple[Path, Path]
) -> None:
    trap_bin, make_marker = trap_make
    cmd_sub_marker = tmp_path / "CMD_SUB_EXECUTED"
    out = tmp_path / "quoted-out.txt"
    script = tmp_path / "quoted-heredoc.sh"
    script.write_text(
        "#!/bin/bash\n"
        f"cat <<'EOF' > '{out}'\n"
        f"{HAZARD_SNIPPET}"
        "EOF\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    completed = subprocess.run(
        ["bash", str(script)],
        cwd=tmp_path,
        env=_trap_env(trap_bin),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert out.read_text(encoding="utf-8") == HAZARD_SNIPPET
    assert not make_marker.exists()
    assert not cmd_sub_marker.exists()


def test_body_file_path_keeps_fixture_literal_and_does_not_execute(
    tmp_path: Path, trap_make: tuple[Path, Path]
) -> None:
    """Preferred path: non-shell writer + gh-axi --body-file (stubbed)."""
    trap_bin, make_marker = trap_make
    body_file = tmp_path / "pr-body.md"
    payload = HOSTILE_FIXTURE.read_text(encoding="utf-8")
    body_file.write_text(payload, encoding="utf-8")

    recorder = tmp_path / "gh-axi"
    argv_log = tmp_path / "gh-axi.argv"
    body_copy = tmp_path / "gh-axi.body"
    _write_exec(
        recorder,
        textwrap.dedent(
            f"""\
            #!/bin/sh
            printf '%s\\n' "$*" > '{argv_log}'
            body_file=""
            prev=""
            for arg in "$@"; do
              if [ "$prev" = "--body-file" ]; then
                body_file="$arg"
              fi
              prev="$arg"
            done
            if [ -z "$body_file" ] || [ ! -f "$body_file" ]; then
              echo "missing --body-file" >&2
              exit 2
            fi
            cp "$body_file" '{body_copy}'
            exit 0
            """
        ),
    )

    completed = subprocess.run(
        [
            str(recorder),
            "pr",
            "create",
            "--title",
            "safety fixture",
            "--body-file",
            str(body_file),
        ],
        cwd=tmp_path,
        env=_trap_env(trap_bin),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert "--body-file" in argv_log.read_text(encoding="utf-8")
    assert body_copy.read_text(encoding="utf-8") == payload
    assert not make_marker.exists()
    assert not (tmp_path / "FORGE_PAYLOAD_EXECUTED").exists()
    assert not (tmp_path / "CMD_SUB_EXECUTED").exists()


def test_worker_guidance_requires_body_file_semantics() -> None:
    agents = AGENTS_POLICY.read_text(encoding="utf-8")
    workflow = AGENT_WORKFLOW.read_text(encoding="utf-8")
    git_workflow = GIT_WORKFLOW.read_text(encoding="utf-8")

    assert "Treat Markdown / forge payloads as data" in agents
    assert "--body-file" in agents
    assert "unquoted shell heredocs" in agents or "<<EOF" in agents

    assert "Forge payload shell safety" in workflow
    assert "--body-file" in workflow
    assert "test_forge_payload_shell_safety.py" in workflow
    assert "Never embed arbitrary Markdown" in workflow or "Forbidden for arbitrary Markdown" in workflow

    assert "--body-file" in git_workflow
    assert "AGENT_WORKFLOW.md#forge-payload-shell-safety" in git_workflow
