#!/usr/bin/env python3
"""Reviewable Treehouse release-tag proposal (Nix owns installation, not treehouse update)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

UPSTREAM = "https://api.github.com/repos/kunchenguid/treehouse/releases/latest"
SOURCE_RE = re.compile(
    r'(?m)^(?P<indent>\s*)url = "github:kunchenguid/treehouse/v'
    r'(?P<version>[0-9]+\.[0-9]+\.[0-9]+)";$'
)
TAG_RE = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)\Z")


def version_tuple(version: str) -> tuple[int, int, int]:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("invalid_semantic_version")
    return tuple(int(part) for part in version.split("."))


def proposed_version(source: str, release: dict) -> tuple[str, str] | None:
    matches = list(SOURCE_RE.finditer(source))
    if len(matches) != 1:
        raise ValueError("expected_one_treehouse_release_tag")
    if not isinstance(release, dict):
        raise ValueError("invalid_release_payload")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not TAG_RE.fullmatch(tag):
        raise ValueError("latest_release_tag_not_stable_semver")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("latest_release_not_published_stable")
    if not isinstance(release.get("published_at"), str) or not release["published_at"]:
        raise ValueError("latest_release_missing_publish_date")
    new = tag[1:]
    old = matches[0].group("version")
    if version_tuple(new) <= version_tuple(old):
        return None
    updated = source[: matches[0].start("version")] + new + source[matches[0].end("version") :]
    return updated, tag


def latest_release() -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "dotfiles-treehouse-updater"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(UPSTREAM, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            if reply.status != 200:
                raise ValueError("upstream_release_api_error")
            payload = reply.read(131073)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError("upstream_release_unavailable") from exc
    if len(payload) > 131072:
        raise ValueError("upstream_release_payload_too_large")
    try:
        value = json.loads(payload)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("upstream_release_json_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError("upstream_release_not_object")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="edit only the release tag in flake.nix")
    parser.add_argument(
        "--flake",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "flake.nix",
        help="flake.nix path (for offline tests)",
    )
    args = parser.parse_args()
    try:
        current = args.flake.read_text(encoding="utf-8")
        proposal = proposed_version(current, latest_release())
        if proposal is None:
            print("treehouse_release=no_change")
            return 0
        result, tag = proposal
        if args.apply:
            # Narrow textual replacement preserves all other flake inputs and formatting.
            args.flake.write_text(result, encoding="utf-8")
        print("treehouse_release=" + ("updated_" if args.apply else "proposed_") + tag)
        return 0
    except (OSError, ValueError) as exc:
        print("treehouse_release_error=" + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
