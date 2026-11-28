#!/usr/bin/env python3
"""Read-only latest GitHub releases, with a bounded tag fallback for own projects."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections.abc import Sequence

OWNER = "jesuserro"
PROJECTS = ("workstationkit", "devxkit", "obsigen")
TAG_LIMIT = 10


def github_get(endpoint: str, timeout: float = 10) -> tuple[object | None, str]:
    """No auth writes; suppress arbitrary stderr and never return credentials."""
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_PAGER": "cat"}
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint],
            capture_output=True,
            text=True,
            check=False,
            timeout=max(1, min(timeout, 20)),
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, "unavailable (gh missing or timed out)"
    if result.returncode:
        if "HTTP 404" in result.stderr:
            return None, "404"
        return None, "unavailable (API/auth/rate limit)"
    try:
        return json.loads(result.stdout), "ok"
    except ValueError:
        return None, "unavailable (invalid JSON)"


def project_version(repo: str, get=github_get) -> dict:
    base = f"repos/{OWNER}/{repo}"
    row = {
        "project": f"{OWNER}/{repo}",
        "kind": "unknown",
        "version": "unknown",
        "date": "unknown",
        "source": f"https://github.com/{OWNER}/{repo}",
        "status": "unknown",
    }
    release, status = get(base + "/releases/latest")
    if status == "ok" and isinstance(release, dict) and release.get("tag_name"):
        return {
            **row,
            "kind": "release",
            "version": release["tag_name"],
            "date": release.get("published_at") or "unknown",
            "source": release.get("html_url") or row["source"],
            "status": "ok",
        }
    if status != "404":
        return {
            **row,
            "status": status if status != "ok" else "unavailable (invalid release)",
        }
    tags, status = get(base + f"/tags?per_page={TAG_LIMIT}")
    if status != "ok" or not isinstance(tags, list):
        return {
            **row,
            "status": status if status != "ok" else "unavailable (invalid tags)",
        }
    if not tags:
        return {**row, "status": "no release or tags (or inaccessible)"}
    candidates = []
    for tag in tags[:TAG_LIMIT]:
        sha = tag.get("commit", {}).get("sha", "")
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or not tag.get("name"):
            return {**row, "status": "unavailable (invalid tag)"}
        commit, status = get(base + f"/commits/{sha}")
        if status != "ok" or not isinstance(commit, dict):
            return {**row, "status": "unknown (tag dates incomplete)"}
        date = (commit.get("commit", {}).get("committer") or {}).get("date")
        if not date:
            return {**row, "status": "unknown (tag dates incomplete)"}
        candidates.append((date, tag["name"]))
    date, name = max(candidates)
    return {
        **row,
        "kind": "tag",
        "version": name,
        "date": date,
        "source": row["source"] + "/tags",
        "status": f"newest commit date among first {len(tags[:TAG_LIMIT])} API tags; creation date unknown",
    }


def render(rows: list[dict]) -> str:
    from html import escape

    keys = ("project", "kind", "version", "date", "status", "source")

    def cell(value):
        return (
            escape(str(value))
            .replace("|", "&#124;")
            .replace("\n", " ")
            .replace("\r", " ")
        )

    return "\n".join(
        [
            "| Project | Kind | Version | Date | Status | Provenance |",
            "| --- | --- | --- | --- | --- | --- |",
            *["| " + " | ".join(cell(row[key]) for key in keys) + " |" for row in rows],
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--repo",
        action="append",
        help="Own repository name; repeat to override curated defaults.",
    )
    args = parser.parse_args(argv)
    repos = list(dict.fromkeys(args.repo or PROJECTS))
    if len(repos) > 20 or any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", repo) for repo in repos
    ):
        parser.error("use at most 20 own repository names (no paths)")
    rows = [project_version(repo) for repo in repos]
    print(json.dumps(rows, indent=2) if args.json else render(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
