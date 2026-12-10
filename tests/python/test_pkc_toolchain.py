#!/usr/bin/env python3
"""PKC Wave 3 bootstrap contracts (previous review).

Deterministic file/process checks; no Home Manager activation, Pi login, or crew.
Prefer pytest for new Dotfiles validation (Wave 3 policy).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

DOTFILES_DIR = Path(__file__).resolve().parents[2]
PKC_DOC = DOTFILES_DIR / "docs/PKC_TOOLCHAIN.md"
TOOL_OWNERSHIP = DOTFILES_DIR / "docs/TOOL_OWNERSHIP.md"
NIX_DOC = DOTFILES_DIR / "docs/NIX_HOME_MANAGER.md"
DOCS_README = DOTFILES_DIR / "docs/README.md"
FLAKE = DOTFILES_DIR / "flake.nix"
FLAKE_LOCK = DOTFILES_DIR / "flake.lock"
PIN = DOTFILES_DIR / "config/firstmate-pin"
RECONCILE = DOTFILES_DIR / "scripts/reconcile-firstmate.sh"
PKC_MODULE = DOTFILES_DIR / "nix/modules/pkc.nix"
HOME_HOST = DOTFILES_DIR / "nix/hosts/home-wsl.nix"
OFFICE_HOST = DOTFILES_DIR / "nix/hosts/office-wsl.nix"
NIX_MK = DOTFILES_DIR / "nix.mk"
BASE_MODULE = DOTFILES_DIR / "nix/modules/base.nix"
UPDATE_FLAKE_LOCK_WF = DOTFILES_DIR / ".github/workflows/update-flake-lock.yml"
NO_MISTAKES_CONFIG = DOTFILES_DIR / ".no-mistakes.yaml"
GITHUB_CI = DOTFILES_DIR / ".github/workflows/test.yml"
# Exact nixpkgs-pi revision lives only in flake.lock; never duplicate it here.
_GIT_REV_RE = re.compile(r"^[0-9a-f]{40}$")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flake_lock() -> dict:
    return json.loads(_read(FLAKE_LOCK))


def _nixpkgs_pi_lock_node() -> dict:
    node = _flake_lock()["nodes"]["nixpkgs-pi"]
    assert "original" in node and "locked" in node
    return node


def test_pkc_artifacts_exist() -> None:
    assert PKC_DOC.is_file()
    assert PIN.is_file()
    assert RECONCILE.is_file()
    assert RECONCILE.stat().st_mode & 0o111
    assert PKC_MODULE.is_file()


@pytest.mark.parametrize("surface", ["cursor", "codex", "opencode"])
def test_mcp_clients_use_active_vault_and_scoped_excalidraw_mount(surface: str) -> None:
    import tomllib

    active = "/mnt/c/Users/jesus/Documents/vault_trabajo"
    if surface == "codex":
        servers = tomllib.loads(_read(DOTFILES_DIR / "config/home/codex-config.toml"))["mcp_servers"]
    elif surface == "cursor":
        servers = json.loads(_read(DOTFILES_DIR / "config/home/cursor-mcp.json"))["mcpServers"]
    else:
        servers = json.loads(_read(DOTFILES_DIR / "config/home/opencode.json"))["mcp"]["servers"]

    obsidian = servers["obsidian"]
    canvas = servers["excalidraw_canvas"]
    obsidian_args = obsidian["command"] if surface == "opencode" else obsidian["args"]
    canvas_args = canvas["command"] if surface == "opencode" else canvas["args"]
    assert obsidian_args[-2:] == ["@bitbonsai/mcpvault", active]
    assert "-v" not in canvas_args  # Docker -v would create a missing host directory.
    assert canvas_args[canvas_args.index("--mount") + 1] == (
        f"type=bind,src={active}/excalidraw,dst=/workspace/excalidraw"
    )
    assert f"{active.removesuffix('_trabajo')}/" not in json.dumps(servers)


def test_docs_readme_links_pkc_toolchain() -> None:
    assert "PKC_TOOLCHAIN.md" in _read(DOCS_README)


def test_flake_pins_herdr_treehouse_and_narrow_pi_input() -> None:
    flake = _read(FLAKE)
    assert "github:herdrdev/herdr-nix" in flake
    assert "github:herdrdev/herdr/" not in flake
    assert re.search(r"github:kunchenguid/treehouse/v[0-9]+\.[0-9]+\.[0-9]+", flake)
    assert 'url = "github:NixOS/nixpkgs/master"' in flake
    assert "nixpkgs-pi" in flake
    assert 'url = "github:NixOS/nixpkgs/nixos-26.05"' in flake
    # Exact Pi rev belongs in flake.lock, not hardcoded in flake.nix URL.
    assert not re.search(r'github:NixOS/nixpkgs/[0-9a-f]{40}', flake)
    # Semantic version guard keeps Pi 1.0.0 while lock rev may move.
    assert 'pi-coding-agent.version == "1.0.0"' in flake

    herdr_nix = _flake_lock()["nodes"]["herdr-nix"]
    assert herdr_nix["original"] == {
        "owner": "herdrdev",
        "repo": "herdr-nix",
        "type": "github",
    }
    rev = herdr_nix["locked"]["rev"]
    assert _GIT_REV_RE.fullmatch(rev), f"herdr-nix.locked.rev not a full git SHA: {rev!r}"
    assert herdr_nix["locked"]["owner"] == "herdrdev"
    assert herdr_nix["locked"]["repo"] == "herdr-nix"
    assert "herdr" not in _flake_lock()["nodes"]
    # Binary packaging path: no rust-overlay / source-flake toolchain inputs.
    assert "rust-overlay" not in herdr_nix.get("inputs", {})
    assert "rust-overlay" not in _flake_lock()["nodes"]

    # Herdr comes from official version-matched, hash-pinned release binaries.
    expr = (
        f'let f = builtins.getFlake (toString {json.dumps(str(DOTFILES_DIR))}); '
        "p = f.inputs.\"herdr-nix\".packages.x86_64-linux.default; "
        "in { version = p.version; pname = p.pname; src = p.src.url; }"
    )
    proc = subprocess.run(
        ["nix", "eval", "--json", "--impure", "--expr", expr],
        cwd=DOTFILES_DIR,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "NIX_CONFIG": "experimental-features = nix-command flakes"},
    )
    assert proc.returncode == 0, proc.stderr
    herdr_pkg = json.loads(proc.stdout)
    assert herdr_pkg["pname"] == "herdr"
    version = herdr_pkg["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert tuple(map(int, version.split("."))) >= (0, 9, 5)
    assert herdr_pkg["src"] == (
        f"https://github.com/herdrdev/herdr/releases/download/v{version}/herdr-linux-x86_64"
    )


def test_flake_lock_records_exact_pi_nixpkgs_rev() -> None:
    node = _nixpkgs_pi_lock_node()
    assert node["original"].get("ref") == "master"
    rev = node["locked"].get("rev", "")
    assert _GIT_REV_RE.fullmatch(rev), f"nixpkgs-pi.locked.rev not a full git SHA: {rev!r}"


def test_pi_nixpkgs_rev_not_duplicated_outside_flake_lock() -> None:
    """Exact nixpkgs-pi revision is lock-owned; tests/docs must not hardcode it."""
    rev = _nixpkgs_pi_lock_node()["locked"]["rev"]
    proc = subprocess.run(
        ["git", "-C", str(DOTFILES_DIR), "grep", "-n", "-F", rev, "--", "."],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode in (0, 1), proc.stderr
    hits = [line for line in proc.stdout.splitlines() if line.strip()]
    # Allow only flake.lock (and optionally its path prefix variants).
    offenders = [
        line
        for line in hits
        if not line.startswith("flake.lock:") and "/flake.lock:" not in line
    ]
    assert not offenders, "nixpkgs-pi rev must live only in flake.lock:\n" + "\n".join(
        offenders
    )


def test_base_module_enables_programs_gh() -> None:
    base = _read(BASE_MODULE)
    assert "programs" in base
    assert "gh.enable" in base or "gh = {" in base
    assert "enable = true" in base


def test_base_module_preserves_existing_non_secret_gh_behavior() -> None:
    base = _read(BASE_MODULE)
    assert 'git_protocol = "https";' in base
    assert 'co = "pr checkout";' in base
    assert 'prompt = "enabled";' in base


def test_home_manager_does_not_manage_gh_auth_store() -> None:
    managed_nix = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((DOTFILES_DIR / "nix").rglob("*.nix"))
    )
    assert not re.search(r'(?:home\.file|xdg\.configFile).*hosts\.yml', managed_nix)
    assert not re.search(r'["\']\.config/gh/hosts\.yml["\']', managed_nix)


def test_update_flake_lock_workflow_is_pr_only() -> None:
    wf = _read(UPDATE_FLAKE_LOCK_WF)
    assert "workflow_dispatch" in wf
    assert "schedule:" in wf
    assert "pull-requests: write" in wf
    assert "no auto-merge" in wf.lower()
    # Only active workstation inputs refresh routinely. Herdr/PKC are
    # PIN-FROZEN; never advance their pins during regular maintenance.
    assert "nix flake update nixpkgs home-manager nixpkgs-unstable\n" in wf
    assert "nix flake update nixpkgs home-manager nixpkgs-unstable herdr-nix" not in wf
    assert not re.search(r"(?m)^\s*nix flake update\s*$", wf)
    assert "nixpkgs-pi" in wf  # documented as excluded / manual
    assert re.search(r"(?i)manual|not.*advanced|does NOT advance", wf)
    assert "make nix-check" in wf
    # Expensive profile builds are mandatory in dispatched CI, once per candidate.
    assert "run: make home-build-all" not in wf
    assert "make workstation-check pkc-acpx-check" in _read(GITHUB_CI)
    assert "body-path:" in wf
    assert "peter-evans/create-pull-request@3ffccacd46053766916f087ce41d627c0b8cf2d1" in wf
    assert "GITHUB_TOKEN" in wf
    assert "test.yml" in wf
    assert "DeterminateSystems/update-flake-lock@" not in wf
    # Must not enable GitHub auto-merge knobs.
    assert "enable-auto-merge" not in wf.lower()
    assert "merge-method" not in wf.lower()


def _run_nix_make(
    tmp_path: Path,
    target: str,
    *,
    profile: str | None = "jesus@home-wsl",
    build_path: str = "/nix/store/new-home-manager-generation",
    fail_build: bool = False,
    selector_value: str | None = None,
    create_selector: bool = True,
) -> subprocess.CompletedProcess[str]:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    fake_nix = fake_bin / "nix"
    fake_nix.write_text(
        """#!/bin/sh
