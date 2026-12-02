"""Offline contracts for daily Astral proposals; no Nix build or GitHub writes."""

from __future__ import annotations

import io
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


@pytest.fixture
def updater():
    return runpy.run_path(str(ROOT / "scripts/update_astral_pins.py"))


def release(tool, version="99.0.0", **overrides):
    return {
        "tag_name": version,
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": f"{tool}-x86_64-unknown-linux-musl.tar.gz",
                "digest": "sha256:" + "01" * 32,
            }
        ],
        **overrides,
    }


def mock_metadata(monkeypatch, updater, payloads):
    requests = []

    def urlopen(request, timeout):
        requests.append(request.full_url)
        assert timeout == 25
        tool = request.full_url.split("/")[-3]
        assert (
            request.full_url
            == f"https://api.github.com/repos/astral-sh/{tool}/releases/latest"
        )
        return io.BytesIO(json.dumps(payloads[tool]).encode())

    monkeypatch.setattr(updater["urllib"].request, "urlopen", urlopen)
    return requests


def test_two_successive_write_runs_update_then_noop(
    updater, monkeypatch, tmp_path, capsys
):
    pin = tmp_path / "astral-binaries.nix"
    pin.write_bytes((ROOT / "nix/pkgs/astral-binaries.nix").read_bytes())
    monkeypatch.setitem(updater["main"].__globals__, "PIN_FILE", pin)
    monkeypatch.setattr(sys, "argv", ["update_astral_pins.py", "--write"])
    requests = mock_metadata(
        monkeypatch, updater, {tool: release(tool) for tool in updater["TOOLS"]}
    )
    before = pin.read_bytes()
    assert updater["main"]() == 0
    first = pin.read_bytes()
    assert first != before
    assert capsys.readouterr().out.count(" -> 99.0.0") == 3
    for tool in updater["TOOLS"]:
        block = updater["pin_block"](first.decode(), tool)
        assert block.group("version") == "99.0.0"
        assert block.group("hash") == updater["sha256_sri"]("sha256:" + "01" * 32)
    # Prove the second run doesn't even rewrite identical bytes.
    stat = pin.stat()
    assert updater["main"]() == 0
    assert pin.read_bytes() == first
    assert pin.stat().st_mtime_ns == stat.st_mtime_ns
    assert capsys.readouterr().out == "Astral pins current: no release changes\n"
    assert len(requests) == 6


@pytest.mark.parametrize(
    "overrides",
    [
        {"draft": True},
        {"prerelease": True},
        {"tag_name": "99.0.0rc1"},
        {"tag_name": "99.0.0-beta.1"},
        {"tag_name": "v99.0.0"},
        {"assets": []},
        {"assets": [{"name": "ruff-x86_64-unknown-linux-musl.tar.gz"}]},
        {
            "assets": [
                {
                    "name": "ruff-x86_64-unknown-linux-musl.tar.gz",
                    "digest": "sha256:bad",
                }
            ]
        },
        {"assets": release("ruff")["assets"] * 2},
    ],
)
def test_official_metadata_rejects_unstable_or_unverifiable_assets(
    updater, monkeypatch, overrides
):
    mock_metadata(monkeypatch, updater, {"ruff": release("ruff", **overrides)})
    with pytest.raises(ValueError):
        updater["latest_release"]("ruff")


