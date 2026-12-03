"""Contracts for the opt-in profile, using only synthetic targets."""

import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/herdr_app_profile.py"
SPEC = importlib.util.spec_from_file_location("herdr_app_profile", SCRIPT)
assert SPEC and SPEC.loader
profile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(profile)


@pytest.fixture
def targets(tmp_path):
    roots = {"app": tmp_path / "app", "menu": tmp_path / "menu"}
    roots["app"].mkdir()
    (roots["app"] / "settings.json").write_bytes(b"old")
    (roots["app"] / "shared.json").write_bytes(b"unmanaged")
    return roots, tmp_path / "backup", {
        ("app", "settings.json"): b"new",
        ("menu", "Herdr - Capacity.cmd"): b"launcher",
    }


def test_dry_run_apply_and_retryable_rollback(targets):
    roots, backup, payload = targets
    profile.apply(roots, backup, payload, dry_run=True)
    assert not backup.exists()
    assert not roots["menu"].exists()
    assert (roots["app"] / "settings.json").read_bytes() == b"old"

    profile.apply(roots, backup, payload, dry_run=False)
    for (kind, path), data in payload.items():
        assert (roots[kind] / path).read_bytes() == data

    profile.rollback(roots, backup)
    profile.rollback(roots, backup)
    assert (roots["app"] / "settings.json").read_bytes() == b"old"
    assert (roots["app"] / "shared.json").read_bytes() == b"unmanaged"
    assert not (roots["menu"] / "Herdr - Capacity.cmd").exists()


def test_rollback_preflights_later_edits(targets):
    roots, backup, payload = targets
    profile.apply(roots, backup, payload, dry_run=False)
    launcher = roots["menu"] / "Herdr - Capacity.cmd"
    launcher.write_bytes(b"changed by operator")
    with pytest.raises(ValueError, match="Changed since apply"):
        profile.rollback(roots, backup)
    assert (roots["app"] / "settings.json").read_bytes() == b"new"
    assert launcher.read_bytes() == b"changed by operator"


def test_rejects_symlink_before_writing(targets, tmp_path):
    roots, backup, payload = targets
    outside = tmp_path / "other"
    outside.mkdir()
    roots["menu"].mkdir()
    launcher = roots["menu"] / "Herdr - Capacity.cmd"
    launcher.symlink_to(outside / "launcher")
    with pytest.raises(ValueError, match="Linked profile path"):
        profile.apply(roots, backup, payload, dry_run=False)
    assert not backup.exists()
    assert not (outside / "launcher").exists()


def test_partial_apply_can_be_reversed(targets, monkeypatch):
    roots, backup, payload = targets
    write = profile.write

    def fail_launcher(path, data):
        if path.name == "Herdr - Capacity.cmd":
            raise OSError("fixture: write failed")
        write(path, data)

    monkeypatch.setattr(profile, "write", fail_launcher)
    with pytest.raises(OSError, match="write failed"):
        profile.apply(roots, backup, payload, dry_run=False)
    assert (roots["app"] / "settings.json").read_bytes() == b"new"
    profile.rollback(roots, backup)
    assert (roots["app"] / "settings.json").read_bytes() == b"old"


def test_source_retrieval_uses_committed_bytes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", repo], check=True)
    source = repo / "LICENSE"
    source.write_text("fixture license")
    subprocess.run(["git", "-C", repo, "add", "LICENSE"], check=True)
    subprocess.run([
        "git", "-C", repo, "-c", "core.hooksPath=/dev/null", "-c", "user.name=Fixture",
        "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "fixture",
    ], check=True)
    revision = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    source.write_text("dirty override")
    stage = tmp_path / "stage"
    profile.retrieve(stage, {"revision": revision, "paths": ["LICENSE"]}, repo)
    assert (stage / "LICENSE").read_text() == "fixture license"


def test_capacity_retains_approved_switch_bindings():
    keys = json.loads((profile.ASSETS / "keys.json").read_text())["global"]
    assert [keys[f"ctrl-shift-f{key}"] for key in range(7, 11)] == [
        f"layout.switch:{name}" for name in ("metro", "capacity", "supervision", "mission-control")
    ]
    capacity = json.loads((profile.ASSETS / "layouts/capacity.json").read_text())
    assert capacity["titlebar"] == "system"
    work = next(child for child in capacity["children"] if child["id"] == "work")
    profile.transform_layout(capacity, usage_bar=True)
    assert any(node.get("content", {}).get("mod") == "usage-bar" for node in work["children"])
    profile.transform_layout(capacity, usage_bar=False)
    assert all(node.get("content", {}).get("mod") != "usage-bar" for node in work["children"])
