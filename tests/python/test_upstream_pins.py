"""Upstream pin watch and reviewed HOME MCP tunnel bumps: offline, no secrets."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "upstream_pins.py"
WORKFLOW = ROOT / ".github" / "workflows" / "update-home-mcp-tunnel.yml"
spec = importlib.util.spec_from_file_location("upstream_pins", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
# dataclasses resolve annotations through sys.modules.
sys.modules[spec.name] = module
spec.loader.exec_module(module)

TARBALL = b"dc tarball"
ZIP = b"tunnel zip"
DC_INTEGRITY = "sha512-" + base64.b64encode(hashlib.sha512(TARBALL).digest()).decode()
ZIP_SHA = hashlib.sha256(ZIP).hexdigest()
COMMIT = "a" * 40
DOWNLOAD = "https://github.com/openai/tunnel-client/releases/download/v9.0.0/"


@pytest.fixture
def repo(tmp_path):
    for relative in (
        "config/home-mcp-tunnel/pins.json",
        "config/home-mcp-tunnel/package.json",
        "config/home-mcp-tunnel/package-lock.json",
        "nix/pkgs/neon-cli.nix",
        "nix/pkgs/cloudflare-cli.nix",
        "nix/pkgs/vercel-native.nix",
        "nix/modules/base.nix",
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / relative, target)
    return tmp_path


def pins(repo):
    return json.loads((repo / module.PINS).read_text())


def upstream(**overrides):
    """Fake registries: everything one stable release ahead of any real pin."""
    responses = {
        f"{module.NPM}/cf/latest": {
            "name": "cf",
            "version": "1.0.0-rc.2",
            "dist": {"integrity": "sha512-x"},
        },
        f"{module.NPM}/@wonderwhy-er%2Fdesktop-commander/latest": {
            "name": "@wonderwhy-er/desktop-commander",
            "version": "9.0.0",
            "dist": {
                "integrity": DC_INTEGRITY,
                "tarball": "https://registry.npmjs.org/dc.tgz",
            },
        },
        f"{module.NPM}/neon/latest": {
            "name": "neon",
            "version": "99.0.0",
            "dist": {"integrity": "sha512-x"},
        },
        f"{module.NPM}/@vercel%2Fvc-native-linux-x64/latest": {
            "name": "@vercel/vc-native-linux-x64",
            "version": "999.0.0",
            "dist": {"integrity": "sha512-x"},
        },
        f"{module.GITHUB}/repos/openai/tunnel-client/releases/latest": {
            "tag_name": "v9.0.0",
            "draft": False,
            "prerelease": False,
            "assets": [
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": DOWNLOAD + "SHA256SUMS.txt",
                },
                {
                    "name": "tunnel-client-v9.0.0-linux-amd64.zip",
                    "browser_download_url": DOWNLOAD
                    + "tunnel-client-v9.0.0-linux-amd64.zip",
                },
            ],
        },
        f"{module.GITHUB}/repos/openai/tunnel-client/commits/v9.0.0": {"sha": COMMIT},
        f"{module.GITHUB}/repos/cloudflare/cloudflared/releases/latest": {
            "tag_name": "9999.1.0",
            "draft": False,
            "prerelease": False,
        },
        "https://registry.npmjs.org/dc.tgz": TARBALL,
        DOWNLOAD + "SHA256SUMS.txt": (
            f"{'b' * 64}  tunnel-client-v9.0.0-darwin-arm64.zip\n"
            f"{ZIP_SHA}  tunnel-client-v9.0.0-linux-amd64.zip\n"
        ).encode(),
        DOWNLOAD + "tunnel-client-v9.0.0-linux-amd64.zip": ZIP,
    } | overrides
    seen = []

    def get(url, limit):
        seen.append(url)
        value = responses[url]
        return value if isinstance(value, bytes) else json.dumps(value).encode()

    get.seen = seen
    return get


def by_name(rows):
    return {row["name"]: row for row in rows}


def test_check_reports_every_owner_without_writing(repo, monkeypatch):
    monkeypatch.setattr(module, "locked_cloudflared", lambda root: "2026.10.3")
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    rows = by_name(module.check(repo, upstream()))
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before
    current = pins(repo)
    assert (
        rows["desktop-commander"]["current"] == current["desktopCommander"]["version"]
    )
    assert rows["tunnel-client"]["current"] == current["tunnelClient"]["version"]
    assert rows["neon"]["current"] == module.nix_version(repo / "nix/pkgs/neon-cli.nix")
    for name in ("desktop-commander", "tunnel-client", "neon", "vercel"):
        assert rows[name]["status"] == "update-available", name
    # The Nix artifact is the current pin; latest is separately grounded upstream.
    assert rows["cloudflared"]["status"] == "update-available"
    assert rows["cloudflared"]["owner"] == "nix/pkgs/cloudflared.nix"
    assert rows["cloudflared"]["current"] == "2026.10.3"
    assert rows["cloudflared"]["latest"] == "9999.1.0"
    assert rows["wrangler"]["status"] == "project-local"
    assert "update-available" in module.render_markdown(list(rows.values()))


def test_check_marks_equal_versions_current(repo, monkeypatch):
    monkeypatch.setattr(module, "locked_cloudflared", lambda root: "9999.1.0")
    current = pins(repo)
    release = json.loads(
        upstream()(f"{module.GITHUB}/repos/openai/tunnel-client/releases/latest", 0)
    )
    get = upstream(
        **{
            f"{module.GITHUB}/repos/openai/tunnel-client/releases/latest": release
            | {"tag_name": "v" + current["tunnelClient"]["version"]}
        }
    )
    rows = by_name(module.check(repo, get))
    assert rows["tunnel-client"]["status"] == "current"
    assert rows["cloudflared"]["status"] == "current"


def test_check_without_nix_is_unknown_not_guessed(repo):
    rows = by_name(module.check(repo, upstream(), use_nix=False))
    assert rows["cloudflared"]["status"] == "unknown-current"


@pytest.mark.parametrize("tag", ["v9.0.0-rc1", "9.0", "latest"])
def test_prerelease_or_garbage_is_an_error(repo, monkeypatch, tag):
    monkeypatch.setattr(module, "locked_cloudflared", lambda root: "1.0.0")
    url = f"{module.GITHUB}/repos/cloudflare/cloudflared/releases/latest"
    get = upstream(**{url: {"tag_name": tag, "draft": False, "prerelease": False}})
    row = by_name(module.check(repo, get))["cloudflared"]
    assert row["status"] == "error"


def test_flagged_prerelease_is_rejected():
    url = f"{module.GITHUB}/repos/openai/tunnel-client/releases/latest"
    release = json.loads(upstream()(url, 0)) | {"prerelease": True}
    with pytest.raises(ValueError, match="not published stable"):
        module.github_latest(upstream(**{url: release}), "openai/tunnel-client")


def test_wrangler_global_owner_is_a_policy_violation(repo, monkeypatch):
    monkeypatch.setattr(module, "locked_cloudflared", lambda root: "1.0.0")
    base = repo / "nix/modules/base.nix"
    base.write_text(
        base.read_text().replace("packages = with pkgs; [", "packages = with pkgs; [\n      wrangler", 1)
    )
    row = by_name(module.check(repo, upstream()))["wrangler"]
    assert row["status"] == "policy-violation"
    assert row["current"] == "nix/modules/base.nix"


def test_real_repo_keeps_wrangler_project_local():
    assert module.wrangler_global_owners(ROOT) == []


def test_tunnel_proposal_pins_verified_digest_and_commit(repo):
    proposal = module.propose(repo, "tunnel-client", apply=True, get=upstream())
    tunnel = pins(repo)["tunnelClient"]
    assert proposal["new"] == tunnel["version"] == "9.0.0"
    assert tunnel["asset"] == "tunnel-client-v9.0.0-linux-amd64.zip"
    assert tunnel["sha256"] == ZIP_SHA
    assert tunnel["gitSha"] == COMMIT
    assert tunnel["repository"] == "openai/tunnel-client"
    assert (
        pins(repo)["desktopCommander"]
        == json.loads((ROOT / module.PINS).read_text())["desktopCommander"]
    )


def test_tunnel_proposal_rejects_tampered_asset(repo):
    get = upstream(**{DOWNLOAD + "tunnel-client-v9.0.0-linux-amd64.zip": b"tampered"})
    before = (repo / module.PINS).read_bytes()
    with pytest.raises(ValueError, match="does not match"):
        module.propose(repo, "tunnel-client", apply=True, get=get)
    assert (repo / module.PINS).read_bytes() == before


def test_tunnel_proposal_requires_listed_digest(repo):
    get = upstream(**{DOWNLOAD + "SHA256SUMS.txt": b"deadbeef  other.zip\n"})
    with pytest.raises(ValueError, match="exactly one digest"):
        module.propose(repo, "tunnel-client", apply=False, get=get)


def test_dc_proposal_rejects_integrity_mismatch(repo):
    get = upstream(**{"https://registry.npmjs.org/dc.tgz": b"other"})
    with pytest.raises(ValueError, match="integrity"):
        module.propose(repo, "desktop-commander", apply=True, get=get)


def test_dc_proposal_relocks_then_restores_on_failure(repo, monkeypatch):
    def failing_relock(root, new_pins):
        (root / module.TUNNEL_DIR / "package.json").write_text("broken")
        raise ValueError("package-lock.json does not match the proposed DC pin")

    monkeypatch.setattr(module, "relock_dc", failing_relock)
    before = {p: p.read_bytes() for p in (repo / module.TUNNEL_DIR).iterdir()}
    with pytest.raises(ValueError):
        module.propose(repo, "desktop-commander", apply=True, get=upstream())
    assert {p: p.read_bytes() for p in (repo / module.TUNNEL_DIR).iterdir()} == before


def test_dc_proposal_dry_run_writes_nothing(repo):
    before = (repo / module.PINS).read_bytes()
    proposal = module.propose(repo, "desktop-commander", apply=False, get=upstream())
    assert proposal["pins"]["desktopCommander"]["integrity"] == DC_INTEGRITY
    assert (repo / module.PINS).read_bytes() == before


@pytest.mark.parametrize("name", ["desktop-commander", "tunnel-client"])
def test_never_downgrades_or_reapplies(repo, name):
    current = pins(repo)
    get = upstream(
        **{
            f"{module.NPM}/@wonderwhy-er%2Fdesktop-commander/latest": {
                "name": "@wonderwhy-er/desktop-commander",
                "version": "0.0.1",
                "dist": {"integrity": DC_INTEGRITY, "tarball": "x"},
            },
            f"{module.GITHUB}/repos/openai/tunnel-client/releases/latest": {
                "tag_name": "v" + current["tunnelClient"]["version"],
                "draft": False,
                "prerelease": False,
            },
        }
    )
    assert module.propose(repo, name, apply=True, get=get) is None
    assert pins(repo) == current


def test_pr_body_keeps_activation_human():
    body = module.pr_body("tunnel-client", {"old": "1.0.0", "new": "1.0.1"})
    for required in (
        "No auto-merge and no activation",
        "smoke-home-mcp-tunnel.py",
        "Rollback",
    ):
        assert required in body


def test_workflow_is_pr_only_and_pin_scoped():
    text = WORKFLOW.read_text()
    workflow = yaml.safe_load(text)
    assert workflow["permissions"] == {"contents": "read"}
    watch, propose = workflow["jobs"]["watch"], workflow["jobs"]["propose"]
    assert "permissions" not in watch
    assert propose["strategy"]["matrix"]["component"] == [
        "desktop-commander",
        "tunnel-client",
    ]
    steps = {step.get("name"): step for step in propose["steps"]}
    assert (
        "nix shell --inputs-from . nixpkgs#nodejs"
        in steps["Propose pinned upstream stable release"]["run"]
    )
    assert "config/home-mcp-tunnel/(pins" in steps["Guard changed files"]["run"]
    assert "test_home_mcp_tunnel.py" in steps["Validate pin contracts"]["run"]
    assert steps["Create pull request"]["with"]["add-paths"].split() == [
        "config/home-mcp-tunnel/pins.json",
        "config/home-mcp-tunnel/package.json",
        "config/home-mcp-tunnel/package-lock.json",
    ]
    for forbidden in (
        "gh pr merge",
        "automerge",
        "--admin",
        "install-home-mcp-tunnel.sh",
        "systemctl",
        "home-manager switch",
        "runtime.env",
        "secrets.",
        "npm install -g",
    ):
        assert forbidden not in text, forbidden


def test_configured_cloudflared_matches_artifact_pin_not_lagging_nixpkgs():
    if not shutil.which("nix"):
        pytest.skip("Nix evaluation unavailable")
    assert module.locked_cloudflared(ROOT) == module.nix_version(ROOT / "nix/pkgs/cloudflared.nix")


@pytest.mark.parametrize("version", ["1.0.0-rc.2", "1.0.0-rc.3", "1.0.0"])
def test_cf_is_always_held_out_of_automatic_updates(repo, version):
    get = upstream(
        **{
            f"{module.NPM}/cf/latest": {
                "name": "cf",
                "version": version,
                "dist": {"integrity": "sha512-x"},
            }
        }
    )
    row = by_name(module.check(repo, get, use_nix=False))["cloudflare-cli"]
    assert row["status"] == "HOLD"
    assert row["latest"] == version
    assert row["current"] == "1.0.0-rc.2"
    assert row["owner"] == "nix/pkgs/cloudflare-cli.nix"
    assert "cloudflare-cli" not in module.PROPOSERS
    assert "cf" not in module.PROPOSERS
    assert "cf may be prerelease" in module.render_markdown([row])


@pytest.mark.parametrize(
    "changes",
    [
        {"name": "cloudflared"},
        {"version": "latest"},
        {"dist": {}},
    ],
)
def test_cf_rejects_invalid_registry_metadata(repo, changes):
    manifest = {
        "name": "cf",
        "version": "1.0.0-rc.2",
        "dist": {"integrity": "sha512-x"},
    } | changes
    row = by_name(
        module.check(
            repo,
            upstream(
                **{
                    f"{module.NPM}/cf/latest": manifest,
                }
            ),
            use_nix=False,
        )
    )["cloudflare-cli"]
    assert row["status"] == "error"