def test_one_writer_per_proposal_and_read_only_ci():
    astral = yaml.safe_load((WORKFLOWS / "update-astral-pins.yml").read_text())
    lock = yaml.safe_load((WORKFLOWS / "update-flake-lock.yml").read_text())
    trigger = astral.get("on", astral.get(True))
    assert trigger["schedule"] == [{"cron": "0 7 * * *"}]
    assert "workflow_dispatch" in trigger
    assert astral["concurrency"]["cancel-in-progress"] is False
    assert "github.ref == 'refs/heads/main'" in astral["jobs"]["astral"]["if"]
    assert "github.repository == 'jesuserro/workstationkit'" in astral["jobs"]["astral"]["if"]
    writers = [
        path.name
        for path in WORKFLOWS.glob("*.yml")
        if "scripts/update_astral_pins.py --write" in path.read_text()
    ]
    assert writers == ["update-astral-pins.yml"]
    for workflow, job, path, branch in (
        (astral, "astral", "nix/pkgs/astral-binaries.nix", "chore/update-astral-pins"),
        (lock, "lockfile", "flake.lock", "chore/update-flake-lock"),
    ):
        steps = workflow["jobs"][job]["steps"]
        proposal = next(s for s in steps if s.get("id") == "cpr")
        assert proposal["uses"] == "peter-evans/create-pull-request@3ffccacd46053766916f087ce41d627c0b8cf2d1"
        assert proposal["with"]["add-paths"] == path
        assert proposal["with"]["branch"] == branch
        assert proposal["with"]["delete-branch"] is True
        token = next(s for s in steps if s.get("id") == "app-token")
        assert token["uses"] == "actions/create-github-app-token@bcd2ba49218906704ab6c1aa796996da409d3eb1"
        assert proposal["with"]["token"] == "${{ steps.app-token.outputs.token }}"
        assert "steps.app-identity.outputs.bot-id" in proposal["with"]["committer"]
        assert proposal["with"]["author"] == proposal["with"]["committer"]
        assert "WSK-Updater-Run" in proposal["with"]["commit-message"]
        assert not any("gh workflow run" in s.get("run", "") for s in steps)
        runs = "\n".join(s.get("run", "") for s in steps)
        assert "make nix-check" in runs
        assert "gh pr merge" not in runs
        assert "home-manager switch" not in runs
        assert "/activate" not in runs
    steps = astral["jobs"]["astral"]["steps"]
    assert steps[0]["with"]["ref"] == "main"
    assert (
        sum("scripts/nix_pr_versions.py snapshot" in s.get("run", "") for s in steps)
        == 2
    )
    assert not any("nix flake update" in s.get("run", "") for s in steps)
    ci = yaml.safe_load((WORKFLOWS / "test.yml").read_text())
    assert ci["permissions"] == {"contents": "read"}
    for job in ("validate", "nix-validate"):
        assert "github.event_name == 'workflow_dispatch'" in ci["jobs"][job]["if"]
    runs = "\n".join(s.get("run", "") for s in ci["jobs"]["nix-validate"]["steps"])
    assert "make workstation-check pkc-acpx-check" in runs


@pytest.mark.parametrize("broken", [None, "evaluation", "closure", "empty"])
def test_requested_closure_gate_fails_closed(tmp_path, broken):
    workflow = yaml.safe_load((WORKFLOWS / "update-astral-pins.yml").read_text())
    steps = workflow["jobs"]["astral"]["steps"]
    script = next(
        s["run"] for s in steps if "incomplete requested closure" in s.get("run", "")
    )
    verifier = script.split("python3 - <<'PY'\n")[1].rsplit("\nPY", 1)[0]
    result = {
        "error": "",
        "packages": {"ruff": {}},
        "closure": {"error": "", "derivations": {"drv": {}}},
    }
    data = {"profiles": {p: result for p in ("jesus@home-wsl", "jesus@office-wsl")}}
    (tmp_path / "before.json").write_text(json.dumps(data))
    if broken == "evaluation":
        result["error"] = "evaluation failed"
    elif broken == "closure":
        result["closure"]["error"] = "closure failed"
    elif broken == "empty":
        result["closure"]["derivations"] = {}
    (tmp_path / "after.json").write_text(json.dumps(data))
    run = subprocess.run(
        [sys.executable, "-c", verifier],
        env={**os.environ, "REPORT_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == (0 if broken is None else 1)
    if broken:
        assert "incomplete requested closure" in run.stderr


def test_bot_only_pin_changes_use_ordinary_read_only_pr_ci():
    workflow = yaml.safe_load((WORKFLOWS / "test.yml").read_text())
    trigger = workflow.get("on", workflow.get(True))
    assert trigger["pull_request"] is None
    assert "workflow_dispatch" in trigger


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("update-flake-lock.yml", {"contents", "pull-requests", "issues"}),
        ("update-astral-pins.yml", {"contents", "pull-requests", "issues"}),
        ("astral-automerge.yml", {"contents", "pull-requests"}),
    ],
)
def test_maintenance_app_tokens_are_scoped_to_least_privilege(name, expected):
    workflow = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
    steps = [s for job in workflow["jobs"].values() for s in job["steps"]]
    mints = [s for s in steps if "create-github-app-token" in s.get("uses", "")]
    assert len(mints) == 1
    scoped = {
        key.removeprefix("permission-"): value
        for key, value in mints[0]["with"].items()
        if key.startswith("permission-")
    }
    assert scoped == {permission: "write" for permission in expected}
