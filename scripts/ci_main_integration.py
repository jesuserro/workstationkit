"""Find read-only GitHub evidence for reusing PR validation on a main push."""

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

REPO = "jesuserro/workstationkit"
WORKFLOW = ".github/workflows/test.yml"
NIX_BUILD_STEP = "Validate locked flake and both HM profiles"
# Docs that no Nix expression reads: only opaque bytes in a whole-tree store copy.
NIX_INERT_DOC = re.compile(r"docs/(?:GIT_WORKFLOW|runbooks/[A-Za-z0-9][A-Za-z0-9_.-]*)\.md")
DOC_CHANGE = re.compile(r":100644 100644 ([0-9a-f]{40}) ([0-9a-f]{40}) M")
MAX_RAW_DIFF = 64 * 1024
MAX_DOC_PATHS = 64


class Unproven(Exception):
    """The main push requires fresh validation."""


def require(condition, reason):
    if not condition:
        raise Unproven(reason)


def api(endpoint):
    return json.loads(subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", "--method", "GET",
         f"repos/{REPO}/{endpoint}"],
        text=True, timeout=15, stderr=subprocess.DEVNULL,
    ))


def git(*args):
    return subprocess.check_output(
        ["git", *args], text=True, timeout=15, stderr=subprocess.DEVNULL,
    ).strip()


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value) and value != "0" * 40


def step_conclusions(job, name):
    return [step["conclusion"] for step in job["steps"] if step["name"] == name]


def successful_step(job, name):
    return step_conclusions(job, name) == ["success"]


def raw_diff(before, sha):
    """NUL-delimited raw diff of the integrated change, or None when unbounded."""
    output = subprocess.run(
        ["git", "diff", "--raw", "--no-renames", "--no-ext-diff", "--no-abbrev", "-z",
         before, sha, "--"],
        capture_output=True, timeout=15, check=True,
    ).stdout
    return output.decode("utf-8") if len(output) <= MAX_RAW_DIFF else None


def nix_inert_docs_only(raw):
    """True only for in-place edits of existing regular allowlisted Markdown files."""
    if not isinstance(raw, str) or not raw.endswith("\0"):
        return False
    fields = raw[:-1].split("\0")
    if len(fields) % 2 or not 0 < len(fields) // 2 <= MAX_DOC_PATHS:
        return False
    for meta, path in zip(fields[::2], fields[1::2]):
        change = DOC_CHANGE.fullmatch(meta)
        if not (change and change[1] != change[2] and NIX_INERT_DOC.fullmatch(path)):
            return False
    return True


