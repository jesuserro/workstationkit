#!/usr/bin/env python3
"""Watch upstream versions of pinned runtimes and propose reviewed bumps.

``check`` is read-only: it reads each pin from its single owner file and asks
the upstream registry for its latest *stable* release. The cf candidate is
reported on HOLD separately. Nothing is installed.

``propose`` exists only for the HOME MCP tunnel runtimes
(``config/home-mcp-tunnel/pins.json``). It never downgrades, rejects
prereleases, and pins the exact integrity/digest that upstream publishes and
that the installer re-verifies before its atomic promotion. Activation stays a
human step; older versioned release directories remain for rollback.

Nix-owned Neon/Vercel are reported only (their derivation hashes need a Nix
rebuild). Official npm cf is a separate release candidate on HOLD; no proposer
can apply it, including after a future stable release. cloudflared has a verified
official artifact pin in its Nix package; the configured Home Manager version is
compared with upstream separately. Wrangler is
intentionally project-local and must never gain a global owner here.
"""

from __future__ import annotations

import argparse
import base64
import dataclasses
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TUNNEL_DIR = Path("config/home-mcp-tunnel")
PINS = TUNNEL_DIR / "pins.json"
NPM = "https://registry.npmjs.org"
GITHUB = "https://api.github.com"
STABLE_RE = re.compile(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)\Z")
NIX_VERSION_RE = re.compile(r'(?m)^\s*version = "([^"]+)";$')
JSON_LIMIT = 2 * 1024 * 1024
ASSET_LIMIT = 256 * 1024 * 1024

Fetch = Callable[[str, int], bytes]


@dataclasses.dataclass(frozen=True)
class Component:
    name: str
    owner: str  # The only file (or flake input) that holds the pin.
    upstream: str
    action: str


COMPONENTS = (
    Component(
        "desktop-commander",
        str(PINS),
        "npm @wonderwhy-er/desktop-commander (dist-tag latest)",
        "update-home-mcp-tunnel workflow opens a reviewed PR",
    ),
    Component(
        "tunnel-client",
        str(PINS),
        "github openai/tunnel-client (latest stable release)",
        "update-home-mcp-tunnel workflow opens a reviewed PR",
    ),
    Component(
        "neon",
        "nix/pkgs/neon-cli.nix",
        "npm neon (dist-tag latest)",
        "manual reviewed bump: version, tarball hash, lock and npmDepsHash",
    ),
    Component(
        "vercel",
        "nix/pkgs/vercel-native.nix",
        "npm @vercel/vc-native-linux-x64 (dist-tag latest)",
        "manual reviewed bump: version and fetchurl hash",
    ),
    Component(
        "cloudflare-cli",
        "nix/pkgs/cloudflare-cli.nix",
        "npm cf (dist-tag latest; may be prerelease)",
        "HOLD: release candidate; manual review, lock and Nix rebuild only",
    ),
    Component(
        "cloudflared",
        "nix/pkgs/cloudflared.nix",
        "github cloudflare/cloudflared (latest stable release)",
        "manual reviewed bump: official artifact version and verified SHA256",
    ),
    Component(
        "wrangler",
        "project-local (package.json of each Workers project)",
        "not monitored globally",
        "keep project-local; never install globally",
    ),
)


def stable(version: object) -> tuple[int, int, int]:
    match = STABLE_RE.fullmatch(version) if isinstance(version, str) else None
    if not match:
        raise ValueError(f"not a stable release version: {version!r}")
    return tuple(int(part) for part in match.groups())


def fetch(url: str, limit: int = JSON_LIMIT) -> bytes:
    headers = {"User-Agent": "dotfiles-upstream-pins"}
    if url.startswith(GITHUB):
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            payload = reply.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f"upstream unavailable: {url}") from exc
    if len(payload) > limit:
        raise ValueError(f"upstream payload too large: {url}")
    return payload


def fetch_json(get: Fetch, url: str) -> dict:
    try:
        value = json.loads(get(url, JSON_LIMIT))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"upstream JSON invalid: {url}") from exc
    if isinstance(value, dict):
        return value
    raise ValueError(f"upstream JSON not an object: {url}")


