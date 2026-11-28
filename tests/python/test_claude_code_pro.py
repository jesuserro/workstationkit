"""Claude Code Pro declarative-install contract; never reads credentials or logs."""
from pathlib import Path
import json
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def test_claude_package_owned_by_nix_not_mutable_installers():
    flake = (ROOT / "flake.nix").read_text()
    pkc = (ROOT / "nix/modules/pkc.nix").read_text()
    assert "pkgsClaude = import nixpkgs-unstable" in flake
    assert 'nixpkgs.lib.getName pkg == "claude-code"' in flake
    assert "allowUnfree = true;" not in flake
    assert 'claude = pkgs.writeShellScriptBin "claude"' in flake
    assert "exec ${pkgsClaude.claude-code}/bin/claude" in flake
    assert "ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN" in flake
    assert "pkcPackages.claude" in pkc
    assert 'DISABLE_UPDATES = "1";' in pkc
    assert 'DISABLE_EXTRA_USAGE_COMMAND = "1";' in pkc
    assert 'ANTHROPIC_API_KEY = "' not in flake
    assert "ANTHROPIC_API_KEY" not in pkc


def test_claude_available_to_both_home_manager_profiles():
    for profile in ("home-wsl", "office-wsl"):
        attr = f'.#homeConfigurations."jesus@{profile}".config.home.sessionVariables'
        p = subprocess.run(
            ["nix", "eval", "--json", "--no-update-lock-file", attr],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        assert p.returncode == 0, p.stderr
        env = json.loads(p.stdout)
        assert env["DISABLE_UPDATES"] == "1"
        assert env["DISABLE_EXTRA_USAGE_COMMAND"] == "1"
        assert "ANTHROPIC_API_KEY" not in env
