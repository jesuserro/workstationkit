"""Offline adversarial policy contracts; never write to GitHub or activate HM."""

from __future__ import annotations

import base64
import copy
import json
import runpy
from io import BytesIO
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
HEAD, BASE = "a" * 40, "b" * 40
HASH = "sha256-" + base64.b64encode(bytes.fromhex("01" * 32)).decode()
BOT = {"login": "wsk-maintenance[bot]", "type": "Bot"}
ACTION_BOT = {"login": "github-actions[bot]", "type": "Bot"}
# Live GitHub attributes schedule runs to the last cron editor (repo owner).
OWNER = {"login": "jesuserro", "type": "User"}


@pytest.fixture
def policy():
    return runpy.run_path(str(ROOT / "scripts/astral_automerge.py"))


@pytest.fixture
def evidence(policy):
    source = (ROOT / policy["PIN"]).read_text()
    old, _ = policy["pins"](source)
    version = ".".join(map(str, (*old["ruff"][0][:2], old["ruff"][0][2] + 1)))
    repo = {"full_name": policy["REPO"], "fork": False}
    return {
        "repository": policy["REPO"],
        "expected_bot": BOT,
        "event_sha": HEAD,
        "workflow_id": 42,
        "run": {
            "id": 10,
            "repository": repo,
            "head_repository": repo,
            "head_sha": HEAD,
            "event": "pull_request",
            "head_branch": policy["BRANCH"],
            "path": ".github/workflows/test.yml",
            "name": "test",
            "workflow_id": 42,
            "actor": BOT,
            "triggering_actor": BOT,
            "status": "completed",
            "conclusion": "success",
            "run_attempt": 1,
        },
        "pr": {
            "number": 12,
            "head": {"sha": HEAD, "ref": policy["BRANCH"], "repo": repo},
            "base": {"sha": BASE, "ref": "main", "repo": repo},
            "state": "open",
            "draft": False,
            "merged": False,
            "user": BOT,
            "changed_files": 1,
        },
        "files": [{"filename": policy["PIN"], "status": "modified"}],
        "compare": {"status": "ahead", "behind_by": 0},
        "trusted_ci": "reviewed workflow",
        "candidate_ci": "reviewed workflow",
        "trusted_updater": "reviewed updater",
        "candidate_updater": "reviewed updater",
        "updater_run_id": 77,
        "updater_run": {
            "id": 77, "event": "schedule", "head_branch": "main", "head_sha": BASE,
            "path": ".github/workflows/update-astral-pins.yml", "status": "completed",
            "conclusion": "success", "run_attempt": 1,
            "actor": OWNER, "triggering_actor": OWNER,
        },
        "head_commit": {
            "sha": HEAD,
            "committer": BOT,
            "commit": {"message": "chore(nix): update official Astral pins\n\nWSK-Updater-Run: 77\nWSK-Updater-Event: schedule"},
        },
        "jobs": [
            {
                "name": name,
                "head_sha": HEAD,
                "run_id": 10,
                "status": "completed",
                "conclusion": "skipped" if name == "main-sentinel" else "success",
                "steps": [
                    {"name": step, "status": "completed", "conclusion": "success"}
                    for step in steps
                ],
            }
            for name, steps in (
                ("validate", ["MCP governance", "CI validation suite"]),
                (
                    "nix-validate",
                    [
                        "Validate locked flake and both HM profiles",
                        "Closure forecast with candidate runtime membership",
                    ],
                ),
                ("main-sentinel", []),
            )
        ],
        "before": source,
        "after": source.replace(
            'version = "' + ".".join(map(str, old["ruff"][0])) + '";',
            f'version = "{version}";',
        ).replace(old["ruff"][1], HASH),
        "releases": {"ruff": release("ruff", version)},
    }


