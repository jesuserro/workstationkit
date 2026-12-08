#!/usr/bin/env python3
"""Fail-closed Astral exact-SHA merge-policy evidence collector.

PR files and API payloads are data, never executable code. Only the reviewed
default-branch copy of this script may be used by workflow_run. The script does
not merge; the workflow may merge only a MERGE_READY output with --match-head-commit.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

REPO = "jesuserro/workstationkit"
BRANCH = "chore/update-astral-pins"
PIN = "nix/pkgs/astral-binaries.nix"
# GitHub attributes a `schedule` run to the user who last changed the cron
# line, not to github-actions[bot] (observed: runs 46806221354, 46782653303).
# Only the repository owner may be that identity; the event itself is not
# user-triggerable, and run_attempt == 1 excludes reruns by anyone.
SCHEDULE_ACTOR = {"login": REPO.split("/")[0], "type": "User"}
SHA = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def pins(source: str) -> tuple[dict, str]:
    """Mask only canonical version/hash values; all other bytes must match."""
    result = {}
    masked = source
    for tool in ("ruff", "ty", "uv"):
        pattern = re.compile(
            rf"(?m)^  {tool} = mkAstralBinary \{{\n"
            rf'    pname = "{tool}";\n'
            r'    version = "(?P<version>[^"\n]+)";\n'
            r'    hash = "(?P<hash>[^"\n]+)";\n  \};'
        )
        matches = list(pattern.finditer(source))
        require(len(matches) == 1, "Unknown or ambiguous pin structure")
        match = matches[0]
        version, digest = match.group("version", "hash")
        require(VERSION.fullmatch(version) is not None, "Unstable/unknown version")
        require(
            re.fullmatch(r"sha256-[A-Za-z0-9+/]{43}=", digest) is not None,
            "Invalid SHA-256 SRI",
        )
        raw = base64.b64decode(digest[7:], validate=True)
        require(
            len(raw) == 32 and base64.b64encode(raw).decode() == digest[7:],
            "Noncanonical SHA-256 SRI",
        )
        result[tool] = (tuple(map(int, version.split("."))), digest)
        masked = masked.replace(
            match.group(0),
            match.group(0).replace(version, "VERSION").replace(digest, "HASH"),
            1,
        )
    return result, masked


def validate(e: dict) -> list[str]:
    """Pure content, provenance and exact-SHA CI predicate."""
    run, pr = e["run"], e["pr"]
    head = pr["head"]["sha"]
    require(SHA.fullmatch(head) is not None, "Invalid head SHA")
    require(e["repository"] == REPO, "Foreign repository")
    for side, branch in (("head", BRANCH), ("base", "main")):
        require(
            pr[side]["repo"]["full_name"] == REPO
            and pr[side]["repo"]["fork"] is False
            and pr[side]["ref"] == branch,
            "Foreign PR or unexpected branch",
        )
    require(
        pr["state"] == "open" and pr["draft"] is False and pr["merged"] is False,
        "PR is not open and ready",
    )
    expected_bot = e["expected_bot"]
    require(all(pr["user"].get(k) == v for k, v in expected_bot.items()), "Unexpected maintenance App PR")
    require(
        pr["changed_files"] == 1
        and e["files"] == [{"filename": PIN, "status": "modified"}],
        "Unexpected paths or incomplete file list",
    )
    require(
        e["compare"]["status"] == "ahead" and e["compare"]["behind_by"] == 0,
        "Stale base or divergent branch",
    )
    require(
        run["repository"]["full_name"] == REPO
        and run["head_repository"]["full_name"] == REPO
        and run["head_repository"]["fork"] is False,
        "Foreign CI",
    )
    require(run["head_sha"] == head == e["event_sha"], "Tested SHA mismatch")
    require(
        run["event"] == "pull_request"
        and run["head_branch"] == BRANCH
        and run["path"] == ".github/workflows/test.yml"
        and run["name"] == "test"
        and run["workflow_id"] == e["workflow_id"],
        "Unexpected CI workflow",
    )
    require(
        all(run["actor"].get(k) == v for k, v in expected_bot.items())
        and all(run["triggering_actor"].get(k) == v for k, v in expected_bot.items()),
        "Unexpected CI trigger identity",
    )
    require(
        run["status"] == "completed"
        and run["conclusion"] == "success"
        and run["run_attempt"] == 1,
        "Missing successful independent CI",
    )
    require(e["trusted_ci"] == e["candidate_ci"], "Untrusted CI definition")
    require(e["trusted_updater"] == e["candidate_updater"], "Untrusted updater definition")
    updater = e["updater_run"]
    require(
        updater["id"] == e["updater_run_id"]
        and updater["event"] == "schedule"
        and updater["head_branch"] == "main"
        and updater["head_sha"] == pr["base"]["sha"]
        and updater["path"] == ".github/workflows/update-astral-pins.yml"
        and updater["status"] == "completed"
        and updater["conclusion"] == "success"
        and updater["run_attempt"] == 1
        and all(updater["actor"].get(k) == v for k, v in SCHEDULE_ACTOR.items())
        and all(updater["triggering_actor"].get(k) == v for k, v in SCHEDULE_ACTOR.items()),
        "Exact scheduled updater provenance not proven",
    )
    commit = e["head_commit"]
    require(commit["sha"] == head, "Head commit moved")
    require(all(commit["committer"].get(k) == v for k, v in expected_bot.items()),
            "Head commit was not written by the maintenance App")
    message = commit["commit"]["message"]
    require(re.search(rf"(?m)^WSK-Updater-Run: {e['updater_run_id']}$", message) is not None
            and re.search(r"(?m)^WSK-Updater-Event: schedule$", message) is not None,
            "Scheduled updater trailer missing or mismatched")
    jobs = e["jobs"]
    require(
        len(jobs) == 3
        and {j["name"] for j in jobs} == {"validate", "nix-validate", "main-sentinel"},
        "Incomplete or unknown CI jobs",
    )
    required_steps = {
        "validate": {"MCP governance", "CI validation suite"},
        "nix-validate": {
            "Validate locked flake and both HM profiles",
            "Closure forecast with candidate runtime membership",
        },
    }
    for job in jobs:
        expected = "skipped" if job["name"] == "main-sentinel" else "success"
        require(
            job["head_sha"] == head
            and job["run_id"] == run["id"]
            and job["status"] == "completed"
            and job["conclusion"] == expected,
            "Missing exact-SHA green CI job",
        )
        if job["name"] in required_steps:
            green = {
                s["name"]
                for s in job["steps"]
                if s["status"] == "completed" and s["conclusion"] == "success"
            }
            require(required_steps[job["name"]] <= green, "Missing full CI steps")
    before, before_mask = pins(e["before"])
    after, after_mask = pins(e["after"])
    require(before_mask == after_mask, "Changes outside pin values")
    changes = []
    for tool, (version, digest) in after.items():
        old, old_digest = before[tool]
        if (version, digest) == (old, old_digest):
            continue
        require(tool in {"ruff", "uv"}, "ty always requires human review")
        require(
            version[:2] == old[:2] and version[2] > old[2],
            "Only increasing patch versions are candidates",
        )
        require(digest != old_digest, "Changed version with unchanged digest")
        tag = ".".join(map(str, version))
        release = e["releases"][tool]
        require(
            release["tag_name"] == tag
            and release["draft"] is False
            and release["prerelease"] is False,
            "Untrusted official release",
        )
        name = f"{tool}-x86_64-unknown-linux-musl.tar.gz"
        assets = [a for a in release["assets"] if a["name"] == name]
        require(len(assets) == 1, "Missing/ambiguous official asset")
        asset = assets[0]
        require(
            asset["state"] == "uploaded"
            and asset["browser_download_url"]
            == f"https://github.com/astral-sh/{tool}/releases/download/{tag}/{name}",
            "Untrusted official asset URL/state",
        )
        require(
            asset["digest"]
            == "sha256:" + base64.b64decode(digest[7:], validate=True).hex(),
            "Stale or untrusted official hash",
        )
        changes.append(tool)
    require(bool(changes), "No upgrades")
    return changes


def evaluate(evidence: dict) -> dict:
    """Return MERGE_READY only for complete scheduled exact-SHA evidence."""
    try:
        changes = validate(evidence)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        # Never print untrusted API content (including into Actions commands).
        return {
            "decision": "HOLD",
            "content_ci_candidate": False,
            "reasons": ["Incomplete, unsafe or stale evidence."],
        }
    return {
        "decision": "MERGE_READY",
        "content_ci_candidate": True,
        "tools": changes,
        "pr": evidence["pr"]["number"],
        "head_sha": evidence["pr"]["head"]["sha"],
        "reasons": ["Scheduled provenance, allowed patch, official digest and exact-head CI verified."],
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """No redirects: the token must only reach api.github.com."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("API redirect refused")