def nix_not_applicable(before, sha):
    try:
        return nix_inert_docs_only(raw_diff(before, sha))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def verify(event, sha):
    repo = event["repository"]
    before = event["before"]
    require(
        repo["full_name"] == REPO and repo["default_branch"] == "main"
        and event["ref"] == "refs/heads/main"
        and all(event[key] is False for key in ("created", "deleted", "forced"))
        and event["after"] == sha and valid_sha(sha) and valid_sha(before),
        "push is outside the supported integration route",
    )
    checkout, *parents = git("rev-list", "--parents", "-n", "1", "HEAD").split()
    require(checkout == sha and len(parents) == 2 and parents[0] == before,
            "push is not a single two-parent merge onto the previous main tip")
    head = parents[1]
    require(not git("diff", "--name-only", before, sha, "--", WORKFLOW, __file__),
            "validation workflow or integration verifier changed")

    integrated = api(f"commits/{sha}")
    signature = integrated["commit"]["verification"]
    require(integrated["sha"] == sha and integrated["committer"]["login"] == "web-flow"
            and signature["verified"] is True and signature["reason"] == "valid",
            "integration commit lacks GitHub web-flow verification")

    associated = api(f"commits/{sha}/pulls?per_page=2")
    require(len(associated) == 1, "integration commit has no unique associated PR")
    number = associated[0]["number"]
    require(type(number) is int and number > 0, "invalid PR identity")
    pr = api(f"pulls/{number}")
    require(
        pr["number"] == number and pr["merged"] is True and pr["state"] == "closed"
        and pr["merge_commit_sha"] == sha and pr["merged_at"]
        and pr["merged_by"]["login"] == event["sender"]["login"]
        and pr["base"]["sha"] == before and pr["base"]["ref"] == "main"
        and pr["head"]["sha"] == head
        and pr["base"]["repo"]["id"] == repo["id"] == pr["head"]["repo"]["id"],
        "PR does not identify this exact GitHub merge, base and head",
    )
    merged_at = datetime.fromisoformat(pr["merged_at"])

    runs = api(f"actions/workflows/test.yml/runs?event=pull_request&head_sha={head}&per_page=2")
    require(runs["total_count"] == 1 and len(runs["workflow_runs"]) == 1,
            "no unique PR validation run for this head")
    run = runs["workflow_runs"][0]
    run_id = run["id"]
    require(
        type(run_id) is int and run_id > 0 and run["event"] == "pull_request"
        and run["path"] == WORKFLOW and run["head_sha"] == head
        and run["repository"]["id"] == repo["id"] == run["head_repository"]["id"]
        and run["run_attempt"] == 1 and run["status"] == "completed"
        and run["conclusion"] == "success"
        and datetime.fromisoformat(run["updated_at"]) <= merged_at,
        "PR workflow attempt did not complete successfully before integration",
    )
    response = api(f"actions/runs/{run_id}/attempts/1/jobs?per_page=100")
    jobs = response["jobs"]
    require(response["total_count"] == len(jobs), "incomplete PR job listing")
    required = {}
    for name in ("validate", "nix-validate"):
        matches = [job for job in jobs if job["name"] == name]
        require(len(matches) == 1, f"no unique {name} PR job")
        job = matches[0]
        require(
            job["run_id"] == run_id and job["head_sha"] == head
            and job["status"] == "completed" and job["conclusion"] == "success"
            and datetime.fromisoformat(job["completed_at"]) <= merged_at,
            f"{name} did not succeed before integration",
        )
        required[name] = job

    validate = required["validate"]
    require(successful_step(validate, "MCP governance")
            and successful_step(validate, "CI validation suite"),
            "PR validation suite or governance did not run successfully")
    prefix = f"PR {number} checkout "
    markers = [step["name"][len(prefix):] for step in validate["steps"]
               if step["name"].startswith(prefix)]
    require(len(markers) == 1 and valid_sha(markers[0])
            and successful_step(validate, prefix + markers[0]),
            "PR job did not verify an exact checkout")
    tested_sha = markers[0]
    tested = api(f"git/commits/{tested_sha}")
    require(tested["sha"] == tested_sha
            and [parent["sha"] for parent in tested["parents"]] == [before, head]
            and tested["tree"]["sha"] == git("rev-parse", "HEAD^{tree}"),
            "tested merge parents or tree differ from the integration")

    nix = required["nix-validate"]
    require(successful_step(nix, "Detect Nix-related path changes"),
            "PR Nix path detection did not run successfully")
    build = step_conclusions(nix, NIX_BUILD_STEP)
    reuse_nix = build == ["success"]
    docs_only = build == ["skipped"] and nix_not_applicable(before, sha)
    return run_id, number, tested_sha, reuse_nix, docs_only


def main():
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        run_id, pr, tested, reuse_nix, docs_only = verify(event, os.environ["GITHUB_SHA"])
    except Unproven as exc:
        print(f"Full main validation required: {exc}")
        return
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        print("Full main validation required: GitHub or checkout evidence unavailable")
        return

    print(f"Verified PR #{pr}, Actions run {run_id}, tested merge {tested}.")
    if docs_only:
        print("Main Nix validation not applicable: the integrated change only edits "
              "allowlisted Markdown docs. The PR profile build was skipped; no Nix "
              "build result is reused.")
    elif not reuse_nix:
        print("Full main Nix validation required: no successful PR profile build.")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        output.write(f"reuse_validate=true\nreuse_nix={str(reuse_nix).lower()}\n"
                     f"nix_docs_not_applicable={str(docs_only).lower()}\n")


if __name__ == "__main__":
    main()