def release(tool, version):
    name = f"{tool}-x86_64-unknown-linux-musl.tar.gz"
    return {
        "tag_name": version,
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": name,
                "state": "uploaded",
                "digest": "sha256:" + "01" * 32,
                "browser_download_url": f"https://github.com/astral-sh/{tool}/releases/download/{version}/{name}",
            }
        ],
    }


def change(policy, evidence, tool, version):
    old, _ = policy["pins"](evidence["before"])
    old_version = ".".join(map(str, old[tool][0]))
    evidence["after"] = (
        evidence["after"]
        .replace(f'version = "{old_version}";', f'version = "{version}";')
        .replace(old[tool][1], HASH)
    )
    evidence["releases"][tool] = release(tool, version)


@pytest.mark.parametrize("tools", [("ruff",), ("uv",), ("ruff", "uv")])
def test_safe_scheduled_patches_are_merge_ready(policy, evidence, tools):
    evidence["after"] = evidence["before"]
    for tool in tools:
        old, _ = policy["pins"](evidence["before"])
        change(
            policy,
            evidence,
            tool,
            ".".join(map(str, (*old[tool][0][:2], old[tool][0][2] + 1))),
        )
    result = policy["evaluate"](evidence)
    assert result["content_ci_candidate"] is True
    assert result["tools"] == list(tools)
    assert result["decision"] == "MERGE_READY"
    assert result["head_sha"] == HEAD and result["pr"] == 12


@pytest.mark.parametrize(
    "tool,kind",
    [
        ("ty", "patch"),
        ("ruff", "minor"),
        ("ruff", "major"),
        ("uv", "minor"),
        ("uv", "major"),
        ("uv", "downgrade"),
    ],
)
def test_risky_single_or_mixed_updates_hold(policy, evidence, tool, kind):
    old, _ = policy["pins"](evidence["before"])
    major, minor, patch = old[tool][0]
    version = {
        "patch": (major, minor, patch + 1),
        "minor": (major, minor + 1, 0),
        "major": (major + 1, 0, 0),
        "downgrade": (major, minor, patch - 1),
    }[kind]
    if tool == "ruff":
        evidence["after"] = evidence["before"]
    change(policy, evidence, tool, ".".join(map(str, version)))
    assert policy["evaluate"](evidence)["content_ci_candidate"] is False


@pytest.mark.parametrize(
    "case",
    [
        "same_version_hash",
        "unchanged_hash",
        "prerelease_version",
        "invalid_sri",
        "extra_nix",
        "unknown_tool",
        "no_change",
        "ty_hash",
    ],
)
def test_pin_changes_fail_closed(policy, evidence, case):
    old, _ = policy["pins"](evidence["before"])
    if case == "same_version_hash":
        evidence["after"] = evidence["before"].replace(old["ruff"][1], HASH)
    elif case == "unchanged_hash":
        evidence["after"] = evidence["after"].replace(HASH, old["ruff"][1])
    elif case == "prerelease_version":
        evidence["after"] = evidence["after"].replace(
            evidence["releases"]["ruff"]["tag_name"], "1.2.3rc1"
        )
    elif case == "invalid_sri":
        evidence["after"] = evidence["after"].replace(HASH, "sha256-garbage")
    elif case == "extra_nix":
        evidence["after"] += "\n# $(touch /tmp/never-run)\n"
    elif case == "unknown_tool":
        evidence["after"] = evidence["after"].replace('pname = "ruff"', 'pname = "cf"')
    elif case == "no_change":
        evidence["after"] = evidence["before"]
    elif case == "ty_hash":
        evidence["after"] = evidence["after"].replace(old["ty"][1], HASH)
    assert policy["evaluate"](evidence)["content_ci_candidate"] is False


