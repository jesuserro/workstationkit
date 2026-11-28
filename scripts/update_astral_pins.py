#!/usr/bin/env python3
"""Reviewable updates for official Astral MUSL binaries, never a host install.

Default mode only reports release candidates. --write changes the Nix pins
for review/CI in the daily Astral PR. Activation is a separate human decision.
Only official GitHub release asset SHA-256 digests can become Nix SRI hashes.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PIN_FILE = ROOT / "nix" / "pkgs" / "astral-binaries.nix"
TOOLS = ("ruff", "ty", "uv")
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
DIGEST_RE = re.compile(r"^sha256:([0-9a-f]{64})$")


def pin_block(source: str, tool: str) -> re.Match[str]:
    """Locate exactly one pinned derivation; refuse ambiguous Nix sources."""
    pattern = re.compile(
        rf'(?m)^  {re.escape(tool)} = mkAstralBinary \{{\s*'
        rf'pname = "{re.escape(tool)}";\s*'
        r'version = "(?P<version>[0-9.]+)";\s*'
        r'hash = "(?P<hash>sha256-[A-Za-z0-9+/=]+)";\s*\};'
    )
    matches = list(pattern.finditer(source))
    if len(matches) != 1 or not VERSION_RE.fullmatch(matches[0].group("version")):
        raise ValueError(f"exactly one valid {tool} pin required")
    return matches[0]


def version_parts(value: str) -> tuple[int, int, int]:
    if not VERSION_RE.fullmatch(value):
        raise ValueError(f"invalid stable release version {value!r}")
    return tuple(int(part) for part in value.split("."))  # type: ignore[return-value]


def sha256_sri(digest: str) -> str:
    match = DIGEST_RE.fullmatch(digest)
    if match is None:
        raise ValueError("GitHub asset has no valid SHA-256 digest")
    return "sha256-" + base64.b64encode(bytes.fromhex(match.group(1))).decode("ascii")


def latest_release(tool: str, token: str = "") -> tuple[str, str]:
    if tool not in TOOLS:
        raise ValueError("unsupported Astral tool")
    url = f"https://api.github.com/repos/astral-sh/{tool}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "jesuserro-dotfiles-astral-pin-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=25) as response:
        release: dict[str, Any] = json.load(response)
    version = str(release.get("tag_name", ""))
    if release.get("draft") or release.get("prerelease"):
        raise ValueError(f"{tool}: release is not stable")
    version_parts(version)
    asset_name = f"{tool}-x86_64-unknown-linux-musl.tar.gz"
    assets = [asset for asset in release.get("assets", []) if asset.get("name") == asset_name]
    if len(assets) != 1:
        raise ValueError(f"{tool}: expected one official {asset_name} asset")
    return version, sha256_sri(str(assets[0].get("digest", "")))


def apply_versions(source: str, latest: dict[str, tuple[str, str]]) -> tuple[str, list[str]]:
    changes: list[str] = []
    for tool in TOOLS:
        if tool not in latest:
            raise ValueError(f"missing latest release for {tool}")
        version, digest = latest[tool]
        version_parts(version)
        if not re.fullmatch(r"sha256-[A-Za-z0-9+/]{43}=", digest):
            raise ValueError(f"{tool}: invalid SRI hash")
        match = pin_block(source, tool)
        before = match.group("version")
        if version_parts(version) < version_parts(before):
            # Never downgrade a reviewed pin if upstream release data regresses.
            raise ValueError(f"{tool}: upstream version {version} is below reviewed {before}")
        if version == before:
            if digest != match.group("hash"):
                raise ValueError(f"{tool}: upstream asset digest changed for pinned {version}")
            continue
        old_block = match.group(0)
        new_block = old_block.replace(f'version = "{before}";', f'version = "{version}";')
        new_block = new_block.replace(
            f'hash = "{match.group("hash")}";', f'hash = "{digest}";'
        )
        source = source[:match.start()] + new_block + source[match.end():]
        changes.append(f"{tool}: {before} -> {version}")
    return source, changes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write reviewed Nix pin candidates")
    args = parser.parse_args()
    before = PIN_FILE.read_text(encoding="utf-8")
    candidates = {
        tool: latest_release(tool, os.environ.get("GITHUB_TOKEN", ""))
        for tool in TOOLS
    }
    after, changes = apply_versions(before, candidates)
    if changes:
        print("\n".join(changes), flush=True)
    else:
        print("Astral pins current: no release changes", flush=True)
    if args.write and after != before:
        PIN_FILE.write_text(after, encoding="utf-8")
    elif after != before:
        print("Read-only preview; use --write to propose these pins")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