def npm_latest(get: Fetch, package: str) -> dict:
    manifest = fetch_json(get, f"{NPM}/{urllib.parse.quote(package, safe='@')}/latest")
    stable(manifest.get("version"))
    if manifest.get("name") != package:
        raise ValueError(f"npm manifest name mismatch for {package}")
    integrity = manifest.get("dist", {}).get("integrity", "")
    if not integrity.startswith("sha512-"):
        raise ValueError(f"npm {package} lacks sha512 integrity")
    return manifest


def cloudflare_candidate(get: Fetch) -> str:
    """Report official cf candidates without admitting them to stable proposers."""
    manifest = fetch_json(get, f"{NPM}/cf/latest")
    version = manifest.get("version")
    if not isinstance(version, str) or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?", version
    ):
        raise ValueError("invalid cf candidate version")
    if manifest.get("name") != "cf":
        raise ValueError("npm manifest name mismatch for cf")
    if not manifest.get("dist", {}).get("integrity", "").startswith("sha512-"):
        raise ValueError("npm cf lacks sha512 integrity")
    return version


def github_latest(get: Fetch, repository: str) -> dict:
    release = fetch_json(get, f"{GITHUB}/repos/{repository}/releases/latest")
    stable(release.get("tag_name"))
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError(f"{repository} latest release is not published stable")
    return release


def nix_version(path: Path) -> str:
    versions = NIX_VERSION_RE.findall(path.read_text())
    if len(versions) != 1:
        raise ValueError(f"expected exactly one version in {path}")
    return versions[0]