@pytest.mark.parametrize(
    "path,value",
    [
        (("event_sha",), "c" * 40),
        (("run", "head_sha"), "c" * 40),
        (("run", "event"), "workflow_dispatch"),
        (("run", "conclusion"), "failure"),
        (("run", "status"), "in_progress"),
        (("run", "run_attempt"), 2),
        (("run", "head_branch"), "chore/update-flake-lock"),
        (("run", "path"), ".github/workflows/other.yml"),
        (("run", "workflow_id"), 99),
        (("run", "actor"), {"login": "human", "type": "User"}),
        (("run", "triggering_actor"), {"login": "human", "type": "User"}),
        (("repository",), "other/dotfiles"),
        (("candidate_ci",), "spoofed workflow"),
        (("pr", "user"), {"login": "other[bot]", "type": "Bot"}),
        (("pr", "draft"), True),
        (("pr", "state"), "closed"),
        (("pr", "changed_files"), 2),
        (("pr", "base", "ref"), "other"),
        (("pr", "head", "repo"), {"full_name": "other/dotfiles", "fork": True}),
        (("run", "head_repository"), {"full_name": "other/dotfiles", "fork": True}),
        (("compare", "behind_by"), 1),
        (("compare", "status"), "diverged"),
        (("jobs",), []),
        (("trusted_ci",), None),
        (("candidate_updater",), "spoofed updater"),
        (("updater_run", "event"), "workflow_dispatch"),
        (("updater_run", "head_sha"), "c" * 40),
        (("updater_run", "run_attempt"), 2),
        (("updater_run", "actor"), {"login": "human", "type": "User"}),
        (("updater_run", "triggering_actor"), {"login": "human", "type": "User"}),
        (("updater_run", "triggering_actor"), {"login": "jesuserro[bot]", "type": "Bot"}),
        (("head_commit", "committer"), ACTION_BOT),
        (("head_commit", "commit", "message"), "missing trailer"),
    ],
)
def test_missing_stale_or_foreign_evidence_holds(policy, evidence, path, value):
    target = evidence
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert policy["evaluate"](evidence)["content_ci_candidate"] is False


@pytest.mark.parametrize(
    "path",
    [
        "flake.lock",
        "nix/home.nix",
        ".github/workflows/test.yml",
        "nix/pkgs/cloudflare.nix",
    ],
)
def test_unexpected_paths_hold(policy, evidence, path):
    evidence["files"] = [{"filename": path, "status": "modified"}]
    assert policy["evaluate"](evidence)["content_ci_candidate"] is False


@pytest.mark.parametrize("case", ["missing", "skipped", "stale", "step", "other_run"])
def test_ci_is_full_independent_and_exact_sha(policy, evidence, case):
    if case == "missing":
        evidence["jobs"].pop(1)
    elif case == "skipped":
        evidence["jobs"][1]["conclusion"] = "skipped"
    elif case == "stale":
        evidence["jobs"][1]["head_sha"] = BASE
    elif case == "step":
        evidence["jobs"][1]["steps"][0]["conclusion"] = "skipped"
    else:
        evidence["jobs"][1]["run_id"] = 11
    assert policy["evaluate"](evidence)["content_ci_candidate"] is False


@pytest.mark.parametrize(
    "case",
    ["stale", "missing", "duplicate", "draft", "prerelease", "tag", "url", "state"],
)
def test_fresh_official_release_metadata_required(policy, evidence, case):
    data = evidence["releases"]["ruff"]
    if case == "stale":
        data["assets"][0]["digest"] = "sha256:" + "02" * 32
    elif case == "missing":
        del data["assets"][0]["digest"]
    elif case == "duplicate":
        data["assets"] *= 2
    elif case in {"draft", "prerelease"}:
        data[case] = True
    elif case == "tag":
        data["tag_name"] = "1.0.0"
    elif case == "url":
        data["assets"][0]["browser_download_url"] = "https://evil.invalid/payload"
    else:
        data["assets"][0]["state"] = "new"
    assert policy["evaluate"](evidence)["content_ci_candidate"] is False


def test_empty_evidence_holds(policy):
    assert policy["evaluate"]({})["decision"] == "HOLD"
    assert policy["evaluate"]({})["content_ci_candidate"] is False