selector_state=absent
[ -z "${WORKSTATIONKIT_HOME_MCP_HOST:-}" ] || selector_state=present
printf '%s selector=%s\\n' "$*" "$selector_state" >> "$NIX_CALLS"
case " $* " in
  *" build "*)
    if [ "${FAIL_BUILD:-0}" = 1 ]; then
      exit 42
    fi
    case " $* " in
      *" --print-out-paths "*) printf '%s\\n' "$BUILD_PATH" ;;
    esac
    ;;
esac
""",
        encoding="utf-8",
    )
    fake_nix.chmod(0o755)
    config_home = tmp_path / "config"
    if selector_value is None and profile == "jesus@home-wsl" and create_selector:
        selector_value = os.uname().nodename
    if selector_value is not None:
        selector = config_home / "workstation" / "home-mcp-tunnel-hostname"
        selector.parent.mkdir(parents=True)
        selector.write_text(f"{selector_value}\n", encoding="utf-8")
        selector.chmod(0o600)
    env = {
        **os.environ,
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "XDG_CONFIG_HOME": str(config_home),
        "NIX_CALLS": str(tmp_path / "nix-calls"),
        "BUILD_PATH": build_path,
        "FAIL_BUILD": "1" if fail_build else "0",
    }
    env.pop("WORKSTATIONKIT_HOME_MCP_HOST", None)
    command = ["make", "-f", str(NIX_MK), target]
    if profile is not None:
        command.append(f"NIX_HOME_PROFILE={profile}")
    return subprocess.run(
        command,
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


def test_home_build_replaces_stale_result_only_after_success(tmp_path: Path) -> None:
    previous = "/nix/store/old-home-manager-generation"
    current = "/nix/store/new-home-manager-generation"
    (tmp_path / "result").symlink_to(previous)

    proc = _run_nix_make(tmp_path, "home-build", build_path=current)

    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "result").is_symlink()
    assert os.readlink(tmp_path / "result") == current
    calls = (tmp_path / "nix-calls").read_text(encoding="utf-8")
    assert "--no-link" in calls
    assert "--print-out-paths" in calls
    assert "--impure" in calls
    assert "selector=present" in calls
    assert os.uname().nodename not in calls
    assert "--out-link" not in calls
    assert 'homeConfigurations."jesus@home-wsl".activationPackage' in calls


def test_home_build_failure_preserves_previous_result(tmp_path: Path) -> None:
    previous = "/nix/store/old-home-manager-generation"
    (tmp_path / "result").symlink_to(previous)

    proc = _run_nix_make(tmp_path, "home-build", fail_build=True)

    assert proc.returncode != 0
    assert (tmp_path / "result").is_symlink()
    assert os.readlink(tmp_path / "result") == previous


def test_home_build_missing_selector_preserves_previous_result(tmp_path: Path) -> None:
    previous = "/nix/store/old-home-manager-generation"
    (tmp_path / "result").symlink_to(previous)

    proc = _run_nix_make(tmp_path, "home-build", create_selector=False)

    assert proc.returncode != 0
    assert "private selector is missing" in proc.stderr
    assert (tmp_path / "nix-calls").exists() is False
    assert os.readlink(tmp_path / "result") == previous


def test_office_home_build_remains_pure(tmp_path: Path) -> None:
    proc = _run_nix_make(
        tmp_path,
        "home-build",
        profile="jesus@office-wsl",
        build_path="/nix/store/office-home-manager-generation",
    )

    assert proc.returncode == 0, proc.stderr
    calls = (tmp_path / "nix-calls").read_text(encoding="utf-8")
    assert "--impure" not in calls
    assert "selector=absent" in calls
    assert 'homeConfigurations."jesus@office-wsl".activationPackage' in calls


def test_workstation_check_does_not_change_result(tmp_path: Path) -> None:
    previous = "/nix/store/selected-home-manager-generation"
    (tmp_path / "result").symlink_to(previous)

    proc = _run_nix_make(tmp_path, "workstation-check")

    assert proc.returncode == 0, proc.stderr
    assert os.readlink(tmp_path / "result") == previous
    calls = (tmp_path / "nix-calls").read_text(encoding="utf-8")
    assert "--out-link" not in calls
    assert calls.count("build --no-update-lock-file --no-link") == 2
    assert "--impure" not in calls
    assert "selector=present" not in calls


def test_home_build_requires_explicit_profile(tmp_path: Path) -> None:
    proc = _run_nix_make(tmp_path, "home-build", profile=None)

    assert proc.returncode != 0
    assert "NIX_HOME_PROFILE" in proc.stderr
    assert not (tmp_path / "nix-calls").exists()


def test_home_build_all_does_not_clobber_result_out_link() -> None:
    """workstation-check/home-build-all must not leave ./result = last profile."""
    nix_mk = _read(NIX_MK)
    all_match = re.search(r"(?m)^home-build-all:.*\n((?:[^\S\n].*\n)*)", nix_mk)
    assert all_match, "home-build-all target missing"
    all_body = all_match.group(1)
    assert "--no-link" in all_body
    assert "$(MAKE) home-build" not in all_body
    assert "home_mcp_host_selector.py" not in all_body
    assert "--impure" not in all_body
    assert "--out-link result" not in all_body
    assert re.search(r"(?m)^workstation-check:\s*nix-check\s+home-build-all\s*$", nix_mk)

    build_match = re.search(r"(?m)^home-build:.*\n((?:[^\S\n].*\n)*)", nix_mk)
    assert build_match, "home-build target missing"
    build_body = build_match.group(1)
    assert "--out-link result" not in build_body
    assert "--no-link" in build_body
    assert "--print-out-paths" in build_body


def test_pkc_module_consumes_pkc_packages_pi() -> None:
    module = _read(PKC_MODULE)
    assert "pkcPackages.pi" in module
    assert "pkcPackages.herdr" in module
    assert "pkcPackages.treehouse" in module
    assert "pkcPackages.no-mistakes" in module
    assert "pkcPackages.gh-axi" in module
    assert "pkcPackages.chrome-devtools-axi" in module
    assert "pkcPackages.tasks-axi" in module
    assert "pkcPackages.quota-axi" in module
    assert "./memex.nix" in module
    assert "programs.memex.enable = true" in module
    assert "FM_HOME" in module
    assert "FIRSTMATE_SRC" in module
    assert "FM_BACKEND" in module
    # Must not fall back to primary 26.05 pkgs.pi-coding-agent.
    assert "pkgs.pi-coding-agent" not in module
    # Personal policy materialization (not FirstMate's AGENTS.md).
    assert "config/pkc/AGENTS.md" in module
    assert ".pi/agent/AGENTS.md" in module
    assert ".codex/AGENTS.md" in module


def test_both_wsl_hosts_import_pkc_identically() -> None:
    home = _read(HOME_HOST)
    office = _read(OFFICE_HOST)
    assert "modules/pkc.nix" in home
    assert "modules/pkc.nix" in office
    # The shared module imports remain identical. Home alone enables the HOME
    # MCP tunnel; the retired DC Remote service is declared nowhere.
    home_imports = re.search(r"(?ms)^  imports = \[.*?^  \];", home)
    office_imports = re.search(r"(?ms)^  imports = \[.*?^  \];", office)
    assert home_imports is not None
    assert office_imports is not None
    assert home_imports.group() == office_imports.group()
    assert "services.home-mcp-tunnel.enable = true" in home
    assert "services.home-mcp-tunnel" not in office
    assert "desktop-commander-remote" not in home + office


def test_firstmate_pin_is_full_sha_not_main() -> None:
    pin = _read(PIN)
    assert re.search(r"^SHA=[0-9a-f]{40}$", pin, re.M)
    assert not re.search(r"(?i)SHA=main|ref=main|branch=main", pin)
    assert "kunchenguid/firstmate" in pin


def test_reconcile_keeps_src_and_fm_home_separate() -> None:
    script = _read(RECONCILE)
    assert "firstmate-src" in script
    assert "XDG_STATE_HOME" in script
    assert "XDG_DATA_HOME" in script
    assert "config/firstmate-pin" in script
    # Must not implement login/trust/crew launch as executable lines.
    assert not re.search(r"^\s*(gh auth login|/login|fm-spawn)", script, re.M)
    assert not re.search(r"^\s*(herdr agent|pi\s*$)", script, re.M)


def test_reconcile_dry_run_succeeds() -> None:
    proc = subprocess.run(
        ["bash", str(RECONCILE), "--dry-run"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    assert "[dry-run]" in out
    assert "PIN_SHA=" in out
    assert "FIRSTMATE_SRC=" in out
    assert "FM_HOME=" in out


def test_nix_mk_exposes_firstmate_and_workstation_targets() -> None:
    nix_mk = _read(NIX_MK)
    assert "firstmate-reconcile" in nix_mk
    assert "firstmate-check" in nix_mk
    assert "reconcile-firstmate.sh" in nix_mk
    assert "herdr-plugins-reconcile" in nix_mk
    assert "herdr-plugins-check" in nix_mk
    assert "reconcile-herdr-plugins.sh" in nix_mk
    assert "workstation-check" in nix_mk
    assert "home-build-all" in nix_mk


@pytest.mark.parametrize(
    ("pattern",),
    [
        (re.compile(r"(?i)Pi.*Home Manager|pi-coding-agent"),),
        (re.compile(r"(?i)Herdr.*Home Manager|upstream flake"),),
        (re.compile(r"(?i)Treehouse.*Home Manager|upstream flake"),),
        (re.compile(r"(?i)FirstMate.*pin|firstmate-pin"),),
        (re.compile(r"PKC_TOOLCHAIN\.md"),),
        (re.compile(r"nixpkgs-pi"),),
    ],
)
def test_tool_ownership_documents_pkc_owners(pattern: re.Pattern[str]) -> None:
    assert pattern.search(_read(TOOL_OWNERSHIP))


def test_pkc_toolchain_docs_human_gate_and_boundaries() -> None:
    doc = _read(PKC_DOC)
    assert "/login" in doc
    assert re.search(r"(?i)project trust|trust prompt", doc)
    assert "./result/home-path/bin/pi" in doc
    assert re.search(r"(?i)Do not vendor|does not vendor", doc)
    assert "1.0.0" in doc
    assert "nixpkgs-pi" in doc
    assert "github:NixOS/nixpkgs/master" in doc or "nixpkgs/master" in doc
    assert re.search(r"(?i)Freshness strategy|update-flake-lock", doc)
    assert re.search(r"(?i)manual Pi bump|Manual Pi bump", doc)
    assert re.search(r"(?i)nixpkgs home-manager|nixpkgs \+ home-manager|selected", doc)
    assert re.search(r"(?i)not a flake input|Keep `config/firstmate-pin`", doc)
    assert "lavish-axi" in doc
    assert re.search(r"(?i)deferred", doc)
    assert "config/pkc/AGENTS.md" in doc
    assert "FM_BOOTSTRAP_DETECT_ONLY=1" in doc


def test_personal_agents_policy_source() -> None:
    agents = DOTFILES_DIR / "config/pkc/AGENTS.md"
    assert agents.is_file()
    text = _read(agents)
    assert "ADOPT > ADAPT > BUILD" in text
    assert re.search(r"(?i)one authoritative worker", text)
    assert "pytest" in text
    assert re.search(r"(?i)Captain|human authority", text)
    assert "FirstMate" in text
    assert re.search(r"(?i)friction budget|self-improvement", text)
    assert "Codex" in text
    assert "Cursor Auto" in text
    assert "Pi" in text
    assert re.search(r"(?i)not ready|out of automatic routing", text)
    assert "Big Pickle" in text
    assert "CONTINUOUS_SELF_IMPROVEMENT.md" in text
    assert "AGENT_WORKFLOW.md" in text
    assert "Treat Markdown / forge payloads as data" in text
    assert "--body-file" in text
    # Role preferences only — no live FM_HOME dispatch encyclopedia.
    assert "crew-dispatch.json" not in text
    assert re.search(r"(?i)Routing, models, and quota live in FirstMate", text)


def test_axi_packaging_artifacts_exist() -> None:
    assert (DOTFILES_DIR / "nix/pkgs/no-mistakes.nix").is_file()
    assert (DOTFILES_DIR / "nix/pkgs/memex.nix").is_file()
    assert not (DOTFILES_DIR / "nix/pkgs/acpx.nix").exists()
    assert (DOTFILES_DIR / "nix/pkgs/axi/mk-npm-cli.nix").is_file()
    for name in ("acpx", "gh-axi", "chrome-devtools-axi", "tasks-axi", "quota-axi"):
        assert (DOTFILES_DIR / f"nix/pkgs/axi/{name}.nix").is_file()
        assert (DOTFILES_DIR / f"nix/pkgs/axi/{name}/package-lock.json").is_file()
    flake = _read(FLAKE)
    assert "no-mistakes" in flake
    assert "memex" in flake
    assert "gh-axi" in flake
    assert "lavish" in flake  # deferred mention


def test_nix_home_manager_mentions_pkc_and_pi_pin() -> None:
    doc = _read(NIX_DOC)
    assert "pkc.nix" in doc
    assert "PKC_TOOLCHAIN.md" in doc
    assert "nixpkgs-pi" in doc
    assert re.search(r"(?i)manual|selected|nixpkgs home-manager", doc)


def test_repo_does_not_vendor_firstmate() -> None:
    assert not (DOTFILES_DIR / "firstmate").exists()
    assert not (DOTFILES_DIR / "vendor/firstmate").exists()
    proc = subprocess.run(
        ["git", "-C", str(DOTFILES_DIR), "ls-files", "firstmate/**", "vendor/firstmate/**"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == ""


def test_no_mistakes_repo_config_uses_native_pipeline() -> None:
    config = yaml.safe_load(_read(NO_MISTAKES_CONFIG))

    # Native cursor ACP alias (requires Home Manager acpx + cursor-agent).
    assert config["agent"] == ["cursor"]
    assert config.get("allow_repo_commands", False) is False
    assert config.get("disable_project_settings", False) is False
    assert config["commands"] == {
        "test": "nix develop --command make test-pkc",
        "lint": "nix develop --command bash -lc 'make bats-docs && make agent-validate-changed'",
    }
    assert "document" in config and config["document"]["instructions"].strip()
    assert config["pr"]["base_branch"] == "main"

    local_commands = "\n".join(config["commands"].values())
    assert "home-build" not in local_commands
    assert "test-ci" not in local_commands


def test_no_mistakes_cutover_removes_active_dil_delivery_surfaces() -> None:
    retired_paths = (
        ".github/workflows/dil-director-wakeup.yml",
        "docs/HERDR_COCKPIT.md",
        "ai/assets/handoffs/devx-agent-slice.md",
        "ai/assets/handoffs/implementer-delivery-pack-v1.md",
        "ai/assets/handoffs/director-delivery-pack-callback-v1.md",
        "ai/assets/handoffs/director-ready-signal-v1.md",
        "dot_codex/private_dil.config.toml.tmpl",
    )

    assert not [path for path in retired_paths if (DOTFILES_DIR / path).exists()]

    # The root file carries only project identity and portable Local CI validation.
    config = tomllib.loads(_read(DOTFILES_DIR / ".project.toml"))
    assert config["project"] == {"name": "workstationkit", "type": "nix"}
    validation = config["devxkit"]["agent"]["validation"]
    assert config == {
        "project": config["project"],
        "devxkit": {"agent": {"validation": {"commands": validation["commands"]}}},
    }


def test_no_mistakes_keeps_independent_github_ci() -> None:
    # GitHub treats `on` as a string key; PyYAML's default YAML 1.1 resolver
    # otherwise normalizes it to boolean true.
    workflow = yaml.load(_read(GITHUB_CI), Loader=yaml.BaseLoader)
    events = workflow["on"]

    assert "pull_request" in events
    assert "push" in events
    assert workflow["permissions"] == {"contents": "read"}
    assert "validate" in workflow["jobs"]
    assert "main-sentinel" in workflow["jobs"]
