#!/usr/bin/env python3
"""Deterministic contracts for the read-only Git-lock drift report."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "nix_drift.py"
spec = importlib.util.spec_from_file_location("nix_drift", MODULE_PATH)
assert spec is not None and spec.loader is not None
nix_drift = importlib.util.module_from_spec(spec)
sys.modules["nix_drift"] = nix_drift
spec.loader.exec_module(nix_drift)


class FakeRunner:
    def __init__(self, lock: dict, versions: dict[str, str]):
        self.lock = lock
        self.versions = versions
        self.calls: list[tuple[str, ...]] = []

    def run(self, args, timeout=30.0, env=None):
        command = tuple(args)
        self.calls.append(command)
        if command[:4] == ("git", "-C", str(ROOT), "rev-parse"):
            return nix_drift.Result(0, "a" * 40 + "\n")
        if command[:4] == ("git", "-C", str(ROOT), "show"):
            return nix_drift.Result(0, json.dumps(self.lock))
        if command[:4] == ("git", "-C", str(ROOT), "status"):
            return nix_drift.Result(0, " M flake.lock\n")
        if len(command) > 1 and command[0] == "/fake/nix" and command[1] == "eval":
            return nix_drift.Result(0, json.dumps(self.versions))
        tool = Path(command[0]).name
        outputs = {
            "ty": "ty 0.0.86\n",
            "uv": "uv 0.13.0 (x86_64-unknown-linux-gnu)\n",
            "ruff": "ruff 0.16.10\n",
            "codex": "codex-cli 0.146.0\n",
            "opencode": "1.15.10\n",
        }
        return nix_drift.Result(0, outputs[tool])


def _lock(revision: str = "5" * 40) -> dict:
    return {"nodes": {"nixpkgs-unstable": {"locked": {"rev": revision}}}}


def test_collect_uses_committed_git_lock_and_labels_dirty_tree(monkeypatch) -> None:
    versions = {
        "ty": "0.0.84",
        "uv": "0.13.0",
        "ruff": "0.16.10",
        "codex": "0.146.0",
        "opencode": "1.15.10",
    }
    runner = FakeRunner(_lock(), versions)
    monkeypatch.setattr(nix_drift, "find_nix", lambda: "/fake/nix")
    monkeypatch.setattr(nix_drift.shutil, "which", lambda name: f"/fake/{name}")

    payload = nix_drift.collect(ROOT, "origin/main", runner)

    assert payload["status"] == "ok"
    assert payload["worktree_dirty"] is True
    rows = {row["tool"]: row for row in payload["rows"]}
    assert rows["ty"] == {
        "tool": "ty",
        "current": "0.0.86",
        "pinned": "0.0.84",
        "status": "DEVIATES",
        "path": "/fake/ty",
    }
    assert rows["ruff"]["status"] == "MATCH"
    assert any("worktree changes are ignored" in note for note in payload["notes"])
    assert any("not inferred" in note for note in payload["notes"])
    nix_call = next(call for call in runner.calls if call[:2] == ("/fake/nix", "eval"))
    assert "5" * 40 in nix_call[-1]


def test_collect_degrades_when_nix_and_executable_are_missing(monkeypatch) -> None:
    runner = FakeRunner(_lock(), {})
    monkeypatch.setattr(nix_drift, "find_nix", lambda: None)
    monkeypatch.setattr(nix_drift.shutil, "which", lambda _name: None)

    payload = nix_drift.collect(ROOT, "origin/main", runner)

    assert payload["status"] == "ok"
    assert all(row["current"] == "missing" for row in payload["rows"])
    assert all(row["pinned"] == "unknown" for row in payload["rows"])
    assert all(row["status"] == "MISSING" for row in payload["rows"])
    assert any("system profile fallback" in note for note in payload["notes"])


def test_find_nix_uses_desktop_commander_path_fallback(tmp_path, monkeypatch) -> None:
    fallback = tmp_path / "nix"
    fallback.write_text("#!/bin/sh\n", encoding="utf-8")
    fallback.chmod(0o755)
    monkeypatch.setattr(nix_drift.os, "access", lambda path, mode: path == fallback)

    assert nix_drift.find_nix(lambda _name: None, fallback) == str(fallback)


def test_make_target_is_read_only_and_documented() -> None:
    versions_mk = (ROOT / "versions.mk").read_text(encoding="utf-8")
    help_mk = (ROOT / "tests" / "Makefile.tests").read_text(encoding="utf-8")
    script = MODULE_PATH.read_text(encoding="utf-8")

    assert "nix-drift:" in versions_mk
    assert "make nix-drift" in help_mk
    assert "nix flake update" not in script
    assert "activate" not in script