def get(path: str):
    compare_prefix = f"/repos/{REPO}/compare/"
    if path.startswith(compare_prefix):
        require(
            re.fullmatch(rf"{SHA.pattern}\.\.\.{SHA.pattern}", path[len(compare_prefix):])
            is not None,
            "Invalid API path",
        )
    else:
        require(path.startswith("/repos/") and ".." not in path, "Invalid API path")
    request = urllib.request.Request(
        "https://api.github.com" + path,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "dotfiles-astral-policy-report",
        },
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=25) as response:
        return json.load(response)


def content(ref: str, path: str) -> str:
    require(SHA.fullmatch(ref) is not None, "Invalid content SHA")
    data = get(f"/repos/{REPO}/contents/{path}?ref={ref}")
    require(
        data["type"] == "file" and data["encoding"] == "base64", "Expected regular file"
    )
    return base64.b64decode(data["content"]).decode("utf-8")


def collect(event: dict) -> dict:
    """GET-only adapter; cap API lists and refuse truncation, never fetch PR code."""
    require(
        event["repository"]["full_name"] == REPO
        and event["repository"]["default_branch"] == "main"
        and type(event["repository"].get("private")) is bool,
        "Unexpected repository",
    )
    run_id = event["workflow_run"]["id"]
    require(type(run_id) is int and run_id > 0, "Invalid run ID")
    root = f"/repos/{REPO}"
    run = get(f"{root}/actions/runs/{run_id}")
    require(run["head_branch"] == BRANCH, "Unexpected CI branch")
    prs = get(f"{root}/pulls?state=open&base=main&head=jesuserro:{BRANCH}&per_page=100")
    require(len(prs) == 1, "Expected exactly one PR")
    number = prs[0]["number"]
    require(type(number) is int and number > 0, "Invalid PR number")
    pr = get(f"{root}/pulls/{number}")
    base, head = pr["base"]["sha"], pr["head"]["sha"]
    require(
        SHA.fullmatch(base) is not None
        and SHA.fullmatch(head) is not None
        and head == run["head_sha"] == event["workflow_run"]["head_sha"],
        "Tested SHA mismatch",
    )
    files = get(f"{root}/pulls/{number}/files?per_page=100")
    require(len(files) == pr["changed_files"] == 1, "Unexpected paths")
    require(
        files[0]["filename"] == PIN and files[0]["status"] == "modified",
        "Unexpected file",
    )
    jobs = get(f"{root}/actions/runs/{run_id}/attempts/1/jobs?per_page=100")
    require(jobs["total_count"] == len(jobs["jobs"]) == 3, "Incomplete jobs")
    compare = get(f"{root}/compare/{base}...{head}")
    require(
        [f["filename"] for f in compare["files"]] == [PIN],
        "Unexpected comparison paths",
    )
    before, after = content(base, PIN), content(head, PIN)
    head_commit = get(f"{root}/commits/{head}")
    trailer = re.findall(r"(?m)^WSK-Updater-Run: ([1-9][0-9]*)$", head_commit["commit"]["message"])
    require(len(trailer) == 1, "Missing or ambiguous updater run trailer")
    updater_run_id = int(trailer[0])
    updater_run = get(f"{root}/actions/runs/{updater_run_id}")
    old, _ = pins(before)
    new, _ = pins(after)
    releases = {}
    for tool in ("ruff", "uv"):
        if new[tool] != old[tool]:
            tag = ".".join(map(str, new[tool][0]))
            releases[tool] = get(f"/repos/astral-sh/{tool}/releases/tags/{tag}")
    evidence = {
        "repository": REPO,
        "expected_bot": {"login": os.environ["WSK_MAINTENANCE_APP_SLUG"] + "[bot]", "type": "Bot"},
        "run": run,
        "pr": pr,
        "event_sha": event["workflow_run"]["head_sha"],
        "workflow_id": get(f"{root}/actions/workflows/test.yml")["id"],
        "jobs": jobs["jobs"],
        "compare": compare,
        "files": [{"filename": f["filename"], "status": f["status"]} for f in files],
        "trusted_ci": content(base, ".github/workflows/test.yml"),
        "candidate_ci": content(head, ".github/workflows/test.yml"),
        "trusted_updater": content(base, ".github/workflows/update-astral-pins.yml"),
        "candidate_updater": content(head, ".github/workflows/update-astral-pins.yml"),
        "head_commit": head_commit,
        "updater_run_id": updater_run_id,
        "updater_run": updater_run,
        "before": before,
        "after": after,
        "releases": releases,
    }
    # Detect movement during collection; still never authorize a merge.
    fresh = get(f"{root}/pulls/{number}")
    require(
        fresh["head"]["sha"] == head
        and fresh["base"]["sha"] == base
        and fresh["state"] == "open",
        "PR moved during collection",
    )
    return evidence


def main() -> int:
    try:
        require(
            os.environ["GITHUB_EVENT_NAME"] == "workflow_run"
            and os.environ["GITHUB_REPOSITORY"] == REPO,
            "Unexpected context",
        )
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        result = evaluate(collect(event))
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, OSError):
        result = {
            "decision": "HOLD",
            "content_ci_candidate": False,
            "reasons": ["Evidence collection unavailable or unsafe."],
        }
    report = json.dumps(result, indent=2) + "\n"
    print(report, end="")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a") as stream:
            stream.write(
                "## Astral exact-SHA merge policy\n\n```json\n" + report + "```\n"
            )
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a") as stream:
            stream.write(f"decision={result['decision']}\n")
            if result["decision"] == "MERGE_READY":
                stream.write(f"pr={result['pr']}\nhead_sha={result['head_sha']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
