"""Offline contracts for agent CLI package ownership and status reporting."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "agents_status.py"

spec = importlib.util.spec_from_file_location("agents_status", MODULE_PATH)
assert spec is not None and spec.loader is not None
agents_status = importlib.util.module_from_spec(spec)
sys.modules["agents_status"] = agents_status
spec.loader.exec_module(agents_status)


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def run(self, args, timeout):
        self.calls.append(tuple(args))
        return agents_status.CommandResult(0, f"{Path(args[0]).name} 1.2.3\n")


def test_agent_packages_have_one_owner_and_cursor_stays_external() -> None:
    module = (ROOT / "nix" / "modules" / "base.nix").read_text(encoding="utf-8")
    packages = module.split("packages =", 1)[1].split("];", 1)[0]

    assert packages.count("pkgsLatest.codex") == 1
    assert packages.count("pkgsLatest.opencode") == 1
    assert re.search(r"(?m)^\s+codex\s*$", packages) is None
    assert re.search(r"(?m)^\s+opencode\s*$", packages) is None
    assert "cursor-agent" not in packages


def test_status_uses_only_version_invocations(monkeypatch) -> None:
    paths = {
        "codex": "/home/test/.nix-profile/bin/codex",
        "cursor-agent": "/home/test/.local/bin/cursor-agent",
        "opencode": "/home/test/.nix-profile/bin/opencode",
    }
    monkeypatch.setattr(agents_status.shutil, "which", paths.get)
    runner = FakeRunner()

    rows = agents_status.collect_status(runner)

    assert runner.calls == [(path, "--version") for path in paths.values()]
    assert [row["agent"] for row in rows] == ["Codex", "Cursor Agent", "OpenCode"]
    assert all(row["version"].endswith("1.2.3") for row in rows)


def test_version_probe_does_not_forward_auth_or_home(monkeypatch) -> None:
    captured = {}

    def fake_run(args, **kwargs):
        captured.update(kwargs)
        return agents_status.subprocess.CompletedProcess(args, 0, "codex-cli 1.2.3\n", "")

    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-forwarded")
    monkeypatch.setattr(agents_status.subprocess, "run", fake_run)

    result = agents_status.VersionRunner().run(("/nix/store/example/bin/codex", "--version"), 5.0)

    assert result.returncode == 0
    assert captured["cwd"] == "/"
    assert set(captured["env"]) == {"LANG", "LC_ALL", "NO_COLOR", "PATH"}
    assert "HOME" not in captured["env"]
    assert "OPENAI_API_KEY" not in captured["env"]


def test_ownership_classification_distinguishes_nix_and_external_paths() -> None:
    home = Path("/home/test")

    assert (
        agents_status.classify_owner(
            "/home/test/.nix-profile/bin/codex",
            "Nix/Home Manager (nixpkgs-unstable)",
            home=home,
        )
        == "Nix/Home Manager (nixpkgs-unstable)"
    )
    assert (
        agents_status.classify_owner(
            "/home/test/.local/bin/cursor-agent",
            "external (~/.local/bin)",
            home=home,
        )
        == "external (~/.local/bin)"
    )
    assert "unexpected PATH owner" in agents_status.classify_owner(
        "/usr/local/bin/opencode",
        "Nix/Home Manager (nixpkgs-unstable)",
        home=home,
    )


def test_make_target_and_docs_preserve_read_only_routing_boundary() -> None:
    versions_make = (ROOT / "versions.mk").read_text(encoding="utf-8")
    docs = (ROOT / "docs" / "NIX_HOME_MANAGER.md").read_text(encoding="utf-8")

    assert "agents-status:" in versions_make
    assert "scripts/agents_status.py" in versions_make
    assert "make agents-status" in docs
    assert "Desktop Commander" in docs
    assert "Big Pickle" in docs
    assert "does not change FirstMate" in docs



def test_app_authored_lock_pr_uses_ordinary_pull_request_ci() -> None:
    workflow = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
    updater = (ROOT / ".github/workflows/update-flake-lock.yml").read_text(encoding="utf-8")
    assert "  pull_request:\n  workflow_dispatch:" in workflow
    assert "paths-ignore" not in workflow
    assert "  workflow_dispatch:" in workflow
    assert workflow.count("github.event_name == 'workflow_dispatch'") >= 2
    assert 'echo "changed=true" >> "$GITHUB_OUTPUT"' in workflow
    assert "      actions: write" not in updater
    assert "actions/create-github-app-token@" in updater
    assert "token: ${{ steps.app-token.outputs.token }}" in updater
    assert "id: cpr" in updater
    assert 'gh workflow run test.yml --ref "$PR_BRANCH"' not in updater
    assert "WSK-Updater-Run:" in updater