def mock_api(policy, evidence, monkeypatch, *, moved=False):
    """Fixture the complete collector boundary, not user-supplied evidence files."""
    root = "/repos/jesuserro/workstationkit"
    calls = []
    responses = {
        f"{root}/actions/runs/10": evidence["run"],
        f"{root}/pulls?state=open&base=main&head=jesuserro:{policy['BRANCH']}&per_page=100": [
            {"number": 12}
        ],
        f"{root}/pulls/12": evidence["pr"],
        f"{root}/pulls/12/files?per_page=100": evidence["files"],
        f"{root}/actions/runs/10/attempts/1/jobs?per_page=100": {
            "total_count": 3,
            "jobs": evidence["jobs"],
        },
        f"{root}/compare/{BASE}...{HEAD}": {
            **evidence["compare"],
            "files": evidence["files"],
        },
        f"{root}/actions/workflows/test.yml": {"id": 42},
        f"{root}/commits/{HEAD}": evidence["head_commit"],
        f"{root}/actions/runs/77": evidence["updater_run"],
    }
    for ref, kind in ((BASE, "before"), (HEAD, "after")):
        for path, value in (
            (policy["PIN"], evidence[kind]),
            (".github/workflows/test.yml", evidence["trusted_ci"]),
            (".github/workflows/update-astral-pins.yml", evidence["trusted_updater"]),
        ):
            responses[f"{root}/contents/{path}?ref={ref}"] = {
                "type": "file",
                "encoding": "base64",
                "content": base64.b64encode(value.encode()).decode(),
            }
    for tool, data in evidence["releases"].items():
        responses[f"/repos/astral-sh/{tool}/releases/tags/{data['tag_name']}"] = data

    class Opener:
        def open(self, request, timeout):
            assert request.host == "api.github.com"
            assert request.type == "https"
            assert request.get_method() == "GET"
            assert request.get_header("Authorization") == "Bearer fixture-token"
            path = request.selector
            calls.append(path)
            value = copy.deepcopy(responses[path])
            if moved and path == f"{root}/pulls/12" and calls.count(path) == 2:
                value["head"]["sha"] = "c" * 40
            return BytesIO(json.dumps(value).encode())

    def build_opener(handler):
        assert handler is policy["NoRedirect"]
        return Opener()

    monkeypatch.setattr(policy["urllib"].request, "build_opener", build_opener)
    monkeypatch.setenv("GH_TOKEN", "fixture-token")
    event = {
        "repository": {
            "full_name": policy["REPO"],
            "default_branch": "main",
            "private": True,
        },
        "workflow_run": {"id": 10, "head_sha": HEAD},
    }
    monkeypatch.setenv("WSK_MAINTENANCE_APP_SLUG", "wsk-maintenance")
    return event, calls, responses


def test_collector_uses_fresh_tag_metadata_and_no_candidate_execution(
    policy, evidence, monkeypatch
):
    event, calls, _ = mock_api(policy, evidence, monkeypatch)
    result = policy["evaluate"](policy["collect"](event))
    assert result["decision"] == "MERGE_READY" and result["content_ci_candidate"] is True
    assert f"/repos/{policy['REPO']}/compare/{BASE}...{HEAD}" in calls
    assert sum("/releases/tags/" in path for path in calls) == 1
    assert calls.count("/repos/jesuserro/workstationkit/pulls/12") == 2


def test_collector_holds_manual_updater_provenance(policy, evidence, monkeypatch):
    evidence["updater_run"]["event"] = "workflow_dispatch"
    event, _, _ = mock_api(policy, evidence, monkeypatch)
    collected = policy["collect"](event)
    with pytest.raises(ValueError, match="Exact scheduled updater provenance not proven"):
        policy["validate"](collected)
    result = policy["evaluate"](collected)
    assert result["decision"] == "HOLD"
    assert result["content_ci_candidate"] is False


