"""Private HOME tunnel host selector contracts."""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "home_mcp_host_selector.py"
SPEC = importlib.util.spec_from_file_location("home_mcp_host_selector", SCRIPT)
assert SPEC and SPEC.loader
SELECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SELECTOR)


def _write_selector(path: Path, value: str, mode: int = 0o600) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{value}\n", encoding="utf-8")
    path.chmod(mode)
    return path


def test_valid_selector_is_explicit_and_not_printed(tmp_path: Path) -> None:
    selector = _write_selector(tmp_path / "selector", "synthetic-home")
    assert (
        SELECTOR.load_selector(selector, current_hostname="synthetic-home")
        == "synthetic-home"
    )


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("home-host", "placeholder"),
        ("invalid.example", "syntax"),
        ("other-host", "does not match"),
    ],
)
def test_selector_rejects_placeholder_invalid_and_mismatch(
    tmp_path: Path, value: str, message: str
) -> None:
    selector = _write_selector(tmp_path / value.replace("/", "_"), value)
    with pytest.raises(SELECTOR.SelectorError, match=message):
        SELECTOR.load_selector(selector, current_hostname="synthetic-home")


def test_selector_rejects_missing_loose_and_symlinked_files(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    with pytest.raises(SELECTOR.SelectorError, match="missing"):
        SELECTOR.load_selector(missing, current_hostname="synthetic-home")

    loose = _write_selector(tmp_path / "loose", "synthetic-home", 0o644)
    with pytest.raises(SELECTOR.SelectorError, match="0600"):
        SELECTOR.load_selector(loose, current_hostname="synthetic-home")

    target = _write_selector(tmp_path / "target", "synthetic-home")
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(SELECTOR.SelectorError, match="regular file"):
        SELECTOR.load_selector(link, current_hostname="synthetic-home")


def test_wrapper_passes_selector_only_to_child_environment(tmp_path: Path) -> None:
    actual = os.uname().nodename
    selector = _write_selector(tmp_path / "selector", actual)
    child = tmp_path / "child.py"
    child.write_text(
        "import os\n"
        "raise SystemExit(0 if os.environ.get('WORKSTATIONKIT_HOME_MCP_HOST') "
        "== os.uname().nodename else 9)\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            "python3",
            str(SCRIPT),
            "--selector",
            str(selector),
            "--",
            "python3",
            str(child),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert actual not in result.stdout + result.stderr


def test_previous_generation_requires_matching_condition_host(tmp_path: Path) -> None:
    unit = tmp_path / "home-mcp-tunnel.service"
    unit.write_text(
        "[Unit]\nConditionHost=synthetic-home\nConditionPathExists=/private\n",
        encoding="utf-8",
    )
    SELECTOR.validate_generation_unit(unit, "synthetic-home")

    unit.write_text("[Unit]\nConditionHost=home-host\n", encoding="utf-8")
    with pytest.raises(SELECTOR.SelectorError, match="not compatible"):
        SELECTOR.validate_generation_unit(unit, "synthetic-home")

    unit.unlink()
    with pytest.raises(SELECTOR.SelectorError, match="no HOME tunnel unit"):
        SELECTOR.validate_generation_unit(unit, "synthetic-home")
