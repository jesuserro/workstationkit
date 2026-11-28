"""Freeze contract: existing PKC tools remain usable, proposals require manual intent."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

def test_pin_frozen_inputs_do_not_update_automatically():
    source = (ROOT / ".github/workflows/update-flake-lock.yml").read_text()
    assert "nix flake update nixpkgs home-manager nixpkgs-unstable\n" in source
    assert "nix flake update nixpkgs home-manager nixpkgs-unstable herdr-nix" not in source
    assert "herdr-nix" in source  # documented hold, not deleted from flake

def test_treehouse_update_is_explicit_manual_only():
    source = (ROOT / ".github/workflows/update-treehouse.yml").read_text()
    workflow = yaml.safe_load(source)
    trigger = workflow.get("on", workflow.get(True, {}))
    assert "schedule" not in trigger
    assert "workflow_dispatch" in trigger
    assert "nix flake update treehouse" in source
