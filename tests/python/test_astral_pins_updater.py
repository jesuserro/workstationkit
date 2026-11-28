"""Offline regression contracts for the public Astral release pin updater."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
UPDATER = runpy.run_path(
    str(ROOT / "scripts/update_astral_pins.py"), run_name="astral_pin_tests"
)
PIN_FILE = ROOT / "nix/pkgs/astral-binaries.nix"

apply_versions = UPDATER["apply_versions"]
sha256_sri = UPDATER["sha256_sri"]
pin_block = UPDATER["pin_block"]


def current_pins() -> dict[str, tuple[str, str]]:
    source = PIN_FILE.read_text(encoding="utf-8")
    return {
        tool: (
            pin_block(source, tool).group("version"),
            pin_block(source, tool).group("hash"),
        )
        for tool in ("ruff", "ty", "uv")
    }


def test_offline_noop_does_not_change_nix_file():
    source = PIN_FILE.read_text(encoding="utf-8")
    after, changes = apply_versions(source, current_pins())
    assert after == source
    assert changes == []


def test_updates_one_release_and_preserves_other_two():
    source = PIN_FILE.read_text(encoding="utf-8")
    versions = current_pins()
    before = versions["ty"][0]
    major, minor, patch = map(int, before.split("."))
    newer = f"{major}.{minor}.{patch + 1}"
    versions["ty"] = (newer, "sha256-" + "A" * 43 + "=")
    after, changes = apply_versions(source, versions)
    assert changes == [f"ty: {before} -> {newer}"]
    assert f'version = "{newer}";' in after
    assert after != source
    for tool in ("ruff", "uv"):
        assert pin_block(after, tool).group("version") == versions[tool][0]


@pytest.mark.parametrize("tool", ["ruff", "ty", "uv"])
def test_rejects_downgrade_even_if_new_hash_supplied(tool):
    source = PIN_FILE.read_text(encoding="utf-8")
    versions = current_pins()
    versions[tool] = ("0.0.0", versions[tool][1])
    with pytest.raises(ValueError, match="below reviewed"):
        apply_versions(source, versions)


def test_changed_digest_for_same_version_is_rejected():
    source = PIN_FILE.read_text(encoding="utf-8")
    versions = current_pins()
    versions["ruff"] = (versions["ruff"][0], "sha256-" + "A" * 43 + "=")
    with pytest.raises(ValueError, match="asset digest changed"):
        apply_versions(source, versions)


def test_requires_actual_64_hex_sha256():
    digest = "sha256:" + "01" * 32
    assert sha256_sri(digest).startswith("sha256-")
    with pytest.raises(ValueError, match="valid SHA-256"):
        sha256_sri("sha256:deadbeef")
