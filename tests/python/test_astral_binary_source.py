"""Astral CLI version/hash provenance and no-Rust-build ownership contracts."""

import base64
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "nix/pkgs/astral-binaries.nix"


def test_astral_release_binary_packaging_is_pinned_and_reproducible():
    source = PKG.read_text(encoding="utf-8")
    # Floor guards catch accidental downgrades; future reviewed pins do not
    # require modifying this test (the Nix derivation is the source of truth).
    floors = {"ruff": (0, 17, 5), "ty": (0, 0, 105), "uv": (0, 13, 9)}
    for name, floor in floors.items():
        matches = re.findall(
            rf'{name} = mkAstralBinary \{{\s*pname = "{name}";\s*version = "([0-9.]+)";\s*hash = "(sha256-[A-Za-z0-9+/=]+)";',
            source,
        )
        assert len(matches) == 1, name
        version, digest = matches[0]
        assert tuple(map(int, version.split("."))) >= floor
        assert len(base64.b64decode(digest.removeprefix("sha256-"), validate=True)) == 32
    assert "x86_64-unknown-linux-musl.tar.gz" in source
    assert "fetchurl" in source and "stdenvNoCC.mkDerivation" in source
    assert "cargo build" not in source and "rust-overlay" not in source
    assert 'install -Dm755 "$uvx" "$out/bin/uvx"' in source


def test_home_manager_has_one_astral_owner_without_extra_nixpkgs_inputs():
    flake = (ROOT / "flake.nix").read_text(encoding="utf-8")
    base = (ROOT / "nix/modules/base.nix").read_text(encoding="utf-8")
    assert "astralPackages = pkgs.callPackage ./nix/pkgs/astral-binaries.nix { };" in flake
    assert "nixpkgs-astral" not in flake and "nixpkgs-ty" not in flake
    for name in ("ruff", "ty", "uv"):
        assert base.count(f"astralPackages.{name}") == 1
        assert f"pkgsLatest.{name}" not in base
