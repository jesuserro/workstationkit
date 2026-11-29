#!/usr/bin/env python3
"""Deterministic Memex + herdr-reviewr pin/manifest contracts.

Frozen default-off registry contract (issue #5): both pinned plugins stay
registered at their pinned SHAs but DISABLED in the Herdr 0.9.5 registry.
Reconciliation is fail-closed: missing/off-pin/ambiguous entries or a failed
registry read abort with zero mutations; the script never installs, fetches,
links or updates. No Home Manager activation, no live Herdr mutation, no
private transcript reads. Stub herdr on PATH for check/policy fixture coverage.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

DOTFILES_DIR = Path(__file__).resolve().parents[2]
PIN = DOTFILES_DIR / "config/herdr-plugins-pin"
MEMEX_PKG = DOTFILES_DIR / "nix/pkgs/memex.nix"
MEMEX_MODULE = DOTFILES_DIR / "nix/modules/memex.nix"
PKC_MODULE = DOTFILES_DIR / "nix/modules/pkc.nix"
FLAKE = DOTFILES_DIR / "flake.nix"
NIX_MK = DOTFILES_DIR / "nix.mk"
RECONCILE = DOTFILES_DIR / "scripts/reconcile-herdr-plugins.sh"
PKC_DOC = DOTFILES_DIR / "docs/PKC_TOOLCHAIN.md"
TOOL_OWNERSHIP = DOTFILES_DIR / "docs/TOOL_OWNERSHIP.md"

_GIT_REV_RE = re.compile(r"^[0-9a-f]{40}$")
_PIN_KV_RE = re.compile(r"^([A-Z_]+)=(.+)$", re.M)

MEMEX_SHA = "a205ca710c21a9d62419fa4ad33d7cb00237a30f"
REVIEWR_SHA = "1760576166ac0e76e80a70ed76a31cae3f75a6a3"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _pin_map() -> dict[str, str]:
    text = _read(PIN)
    return {m.group(1): m.group(2).strip() for m in _PIN_KV_RE.finditer(text)}


def _run_reconcile(
    *args: str,
    env: dict[str, str] | None = None,
    path_prefix: str | None = None,
) -> subprocess.CompletedProcess[str]:
    run_env = {**os.environ, **(env or {})}
    if path_prefix is not None:
        run_env["PATH"] = path_prefix
    return subprocess.run(
        ["bash", str(RECONCILE), *args],
        check=False,
        capture_output=True,
        text=True,
        env=run_env,
        cwd=str(DOTFILES_DIR),
    )


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _install_herdr_stub(
    bin_dir: Path,
    *,
    list_text: str,
    config_root: Path,
    disable_fail: bool = False,
    list_fail: bool = False,
) -> Path:
    """Herdr 0.9.5 registry stub.

    Models the verified offline/server-mediated split: list/config-dir are
    offline registry reads; disable is server-mediated (and can be made to
    fail like server_not_running); a failing list models an unreadable
    registry. The install handler only records calls: frozen reconcile must
    never invoke it, and the calls file makes any regression visible.
    disable flips only the enabled token on the matching list line.
    Returns the calls file recording `install <repo>` / `disable <id>` lines.
    """
    list_file = bin_dir / "plugin-list.txt"
    list_file.write_text(list_text, encoding="utf-8")
    calls_file = bin_dir / "herdr-calls.txt"
    calls_file.write_text("", encoding="utf-8")
    fail_flag = "set" if disable_fail else ""
    list_fail_flag = "set" if list_fail else ""
    stub = textwrap.dedent(
        f"""\
        #!/usr/bin/env bash
        set -euo pipefail
        calls="{calls_file}"
        if [[ -n "{list_fail_flag}" && "${{1:-}}" == "plugin" && "${{2:-}}" == "list" ]]; then
          echo 'stub-herdr: registry read failed' >&2
          exit 1
        fi
        if [[ "${{1:-}}" == "plugin" && "${{2:-}}" == "list" ]]; then
          cat {list_file}
          exit 0
        fi
        if [[ "${{1:-}}" == "plugin" && "${{2:-}}" == "config-dir" ]]; then
          id="${{3:?}}"
          dir="{config_root}/$id"
          mkdir -p "$dir"
          printf '%s\\n' "$dir"
          exit 0
        fi
        if [[ "${{1:-}}" == "plugin" && "${{2:-}}" == "disable" ]]; then
          id="${{3:?}}"
          printf 'disable %s\\n' "$id" >> "$calls"
          if [[ -n "{fail_flag}" ]]; then
            echo '{{"id":"cli:plugin","error":{{"code":"server_not_running","message":"stub: no herdr server is running"}}}}'
            exit 1
          fi
          sed -i "s/\\(${{id//./\\\\.}}.* \\)enabled\\( .*\\)/\\1disabled\\2/" {list_file}
          exit 0
        fi
        if [[ "${{1:-}}" == "plugin" && "${{2:-}}" == "install" ]]; then
          printf 'install-called-anyway %s\\n' "$*" >> "$calls"
          exit 0
        fi
        if [[ "${{1:-}}" == "plugin" && "${{2:-}}" == "action" ]]; then
          exit 0
        fi
        echo "stub-herdr: unhandled: $*" >&2
        exit 90
        """
    )
    _write_executable(bin_dir / "herdr", stub)
    return calls_file


def _conforming_list() -> str:
    return textwrap.dedent(
        f"""\
        2 plugins installed:
        - nicosuave.memex (memex) disabled [github:nicosuave/memex@{MEMEX_SHA}]
          config: /tmp/ignored/nicosuave.memex
        - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
          config: /tmp/ignored/persiyanov.reviewr
        """
    )


def test_herdr_plugins_pin_file_shape() -> None:
    pins = _pin_map()
    for key in (
        "MEMEX_REPO",
        "MEMEX_SHA",
        "MEMEX_VERSION",
        "MEMEX_PLUGIN_ID",
        "REVIEWR_REPO",
        "REVIEWR_SHA",
        "REVIEWR_VERSION",
        "REVIEWR_PLUGIN_ID",
    ):
        assert key in pins, key
    assert pins["MEMEX_REPO"] == "nicosuave/memex"
    assert pins["REVIEWR_REPO"] == "persiyanov/herdr-reviewr"
    assert pins["MEMEX_PLUGIN_ID"] == "nicosuave.memex"
    assert pins["REVIEWR_PLUGIN_ID"] == "persiyanov.reviewr"
    assert pins["MEMEX_VERSION"] == "0.31.1"
    assert pins["REVIEWR_VERSION"] == "0.49.0"
    assert pins["MEMEX_SHA"] == MEMEX_SHA
    assert pins["REVIEWR_SHA"] == REVIEWR_SHA
    assert _GIT_REV_RE.fullmatch(pins["MEMEX_SHA"])
    assert _GIT_REV_RE.fullmatch(pins["REVIEWR_SHA"])
    assert not re.search(r"(?i)SHA=main|ref=main", _read(PIN))


def test_memex_package_pins_release_binary_not_curl_sh() -> None:
    pkg = _read(MEMEX_PKG)
    assert 'version = "0.31.1"' in pkg
    assert "memex-${version}-linux-x86_64.tar.gz" in pkg
    assert "sha256-a4FP113vINvc6oRa7hn2O7HTZYHabk9xoxTSqah+d+0=" in pkg
    assert "fetchurl" in pkg
    assert "setup.sh" not in pkg
    assert "curl | sh" not in pkg
    assert "inputs.rust-overlay" not in pkg
    assert "rustPlatform" not in pkg
    assert "cargo" not in pkg.lower()


def test_memex_module_keeps_v126_safety_defaults() -> None:
    module = _read(MEMEX_MODULE)
    assert "daemon.enable" in module
    assert "default = false" in module
    assert "embeddings = false" in module
    assert "include_reasoning = false" in module
    assert "token_usage = false" in module
    assert "auto_index_on_search = false" in module
    assert "!cfg.daemon.enable" in module
    assert "index_service_mcp" in module
    assert "pkcPackages.memex" in module


def test_pkc_imports_memex_and_enables_it() -> None:
    pkc = _read(PKC_MODULE)
    assert "./memex.nix" in pkc
    assert "programs.memex.enable = true" in pkc
    flake = _read(FLAKE)
    assert "nix/pkgs/memex.nix" in flake
    assert "memex =" in flake


def test_reconcile_script_policy_and_safety() -> None:
    script = _read(RECONCILE)
    assert RECONCILE.stat().st_mode & 0o111
    assert "config/herdr-plugins-pin" in script
    assert "herdr plugin disable" in script
    assert "require_registered_state" in script
    assert "frozen default-off" in script
    assert "upsert_root_toml_key" in script
    assert "index_on_startup" in script
    assert "auto_open" in script
    assert "curl | sh" not in script
    assert "Does not modify FM_HOME" in script
    assert "server stop" not in script
    assert "session delete" not in script
    assert "live-handoff" not in script
    assert not re.search(r"^\s*(memex skill install|memex daemon enable)", script, re.M)
    # No registration machinery of any kind: missing/off-pin entries fail
    # closed, and enabling stays a manual operator decision.
    assert "plugin install" not in script
    assert "plugin link" not in script
    assert "plugin update" not in script
    assert "plugin enable" not in script


def test_nix_mk_exposes_herdr_plugin_targets() -> None:
    nix_mk = _read(NIX_MK)
    assert "herdr-plugins-reconcile" in nix_mk
    assert "herdr-plugins-check" in nix_mk
    assert "reconcile-herdr-plugins.sh" in nix_mk


def test_ops_and_toolchain_docs_cover_342() -> None:
    pkc = _read(PKC_DOC)
    assert "Memex" in pkc
    assert "herdr-plugins-pin" in pkc
    assert "0.31.1" in pkc
    ownership = _read(TOOL_OWNERSHIP)
    assert re.search(r"(?i)Memex", ownership)
    assert "herdr-plugins-pin" in ownership


def test_docs_cover_frozen_default_off_contract() -> None:
    def _flat(text: str) -> str:
        return re.sub(r"\s+", " ", text)

    pkc = _flat(_read(PKC_DOC))
    assert "default-off" in pkc
    assert "disabled" in pkc
    assert "fail-closed" in pkc
    assert "never installs, fetches, links or updates" in pkc
    assert "runbooks/herdr-frozen-plugins.md" in pkc
    ownership = _read(TOOL_OWNERSHIP)
    assert "disabled" in ownership
    assert "runbooks/herdr-frozen-plugins.md" in ownership
    runbook = _flat(_read(DOTFILES_DIR / "docs/runbooks/herdr-frozen-plugins.md"))
    # Supported operator freeze steps and the manual reversibility note.
    assert "herdr plugin disable nicosuave.memex" in runbook
    assert "herdr plugin disable persiyanov.reviewr" in runbook
    assert "herdr plugin enable <id>" in runbook
    # Fail-closed invariant: no automatic registration of any kind.
    assert "never installs, fetches, links or updates" in runbook
    assert "zero mutations" in runbook
    # Evidence anchors: pinned SHAs and the 0.9.5 registry isolation caveat.
    assert MEMEX_SHA in runbook
    assert REVIEWR_SHA in runbook
    assert "HERDR_HOME" in runbook
    assert "server_not_running" in runbook
    # The operator-owned live transition is recorded, not an agent action.
    assert "one-time offline two-flag registry migration" in runbook


def test_reconcile_dry_run_succeeds_without_herdr_on_path() -> None:
    """CI runners may lack herdr; --dry-run must not require it."""
    proc = _run_reconcile("--dry-run", path_prefix="/usr/bin:/bin")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    out = proc.stdout
    assert "[dry-run]" in out
    assert "HERDR=missing" in out
    assert MEMEX_SHA in out
    assert REVIEWR_SHA in out
    assert "nicosuave.memex" in out
    assert "persiyanov.reviewr" in out
    assert "fail closed" in out
    assert "herdr plugin disable nicosuave.memex" in out
    assert "herdr plugin disable persiyanov.reviewr" in out
    # No registration machinery in the intended actions.
    assert "plugin install" not in out
    assert "ERROR: herdr not on PATH" not in proc.stderr
    assert "ERROR: herdr not on PATH" not in out


def test_reconcile_dry_run_succeeds() -> None:
    proc = _run_reconcile("--dry-run")
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    assert "[dry-run]" in out
    assert "herdr plugin disable nicosuave.memex" in out
    assert "herdr plugin disable persiyanov.reviewr" in out
    assert "fail closed" in out
    assert "plugin install" not in out


def test_check_accepts_conforming_frozen_disabled_state(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    memex_cfg = config_root / "nicosuave.memex"
    reviewr_cfg = config_root / "persiyanov.reviewr"
    memex_cfg.mkdir(parents=True)
    reviewr_cfg.mkdir(parents=True)
    (memex_cfg / "config.toml").write_text(
        "index_on_startup = false\ntheme = \"keep\"\n", encoding="utf-8"
    )
    (reviewr_cfg / "config.toml").write_text(
        "auto_open = false\nreview_prefix = \"keep\"\n", encoding="utf-8"
    )
    _install_herdr_stub(bin_dir, list_text=_conforming_list(), config_root=config_root)
    proc = _run_reconcile("--check", path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert f"github:nicosuave/memex@{MEMEX_SHA}" in proc.stdout
    assert f"github:persiyanov/herdr-reviewr@{REVIEWR_SHA}" in proc.stdout


@pytest.mark.parametrize(
    ("list_text", "memex_toml", "reviewr_toml", "needle"),
    [
        # Frozen plugin re-enabled: policy violation with the supported CLI fix.
        (
            textwrap.dedent(
                f"""\
                - nicosuave.memex (memex) enabled [github:nicosuave/memex@{MEMEX_SHA}]
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "index_on_startup = false\n",
            "auto_open = false\n",
            "is enabled",
        ),
        (
            textwrap.dedent(
                f"""\
                - nicosuave.memex (memex) disabled [github:nicosuave/memex@{MEMEX_SHA}]
                - persiyanov.reviewr (reviewr) enabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "index_on_startup = false\n",
            "auto_open = false\n",
            "is enabled",
        ),
        (
            textwrap.dedent(
                f"""\
                - nicosuave.memex (memex) disabled [github:nicosuave/memex@{'a' * 40}]
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "index_on_startup = false\n",
            "auto_open = false\n",
            "pin mismatch",
        ),
        (
            _conforming_list(),
            "index_on_startup = true\n",
            "auto_open = false\n",
            "root policy index_on_startup",
        ),
        (
            _conforming_list(),
            "index_on_startup = false\n",
            "auto_open = true\n",
            "root policy auto_open",
        ),
        (
            textwrap.dedent(
                f"""\
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "index_on_startup = false\n",
            "auto_open = false\n",
            "missing from herdr plugin list",
        ),
    ],
)
def test_check_rejects_nonconforming_state(
    tmp_path: Path,
    list_text: str,
    memex_toml: str,
    reviewr_toml: str,
    needle: str,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    (config_root / "nicosuave.memex").mkdir(parents=True)
    (config_root / "persiyanov.reviewr").mkdir(parents=True)
    (config_root / "nicosuave.memex" / "config.toml").write_text(
        memex_toml, encoding="utf-8"
    )
    (config_root / "persiyanov.reviewr" / "config.toml").write_text(
        reviewr_toml, encoding="utf-8"
    )
    _install_herdr_stub(bin_dir, list_text=list_text, config_root=config_root)
    before = {
        p: p.read_text(encoding="utf-8") if p.is_file() else None
        for p in config_root.rglob("*")
    }
    proc = _run_reconcile("--check", path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode != 0
    combined = proc.stdout + proc.stderr
    assert needle.lower() in combined.lower()
    # --check must not write.
    after = {
        p: p.read_text(encoding="utf-8") if p.is_file() else None
        for p in config_root.rglob("*")
    }
    assert after == before


def test_policy_upsert_keeps_sectioned_unrelated_settings(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    reviewr = config_root / "persiyanov.reviewr"
    memex = config_root / "nicosuave.memex"
    reviewr.mkdir(parents=True)
    memex.mkdir(parents=True)
    (memex / "config.toml").write_text("index_on_startup = false\n", encoding="utf-8")
    (reviewr / "config.toml").write_text(
        textwrap.dedent(
            """\
            theme = "nord"
            review_prefix = "keep-me"

            [keybindings]
            comment = ["c"]
            auto_open = true

            [other]
            x = 1
            """
        ),
        encoding="utf-8",
    )
    _install_herdr_stub(bin_dir, list_text=_conforming_list(), config_root=config_root)
    proc = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    text = (reviewr / "config.toml").read_text(encoding="utf-8")
    # Root policy present before first section.
    root, _, rest = text.partition("[")
    assert re.search(r"(?m)^auto_open = false\s*$", root)
    assert "theme = \"nord\"" in root
    assert "review_prefix = \"keep-me\"" in root
    # Section content preserved; wrong-section auto_open removed.
    assert "[keybindings]" in text
    assert 'comment = ["c"]' in text
    assert "[other]" in text
    assert "x = 1" in text
    assert not re.search(r"(?m)^auto_open\s*=", rest)
    # Already-frozen entries are left alone: no re-registration, no freeze call.
    calls = (bin_dir / "herdr-calls.txt").read_text(encoding="utf-8")
    assert calls == ""
    # Idempotent second reconcile.
    proc2 = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc2.returncode == 0, proc2.stderr + proc2.stdout
    assert (reviewr / "config.toml").read_text(encoding="utf-8") == text
    assert (bin_dir / "herdr-calls.txt").read_text(encoding="utf-8") == calls


def _enabled_list() -> str:
    return textwrap.dedent(
        f"""\
        - nicosuave.memex (memex) enabled [github:nicosuave/memex@{MEMEX_SHA}]
        - persiyanov.reviewr (reviewr) enabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
        """
    )


def _seed_policy_configs(config_root: Path) -> None:
    for plugin_id, key in (
        ("nicosuave.memex", "index_on_startup"),
        ("persiyanov.reviewr", "auto_open"),
    ):
        cfg = config_root / plugin_id
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "config.toml").write_text(f"{key} = false\n", encoding="utf-8")


def test_reconcile_freezes_enabled_entries_without_reinstall(tmp_path: Path) -> None:
    """Enabled-at-pin entries are frozen via disable, never re-registered."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    _seed_policy_configs(config_root)
    calls = _install_herdr_stub(bin_dir, list_text=_enabled_list(), config_root=config_root)
    proc = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    calls_text = calls.read_text(encoding="utf-8")
    assert "install" not in calls_text
    assert "disable nicosuave.memex" in calls_text
    assert "disable persiyanov.reviewr" in calls_text
    # Post-reconcile registry shows both disabled at the pinned SHAs.
    final_list = (bin_dir / "plugin-list.txt").read_text(encoding="utf-8")
    assert f"- nicosuave.memex (memex) disabled [github:nicosuave/memex@{MEMEX_SHA}]" in final_list
    assert (
        f"- persiyanov.reviewr (reviewr) disabled "
        f"[github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]" in final_list
    )
    assert "OK: herdr plugins reconciled" in proc.stdout


def test_reconcile_freezes_only_enabled_and_preserves_unrelated(tmp_path: Path) -> None:
    """A disabled entry and an unrelated third entry are never touched."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    _seed_policy_configs(config_root)
    list_text = textwrap.dedent(
        f"""\
        - some.other.plugin (other) enabled [local:/opt/other]
        - nicosuave.memex (memex) enabled [github:nicosuave/memex@{MEMEX_SHA}]
        - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
        """
    )
    calls = _install_herdr_stub(bin_dir, list_text=list_text, config_root=config_root)
    proc = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    calls_text = calls.read_text(encoding="utf-8")
    assert "disable nicosuave.memex" in calls_text
    assert "disable persiyanov.reviewr" not in calls_text
    assert "install" not in calls_text
    final_list = (bin_dir / "plugin-list.txt").read_text(encoding="utf-8")
    # Unrelated entry and already-frozen entry preserved verbatim.
    assert "- some.other.plugin (other) enabled [local:/opt/other]" in final_list
    assert (
        f"- persiyanov.reviewr (reviewr) disabled "
        f"[github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]" in final_list
    )


def _snapshot_tree(root: Path) -> dict[str, str | None]:
    return {
        str(p.relative_to(root)): (p.read_text(encoding="utf-8") if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


@pytest.mark.parametrize(
    ("list_text", "needle"),
    [
        # Missing registration: no fetch, no install, no writes.
        (
            textwrap.dedent(
                f"""\
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "is not registered",
        ),
        # Off-pin registration: fail closed before any write.
        (
            textwrap.dedent(
                f"""\
                - nicosuave.memex (memex) enabled [github:nicosuave/memex@{'a' * 40}]
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "not at the pinned SHA",
        ),
        # Duplicate exact IDs are ambiguous, even if both pins match.
        (
            _conforming_list()
            + f"\n- nicosuave.memex (duplicate) enabled [github:nicosuave/memex@{MEMEX_SHA}]\n",
            "ambiguous registry state",
        ),
        # A similarly named unrelated plugin is not the pinned registration.
        (
            textwrap.dedent(
                f"""\
                - other.nicosuave.memex (other) disabled [github:nicosuave/memex@{MEMEX_SHA}]
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "is not registered",
        ),
        # Ambiguous state token: fail closed before any write.
        (
            textwrap.dedent(
                f"""\
                - nicosuave.memex (memex) [github:nicosuave/memex@{MEMEX_SHA}]
                - persiyanov.reviewr (reviewr) disabled [github:persiyanov/herdr-reviewr@{REVIEWR_SHA}]
                """
            ),
            "ambiguous registry state",
        ),
    ],
)
def test_reconcile_fails_closed_without_writes(
    tmp_path: Path, list_text: str, needle: str
) -> None:
    """Missing/off-pin/ambiguous registrations abort before any write:
    no disable, no install, no policy upserts, registry list unchanged."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    _seed_policy_configs(config_root)
    before_configs = _snapshot_tree(config_root)
    calls = _install_herdr_stub(bin_dir, list_text=list_text, config_root=config_root)
    before_list = (bin_dir / "plugin-list.txt").read_text(encoding="utf-8")
    proc = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode != 0, proc.stdout + proc.stderr
    combined = proc.stdout + proc.stderr
    assert needle in combined
    assert "refusing to reconcile" in combined
    assert "OK: herdr plugins reconciled" not in combined
    # Zero mutations: no freeze or install calls, configs and list untouched.
    assert calls.read_text(encoding="utf-8") == ""
    assert _snapshot_tree(config_root) == before_configs
    assert (bin_dir / "plugin-list.txt").read_text(encoding="utf-8") == before_list


def test_reconcile_fails_closed_on_failed_registry_read(tmp_path: Path) -> None:
    """A failed `herdr plugin list` aborts before any write."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    _seed_policy_configs(config_root)
    before_configs = _snapshot_tree(config_root)
    calls = _install_herdr_stub(
        bin_dir,
        list_text=_conforming_list(),
        config_root=config_root,
        list_fail=True,
    )
    before_list = (bin_dir / "plugin-list.txt").read_text(encoding="utf-8")
    proc = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode != 0, proc.stdout + proc.stderr
    combined = proc.stdout + proc.stderr
    assert "herdr plugin list failed" in combined
    assert "refusing to reconcile without a readable registry" in combined
    assert "OK: herdr plugins reconciled" not in combined
    assert calls.read_text(encoding="utf-8") == ""
    assert _snapshot_tree(config_root) == before_configs
    assert (bin_dir / "plugin-list.txt").read_text(encoding="utf-8") == before_list


def test_check_fails_closed_on_failed_registry_read(tmp_path: Path) -> None:
    """--check reports the unreadable registry instead of fake missing entries."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    calls = _install_herdr_stub(
        bin_dir,
        list_text=_conforming_list(),
        config_root=config_root,
        list_fail=True,
    )
    proc = _run_reconcile("--check", path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode != 0, proc.stdout + proc.stderr
    combined = proc.stdout + proc.stderr
    assert "herdr plugin list failed" in combined
    assert "cannot verify the registry" in combined
    assert "missing from herdr plugin list" not in combined
    assert calls.read_text(encoding="utf-8") == ""


def test_reconcile_fails_closed_when_disable_needs_server(tmp_path: Path) -> None:
    """server_not_running on freeze: nonzero exit, actionable guidance, no
    policy writes, and no false OK line."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    config_root = tmp_path / "configs"
    _seed_policy_configs(config_root)
    before = {
        p: p.read_text(encoding="utf-8") for p in config_root.rglob("config.toml")
    }
    calls = _install_herdr_stub(
        bin_dir,
        list_text=_enabled_list(),
        config_root=config_root,
        disable_fail=True,
    )
    proc = _run_reconcile(path_prefix=f"{bin_dir}:/usr/bin:/bin")
    assert proc.returncode != 0
    combined = proc.stdout + proc.stderr
    assert "ERROR: herdr plugin disable nicosuave.memex failed" in combined
    assert "running server" in combined
    assert "herdr plugin disable nicosuave.memex" in combined
    assert "OK: herdr plugins reconciled" not in combined
    # Fail-closed ordering: freeze precedes policy writes, configs untouched.
    after = {
        p: p.read_text(encoding="utf-8") for p in config_root.rglob("config.toml")
    }
    assert after == before
    calls_text = calls.read_text(encoding="utf-8")
    assert "disable nicosuave.memex" in calls_text
    assert "install" not in calls_text


def test_memex_package_evaluates_and_matches_version() -> None:
    expr = (
        f"let pkgs = import <nixpkgs> {{ }}; "
        f'p = pkgs.callPackage {json.dumps(str(MEMEX_PKG))} {{ }}; '
        "in { version = p.version; pname = p.pname; }"
    )
    flake_expr = (
        f"let f = builtins.getFlake (toString {json.dumps(str(DOTFILES_DIR))}); "
        "p = f.inputs.nixpkgs.legacyPackages.x86_64-linux.callPackage "
        f"{json.dumps(str(MEMEX_PKG))} {{ }}; "
        "in { version = p.version; pname = p.pname; }"
    )
    proc = subprocess.run(
        ["nix", "eval", "--json", "--impure", "--expr", flake_expr],
        cwd=DOTFILES_DIR,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "NIX_CONFIG": "experimental-features = nix-command flakes"},
    )
    assert proc.returncode == 0, proc.stderr or expr
    data = json.loads(proc.stdout)
    assert data["pname"] == "memex"
    assert data["version"] == "0.31.1"


@pytest.mark.parametrize(
    "forbidden",
    [
        "curl -fsSL",
        "curl|sh",
        "memex daemon enable",
        "skill install",
        "plugin install",
        "plugin link",
        "plugin update",
        "plugin enable",
    ],
)
def test_reconcile_forbids_surprise_install_paths(forbidden: str) -> None:
    script = _read(RECONCILE).lower().replace(" ", "")
    needle = forbidden.lower().replace(" ", "")
    assert needle not in script