def locked_cloudflared(root: Path) -> str:
    nix = shutil.which("nix")
    if not nix:
        raise ValueError("nix unavailable; cannot read the configured cloudflared pin")
    expression = (
        f"let f = builtins.getFlake (toString {root}); "
        'ps = builtins.filter (p: (p.pname or "") == "cloudflared") '
        'f.homeConfigurations."jesus@home-wsl".config.home.packages; '
        'in if builtins.length ps == 1 then (builtins.head ps).version '
        'else throw "expected one cloudflared owner"'
    )
    result = subprocess.run(
        [nix, "eval", "--raw", "--impure", "--expr", expression],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if result.returncode:
        raise ValueError("nix eval of configured cloudflared pin failed")
    return result.stdout.strip()


def wrangler_global_owners(root: Path) -> list[str]:
    return [
        str(path.relative_to(root))
        for path in sorted((root / "nix").rglob("*.nix"))
        if re.search(r"\bwrangler\b", path.read_text())
    ]


def compare(current: str, latest: str) -> str:
    if stable(latest) > stable(current):
        return "update-available"
    return "current" if stable(latest) == stable(current) else "pin-ahead"


def check(root: Path, get: Fetch = fetch, use_nix: bool = True) -> list[dict]:
    pins = json.loads((root / PINS).read_text())
    current: dict[str, Callable[[], str]] = {
        "desktop-commander": lambda: pins["desktopCommander"]["version"],
        "tunnel-client": lambda: pins["tunnelClient"]["version"],
        "neon": lambda: nix_version(root / "nix/pkgs/neon-cli.nix"),
        "vercel": lambda: nix_version(root / "nix/pkgs/vercel-native.nix"),
        "cloudflare-cli": lambda: nix_version(root / "nix/pkgs/cloudflare-cli.nix"),
        "cloudflared": lambda: locked_cloudflared(root) if use_nix else "",
    }
    latest: dict[str, Callable[[], str]] = {
        "desktop-commander": lambda: npm_latest(
            get, pins["desktopCommander"]["package"]
        )["version"],
        "tunnel-client": lambda: github_latest(get, pins["tunnelClient"]["repository"])[
            "tag_name"
        ].removeprefix("v"),
        "neon": lambda: npm_latest(get, "neon")["version"],
        "vercel": lambda: npm_latest(get, "@vercel/vc-native-linux-x64")["version"],
        "cloudflare-cli": lambda: cloudflare_candidate(get),
        "cloudflared": lambda: github_latest(get, "cloudflare/cloudflared")[
            "tag_name"
        ].removeprefix("v"),
    }
    rows = []
    for component in COMPONENTS:
        row = dataclasses.asdict(component) | {
            "current": "",
            "latest": "",
            "status": "",
        }
        try:
            if component.name == "wrangler":
                owners = wrangler_global_owners(root)
                row["status"] = "policy-violation" if owners else "project-local"
                row["current"] = ",".join(owners)
            else:
                row["current"] = current[component.name]()
                row["latest"] = latest[component.name]()
                if component.name == "cloudflare-cli":
                    row["status"] = "HOLD"
                elif not row["current"]:
                    row["status"] = "unknown-current"
                else:
                    row["status"] = compare(row["current"], row["latest"])
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
            row["status"] = "error"
            row["error"] = str(exc)
        rows.append(row)
    return rows


def render_text(rows: list[dict]) -> str:
    keys = ("name", "current", "latest", "status", "owner", "action", "error")
    return "\n".join(
        " ".join(f"{key}={json.dumps(row[key])}" for key in keys if key in row)
        for row in rows
    )


def render_markdown(rows: list[dict]) -> str:
    lines = [
        "## Upstream pin watch",
        "",
        "| Component | Pinned | Latest upstream (cf may be prerelease) | Status | Owner | Action |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        status = row["status"] + (f" ({row['error']})" if "error" in row else "")
        lines.append(
            f"| {row['name']} | {row['current'] or '-'} | {row['latest'] or '-'} "
            f"| {status} | {row['owner']} | {row['action']} |"
        )
    lines += ["", "Read-only report: nothing was installed or activated."]
    return "\n".join(lines) + "\n"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tunnel_proposal(get: Fetch, pins: dict) -> dict | None:
    tunnel = pins["tunnelClient"]
    release = github_latest(get, tunnel["repository"])
    version = release["tag_name"].removeprefix("v")
    if stable(version) <= stable(tunnel["version"]):
        return None
    asset = f"tunnel-client-v{version}-linux-amd64.zip"
    urls = {
        item.get("name"): item.get("browser_download_url", "")
        for item in release.get("assets", [])
        if isinstance(item, dict)
    }
    prefix = f"https://github.com/{tunnel['repository']}/releases/download/"
    for name in (asset, "SHA256SUMS.txt"):
        if not urls.get(name, "").startswith(prefix):
            raise ValueError(f"release {version} lacks asset {name}")
    sums = get(urls["SHA256SUMS.txt"], JSON_LIMIT).decode()
    listed = [
        line.split()[0]
        for line in sums.splitlines()
        if len(line.split()) == 2 and line.split()[1].lstrip("*") == asset
    ]
    if len(listed) != 1 or not re.fullmatch(r"[0-9a-f]{64}", listed[0]):
        raise ValueError(f"SHA256SUMS.txt does not list exactly one digest for {asset}")
    if sha256_hex(get(urls[asset], ASSET_LIMIT)) != listed[0]:
        raise ValueError(f"downloaded {asset} does not match SHA256SUMS.txt")
    commit = fetch_json(
        get, f"{GITHUB}/repos/{tunnel['repository']}/commits/{release['tag_name']}"
    )
    if not re.fullmatch(r"[0-9a-f]{40}", str(commit.get("sha"))):
        raise ValueError(f"cannot resolve commit for {release['tag_name']}")
    updated = dict(
        tunnel, version=version, gitSha=commit["sha"], asset=asset, sha256=listed[0]
    )
    return {
        "old": tunnel["version"],
        "new": version,
        "pins": dict(pins, tunnelClient=updated),
    }


def dc_proposal(get: Fetch, pins: dict) -> dict | None:
    dc = pins["desktopCommander"]
    manifest = npm_latest(get, dc["package"])
    if stable(manifest["version"]) <= stable(dc["version"]):
        return None
    tarball = get(manifest["dist"]["tarball"], ASSET_LIMIT)
    digest = "sha512-" + base64.b64encode(hashlib.sha512(tarball).digest()).decode()
    if digest != manifest["dist"]["integrity"]:
        raise ValueError("downloaded DC tarball does not match registry integrity")
    updated = dict(dc, version=manifest["version"], integrity=digest)
    return {
        "old": dc["version"],
        "new": manifest["version"],
        "pins": dict(pins, desktopCommander=updated),
    }


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n")


def relock_dc(root: Path, pins: dict) -> None:
    """Minimal lock update with exact pins; no install scripts ever run."""
    dc = pins["desktopCommander"]
    package_path = root / TUNNEL_DIR / "package.json"
    package = json.loads(package_path.read_text())
    package["version"] = dc["version"]
    write_json(package_path, package)
    subprocess.run(
        [
            "npm",
            "install",
            "--package-lock-only",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--save-exact",
            f"{dc['package']}@{dc['version']}",
        ],
        cwd=root / TUNNEL_DIR,
        check=True,
    )
    lock = json.loads((root / TUNNEL_DIR / "package-lock.json").read_text())
    entry = lock["packages"][f"node_modules/{dc['package']}"]
    if entry["version"] != dc["version"] or entry["integrity"] != dc["integrity"]:
        raise ValueError("package-lock.json does not match the proposed DC pin")


PROPOSERS = {"desktop-commander": dc_proposal, "tunnel-client": tunnel_proposal}


def propose(root: Path, name: str, apply: bool, get: Fetch = fetch) -> dict | None:
    pins_path = root / PINS
    pins = json.loads(pins_path.read_text())
    proposal = PROPOSERS[name](get, pins)
    if proposal is None or not apply:
        return proposal
    originals = {
        path: path.read_bytes()
        for path in (
            pins_path,
            root / TUNNEL_DIR / "package.json",
            root / TUNNEL_DIR / "package-lock.json",
        )
    }
    try:
        write_json(pins_path, proposal["pins"])
        if name == "desktop-commander":
            relock_dc(root, proposal["pins"])
    except BaseException:
        for path, data in originals.items():
            path.write_bytes(data)
        raise
    return proposal


def pr_body(name: str, proposal: dict) -> str:
    return f"""Upstream stable release bump for the HOME MCP tunnel **{name}** runtime,
proposed by `scripts/upstream_pins.py propose`: {proposal["old"]} → {proposal["new"]}.

- Only `config/home-mcp-tunnel/pins.json` (and, for Desktop Commander, the
  exact npm `package.json`/`package-lock.json` pin) change.
- The pinned integrity/SHA-256 was verified against the downloaded artifact;
  `scripts/install-home-mcp-tunnel.sh` re-verifies it before promotion.
- No auto-merge and no activation. Before merging, on the HOME host run
  `scripts/install-home-mcp-tunnel.sh` and
  `python3 -I scripts/smoke-home-mcp-tunnel.py`; activate the Home Manager
  generation from an independent terminal (not through the tunnel).
- Rollback: the previous versioned release directory is kept; switch back to
  the previous Home Manager generation.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("check", help="read-only upstream report")
    report.add_argument(
        "--format", choices=("text", "json", "markdown"), default="text"
    )
    report.add_argument(
        "--no-nix", action="store_true", help="skip nix eval (cloudflared)"
    )
    report.add_argument(
        "--fail-on-update",
        action="store_true",
        help="exit 1 when a pinned update exists",
    )
    bump = commands.add_parser("propose", help="reviewed HOME MCP tunnel pin bump")
    bump.add_argument("component", choices=sorted(PROPOSERS))
    bump.add_argument("--apply", action="store_true", help="rewrite pins (and DC lock)")
    bump.add_argument(
        "--body", type=Path, help="write a PR body here when a bump exists"
    )
    args = parser.parse_args()

    if args.command == "check":
        rows = check(args.root, use_nix=not args.no_nix)
        render = {"text": render_text, "markdown": render_markdown}.get(args.format)
        print(render(rows) if render else json.dumps(rows, indent=2))
        if any(row["status"] in ("error", "policy-violation") for row in rows):
            return 2
        return int(
            args.fail_on_update and any(r["status"] == "update-available" for r in rows)
        )

    try:
        proposal = propose(args.root, args.component, args.apply)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"upstream_pins_error={exc}", file=sys.stderr)
        return 2
    if proposal is None:
        print(f"{args.component}=no_change")
        return 0
    if args.body:
        args.body.write_text(pr_body(args.component, proposal))
    verb = "updated" if args.apply else "proposed"
    print(f"{args.component}={verb}_{proposal['old']}_to_{proposal['new']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