@pytest.mark.parametrize(
    "suffix",
    [
        "../pulls",
        f"compare/{BASE}..{HEAD}",
        f"compare/{BASE}....{HEAD}",
        f"compare/{BASE[:-1]}...{HEAD}",
        f"compare/{BASE}...{HEAD.upper()}",
        f"compare/{BASE}...{HEAD}a",
        f"compare/{BASE}...{HEAD}/../pulls",
        f"compare/{BASE}...{HEAD}?per_page=1",
        f"compare/{BASE}%2e%2e%2e{HEAD}",
        "compare/main",
    ],
)
def test_api_rejects_traversal_and_malformed_compare(policy, monkeypatch, suffix):
    def reject_network(*args):
        pytest.fail("Invalid API path reached the opener")

    monkeypatch.setenv("GH_TOKEN", "fixture-token")
    monkeypatch.setattr(policy["urllib"].request, "build_opener", reject_network)
    with pytest.raises(ValueError, match="Invalid API path"):
        policy["get"](f"/repos/{policy['REPO']}/{suffix}")


@pytest.mark.parametrize("visibility", [None, "true", 1])
def test_collector_rejects_invalid_repository_visibility(
    policy, evidence, monkeypatch, visibility
):
    event, _, _ = mock_api(policy, evidence, monkeypatch)
    event["repository"]["private"] = visibility
    with pytest.raises(ValueError, match="Unexpected repository"):
        policy["collect"](event)


def test_collector_holds_on_race(policy, evidence, monkeypatch):
    event, _, _ = mock_api(policy, evidence, monkeypatch, moved=True)
    with pytest.raises(ValueError, match="moved"):
        policy["collect"](event)


def test_collector_refuses_truncated_jobs(policy, evidence, monkeypatch):
    event, _, responses = mock_api(policy, evidence, monkeypatch)
    responses["/repos/jesuserro/workstationkit/actions/runs/10/attempts/1/jobs?per_page=100"][
        "total_count"
    ] = 101
    with pytest.raises(ValueError, match="Incomplete jobs"):
        policy["collect"](event)


def test_api_refuses_redirects(policy):
    with pytest.raises(ValueError, match="redirect"):
        policy["NoRedirect"]().redirect_request(
            None, None, 302, "", {}, "https://evil.invalid"
        )


def test_collection_failure_reports_hold(policy, monkeypatch, tmp_path, capsys):
    event = tmp_path / "event.json"
    event.write_text(json.dumps({}))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_run")
    monkeypatch.setenv("GITHUB_REPOSITORY", policy["REPO"])
    monkeypatch.setenv("WSK_MAINTENANCE_APP_SLUG", "wsk-maintenance")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert policy["main"]() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["decision"] == "HOLD" and result["content_ci_candidate"] is False


def test_workflow_merges_only_policy_approved_exact_head():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/astral-automerge.yml").read_text()
    )
    trigger = workflow.get("on", workflow.get(True))
    assert trigger == {
        "workflow_run": {
            "workflows": ["test"],
            "types": ["completed"],
            "branches": ["chore/update-astral-pins"],
        }
    }
    assert workflow["permissions"] == {
        "contents": "read", "actions": "read", "pull-requests": "read",
    }
    assert set(workflow["jobs"]) == {"evaluate-and-merge"}
    job = workflow["jobs"]["evaluate-and-merge"]
    assert "workflow_run.event == 'pull_request'" in job["if"]
    assert "workflow_run.conclusion == 'success'" in job["if"]
    checkout, report, token, merge = job["steps"]
    assert checkout["with"] == {
        "ref": "${{ github.sha }}",
        "persist-credentials": False,
    }
    assert report["run"] == "python3 scripts/astral_automerge.py"
    assert report["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert token["if"] == "steps.policy.outputs.decision == 'MERGE_READY'"
    assert merge["if"] == "steps.policy.outputs.decision == 'MERGE_READY'"
    assert '--match-head-commit "$TESTED_SHA"' in merge["run"]
