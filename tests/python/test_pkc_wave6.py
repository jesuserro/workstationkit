#!/usr/bin/env python3
"""PKC Wave 6 ownership and reproducibility contracts (previous review)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
HOME_PROFILE = 'homeConfigurations."jesus@home-wsl".config'
OFFICE_PROFILE = 'homeConfigurations."jesus@office-wsl".config'


def _run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        env=env or {**os.environ, "NIX_CONFIG": "experimental-features = nix-command flakes"},
    )


def _nix_eval(attribute: str, apply: str | None = None) -> object:
    command = [
        "nix",
        "eval",
        "--json",
        "--no-update-lock-file",
        f".#{attribute}",
    ]
    if apply:
        command.extend(["--apply", apply])
    result = _run(*command)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _tracked_files() -> set[str]:
    result = _run("git", "ls-files")
    assert result.returncode == 0, result.stderr
    return set(result.stdout.splitlines())


def _workflow_steps(job: dict) -> list[dict]:
    return [step for step in job.get("steps", []) if isinstance(step, dict)]


def test_retired_layers_are_absent_from_the_tracked_workstation() -> None:
    tracked = _tracked_files()
    forbidden_exact = {
        ".chezmoi.toml",
        ".chezmoiignore",
        "STRUCTURE.md",
        "mise.toml",
        "mise.lock",
        "devx.mk",
        "bin/dotfiles-apply",
        "bin/dotfiles-update",
        "scripts/treegen.sh",
        "scripts/install-chezmoi.sh",
        "scripts/install-mise.sh",
        "scripts/mise-install.sh",
        "scripts/mise-check.sh",
        "scripts/install-devx.sh",
        "config/devx-pin",
        "scripts/generate-commands.sh",
        "scripts/validate-commands-structure.sh",
        "ai/assets/commands/registry.yaml",
        "ai/assets/skills/README.md",
        ".githooks/pre-commit",
    }
    forbidden_prefixes = (
        ".chezmoiscripts/",
        ".agent/context/",
        "dot_cursor/",
        "dot_codex/",
        "dot_local/",
        "ai/adapters/",
        "ai/assets/skills/",
    )
    assert not (tracked & forbidden_exact)
    assert not any(path.startswith(forbidden_prefixes) for path in tracked)


@pytest.mark.parametrize(
    "target",
    [
        "install-chezmoi",
        "install-mise",
        "mise-install",
        "mise-check",
        "install-devx",
        "devx-check",
        "chezmoi-drift-report",
        "update",
    ],
)
def test_retired_public_make_targets_do_not_exist(target: str) -> None:
    result = _run("make", "-n", target)
    assert result.returncode != 0


def test_ci_uses_the_locked_nix_validation_environment() -> None:
    workflow = yaml.load(
        (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    for job_name in ("validate", "main-sentinel"):
        steps = _workflow_steps(workflow["jobs"][job_name])
        uses = [step.get("uses", "") for step in steps]
        runs = [step.get("run", "") for step in steps]
        assert any(
            isinstance(item, str)
            and item.startswith("DeterminateSystems/determinate-nix-action@")
            for item in uses
        )
        assert not any(isinstance(item, str) and "mise-action" in item for item in uses)
        assert any(
            isinstance(item, str) and item.lstrip().startswith("nix develop --command")
            for item in runs
        )

    nix_job = workflow["jobs"]["nix-validate"]
    assert nix_job["if"] == "github.event_name == 'pull_request' || github.event_name == 'workflow_dispatch' || github.event_name == 'push'"
    assert nix_job["timeout-minutes"] == "30"
    nix_steps = _workflow_steps(nix_job)
    nix_runs = "\n".join(
        step["run"]
        for step in nix_steps
        if isinstance(step.get("run"), str)
    )
    assert "github/workflows/" in nix_runs
    assert "make workstation-check pkc-acpx-check" in nix_runs
    assert "df -h /" in nix_runs
    assert "Free runner disk space" in [
        step.get("name", "") for step in nix_steps
    ]

    # Rejected previous review experiment: GHA Magic Nix Cache must not ship.
    uses = [step.get("uses", "") for step in nix_steps]
    assert not any(
        isinstance(item, str) and "flakehub-cache-action" in item for item in uses
    )
    assert "use-gha-cache" not in json.dumps(nix_steps)

    cache_doc = (ROOT / "docs/NIX_CI_CACHE.md").read_text(encoding="utf-8")
    assert "herdrdev/herdr-nix" in cache_doc
    assert "flake.lock" in cache_doc
    assert "throttled Magic Nix Cache" in cache_doc
    assert "flakehub-cache-action@v3.23.1" in cache_doc
    assert "rejected" in cache_doc.lower()
    assert "no private run history" in cache_doc
    assert "Cachix hit" in cache_doc


def test_sops_nix_is_part_of_the_shared_lock() -> None:
    lock = json.loads((ROOT / "flake.lock").read_text())
    assert "sops-nix" in lock["nodes"]
    root_inputs = lock["nodes"]["root"]["inputs"]
    assert root_inputs["sops-nix"] == "sops-nix"


def test_home_and_office_have_the_same_packages_and_managed_files() -> None:
    package_names = "ps: map (p: p.pname or p.name) ps"
    file_names = "files: builtins.attrNames files"
    home_packages = _nix_eval(f"{HOME_PROFILE}.home.packages", package_names)
    office_packages = _nix_eval(f"{OFFICE_PROFILE}.home.packages", package_names)
    assert home_packages == office_packages

    home_files = _nix_eval(f"{HOME_PROFILE}.home.file", file_names)
    office_files = _nix_eval(f"{OFFICE_PROFILE}.home.file", file_names)
    # home-wsl adds only the HOME MCP tunnel service + wanted-by link, the
    # managed `cursor` wrapper, and the non-forced DevX inventory
    # (v1.0.75; the private historical record).
    # Shared files and packages must still match.
    assert set(office_files).issubset(home_files)
    home_only = set(home_files) - set(office_files)
    assert len(home_only) == 4
    assert {Path(p).name for p in home_only} == {
        "home-mcp-tunnel.service",
        "cursor",
        "repos.toml",
    }
    for required in (
        ".cursor/mcp.json",
        ".codex/config.declarative.toml",
        ".config/opencode/opencode.json",
        ".local/bin/mcp-filesystem-launcher",
        ".local/bin/mcp-grafana-launcher",
        ".local/bin/mcp-python-launcher",
        ".local/bin/playwright-docker",
        ".local/bin/github-identity-check",
        ".local/bin/pkc-cursor-worktree",
        ".local/bin/pkc-firstmate-visible",
        ".local/bin/pkc-firstmate-note",
        ".local/bin/pkc-firstmate-health",
        ".local/bin/pkc-firstmate-delivery",
        ".pi/agent/AGENTS.md",
        ".codex/AGENTS.md",
        ".memex/config.toml",
    ):
        assert any(
            path == required or path.startswith(f"{required}/") for path in home_files
        ), required

    for retired in (
        ".claude/skills",
        ".cursor/skills-cursor",
        ".codex/skills",
        ".config/opencode/skills",
        ".config/opencode/AGENTS.md",
        ".config/opencode/commands/sos.md",
        ".cursor/commands/sos.md",
        ".codex/prompts/sos.md",
    ):
        assert not any(
            path == retired or path.startswith(f"{retired}/") for path in home_files
        ), retired


def test_nix_owns_essential_pkc_and_validation_tools() -> None:
    package_names = set(
        _nix_eval(
            f"{HOME_PROFILE}.home.packages", "ps: map (p: p.pname or p.name) ps"
        )
    )
    required = {
        "actionlint",
        "age",
        "bats",
        "codex",
        "gitleaks",
        "nodejs",
        "opencode",
        "osv-scanner",
        "sops",
        "uv",
    }
    assert required <= package_names


def test_login_shell_python_includes_pyyaml() -> None:
    out_path = _nix_eval(
        f"{HOME_PROFILE}.home.packages",
        """ps:
          let
            matches = builtins.filter (p:
              let n = p.pname or p.name;
              in builtins.match "python3.*" n != null
            ) ps;
          in (builtins.head matches).outPath
        """,
    )
    realize = _run(
        "nix",
        "build",
        "--no-link",
        "--no-update-lock-file",
        "--print-out-paths",
        out_path,
    )
    assert realize.returncode == 0, realize.stderr
    result = _run(f"{out_path}/bin/python3", "-c", "import yaml; print(yaml.__name__)")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "yaml"


def test_mcp_python_launcher_resolves_uv_under_minimal_path(tmp_path: Path) -> None:
    home = tmp_path / "home"
    profile_bin = home / ".nix-profile" / "bin"
    profile_bin.mkdir(parents=True)
    args_file = tmp_path / "uv-args"
    uv = profile_bin / "uv"
    uv.write_text(
        "#!/bin/sh\n" f"printf '%s\\n' \"$@\" > '{args_file}'\n",
        encoding="utf-8",
    )
    uv.chmod(uv.stat().st_mode | stat.S_IXUSR)

    dotfiles = tmp_path / "dotfiles"
    requirements = dotfiles / "ai" / "runtime" / "mcp" / "requirements.txt"
    requirements.parent.mkdir(parents=True)
    requirements.write_text("pyyaml\n", encoding="utf-8")

    result = subprocess.run(
        ["bash", str(ROOT / "bin" / "mcp-python-launcher"), "-c", "print(1)"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        env={
            "HOME": str(home),
            "DOTFILES_ROOT": str(dotfiles),
            "PATH": "/usr/bin:/bin",
            "USER": "jesus",
        },
    )
    assert result.returncode == 0, result.stderr
    recorded = args_file.read_text(encoding="utf-8").splitlines()
    assert recorded[0] == "run"
    assert "--with-requirements" in recorded
    assert str(requirements) in recorded


def test_age_identity_and_runtime_state_remain_machine_local() -> None:
    age_key = _nix_eval(f"{HOME_PROFILE}.sops.age.keyFile")
    assert age_key == "/home/jesus/.config/sops/age/keys.txt"
    variables = _nix_eval(f"{HOME_PROFILE}.home.sessionVariables")
    assert variables["FM_HOME"] == "/home/jesus/.local/state/firstmate"
    assert variables["FIRSTMATE_SRC"] == "/home/jesus/.local/share/firstmate-src"

    managed_files = _nix_eval(
        f"{HOME_PROFILE}.home.file", "files: builtins.attrNames files"
    )
    assert not any(path.startswith(".local/state/") for path in managed_files)


def test_mcp_productive_configs_are_valid_static_artifacts() -> None:
    cursor = json.loads((ROOT / "config/home/cursor-mcp.json").read_text())
    opencode = json.loads((ROOT / "config/home/opencode.json").read_text())
    assert cursor["mcpServers"]
    assert opencode["mcp"]["servers"]

    import tomllib

    codex = tomllib.loads((ROOT / "config/home/codex-config.toml").read_text())
    assert codex["mcp_servers"]

    cursor_grafana = cursor["mcpServers"]["grafana"]
    assert cursor_grafana["command"].endswith("/mcp-grafana-launcher")
    assert cursor_grafana.get("env", {}) == {}
    opencode_grafana = opencode["mcp"]["servers"]["grafana"]
    assert opencode_grafana["command"] == [
        "/home/jesus/.local/bin/mcp-grafana-launcher"
    ]
    assert opencode_grafana.get("environment", {}) == {}
    codex_grafana = codex["mcp_servers"]["grafana"]
    assert codex_grafana["command"].endswith("/mcp-grafana-launcher")
    assert "env" not in codex_grafana

    nix_profile_bin = "/home/jesus/.nix-profile/bin"
    bare_runtimes = {"npx", "uvx"}
    for mid, server in cursor["mcpServers"].items():
        if server.get("command") not in bare_runtimes:
            continue
        path = server.get("env", {}).get("PATH", "")
        assert path.split(":")[0] == nix_profile_bin, mid
    for mid, server in opencode["mcp"]["servers"].items():
        command = server.get("command") or []
        if not command or command[0] not in bare_runtimes:
            continue
        path = server.get("environment", {}).get("PATH", "")
        assert path.split(":")[0] == nix_profile_bin, mid
    for mid, server in codex["mcp_servers"].items():
        if server.get("command") not in bare_runtimes:
            continue
        path = (server.get("env") or {}).get("PATH", "")
        assert path.split(":")[0] == nix_profile_bin, mid

def test_firstmate_visible_launcher_requires_visible_herdr_context() -> None:
    script = ROOT / "scripts/pkc-firstmate-visible.sh"
    result = _run(
        "bash",
        str(script),
        env={**os.environ, "HERDR_ENV": "0"},
    )
    assert result.returncode == 2
    assert "visible Herdr pane" in result.stderr


def test_firstmate_visible_launcher_refuses_absent_herdr_for_cursor_auto() -> None:
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--cursor-auto",
        env={**os.environ, "HERDR_ENV": "0"},
    )
    assert result.returncode == 2
    assert "visible Herdr pane" in result.stderr


def test_firstmate_visible_launcher_refuses_invalid_firstmate_source(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing-firstmate"
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(missing),
            "FM_HOME": str(tmp_path / "fm-home"),
        },
    )
    assert result.returncode == 1
    assert "FirstMate checkout missing" in result.stderr


def test_firstmate_visible_launcher_refuses_duplicate_primary(tmp_path: Path) -> None:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    firstmate_bin.mkdir(parents=True)
    (firstmate / ".git").mkdir()
    (firstmate_bin / "fm-inbox.sh").write_text(
        "#!/usr/bin/env bash\n"
        "printf '%s\\n' '{\"lock\":{\"state\":\"held\",\"pid\":4242,\"live_harness\":true}}'\n",
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)
    project_home = tmp_path / "state" / "firstmate" / "dotfiles"
    project_home.mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--codex",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
        },
    )
    assert result.returncode == 3
    assert "already holds the session lock" in result.stderr
    assert "second primary" in result.stderr


def test_firstmate_visible_launcher_allows_verified_stale_lock_reclaim(
    tmp_path: Path,
) -> None:
    """Dead pid + ready.stale → allow launch; native fm-lock reclaim owns rewrite."""
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=99999999, live_harness=False
    )
    (firstmate / "bin" / "fm-lock.sh").write_text(
        "#!/usr/bin/env bash\necho 'lock: stale (pid 99999999 dead or not a harness)'\n",
        encoding="utf-8",
    )
    (firstmate / "bin" / "fm-lock.sh").chmod(0o755)
    project_home = tmp_path / "state" / "firstmate" / "dotfiles"
    (project_home / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 0, result.stderr
    assert "stale_lock_reclaim=allow" in result.stderr
    assert "will not delete" in result.stderr
    assert "delete" not in cursor_log.read_text(encoding="utf-8")


def test_firstmate_visible_launcher_refuses_stale_when_pid_still_live(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, _cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=os.getpid(), live_harness=False
    )
    (tmp_path / "state" / "firstmate" / "dotfiles").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--codex",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
        },
    )
    assert result.returncode == 3
    assert "still looks live" in result.stderr
    assert "do not delete" in result.stderr.lower() or "Refusing launch" in result.stderr


def test_firstmate_visible_launcher_refuses_stale_when_fm_lock_missing(
    tmp_path: Path,
) -> None:
    """Dead pid + ready.stale without executable fm-lock.sh → fail closed."""
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=99999999, live_harness=False
    )
    (tmp_path / "state" / "firstmate" / "dotfiles" / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 3
    assert "fm-lock.sh missing" in result.stderr or "not executable" in result.stderr
    assert "stale_lock_reclaim=allow" not in result.stderr
    assert not cursor_log.exists()


def test_firstmate_visible_launcher_refuses_stale_when_fm_lock_nonzero(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=99999999, live_harness=False
    )
    (firstmate / "bin" / "fm-lock.sh").write_text(
        "#!/usr/bin/env bash\necho 'lock: stale (synthetic)' >&2\nexit 7\n",
        encoding="utf-8",
    )
    (firstmate / "bin" / "fm-lock.sh").chmod(0o755)
    (tmp_path / "state" / "firstmate" / "dotfiles" / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 3
    assert "status failed" in result.stderr
    assert "exit 7" in result.stderr
    assert "stale_lock_reclaim=allow" not in result.stderr
    assert not cursor_log.exists()


def test_firstmate_visible_launcher_refuses_stale_when_fm_lock_unrecognized(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=99999999, live_harness=False
    )
    (firstmate / "bin" / "fm-lock.sh").write_text(
        "#!/usr/bin/env bash\necho 'lock: weird-unknown-state'\n",
        encoding="utf-8",
    )
    (firstmate / "bin" / "fm-lock.sh").chmod(0o755)
    (tmp_path / "state" / "firstmate" / "dotfiles" / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 3
    assert "unrecognized fm-lock.sh status" in result.stderr
    assert "lock: weird-unknown-state" in result.stderr
    assert "stale_lock_reclaim=allow" not in result.stderr
    assert not cursor_log.exists()


def test_firstmate_visible_launcher_refuses_stale_when_fm_lock_contradicts_held(
    tmp_path: Path,
) -> None:
    """ready.stale + dead pid but fm-lock reports held → protect live owner."""
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=99999999, live_harness=False
    )
    (firstmate / "bin" / "fm-lock.sh").write_text(
        "#!/usr/bin/env bash\necho 'lock: held by live harness pid 4242'\n",
        encoding="utf-8",
    )
    (firstmate / "bin" / "fm-lock.sh").chmod(0o755)
    (tmp_path / "state" / "firstmate" / "dotfiles" / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 3
    assert "live holder" in result.stderr
    assert "lock: held by live harness pid 4242" in result.stderr
    assert "stale_lock_reclaim=allow" not in result.stderr
    assert not cursor_log.exists()


def test_firstmate_visible_launcher_allows_stale_when_fm_lock_reports_free(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(
        tmp_path, lock_state="stale", lock_pid=99999999, live_harness=False
    )
    (firstmate / "bin" / "fm-lock.sh").write_text(
        "#!/usr/bin/env bash\necho 'lock: free'\n",
        encoding="utf-8",
    )
    (firstmate / "bin" / "fm-lock.sh").chmod(0o755)
    (tmp_path / "state" / "firstmate" / "dotfiles" / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 0, result.stderr
    assert "stale_lock_reclaim=allow" in result.stderr
    assert "status=lock: free" in result.stderr
    assert "unverified" not in result.stderr


def test_firstmate_visible_launcher_rejects_unwritable_codex_state(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, _cursor_log = _install_visible_harness_stubs(tmp_path)
    project_home = tmp_path / "firstmate" / "dotfiles"
    (project_home / "state").mkdir(parents=True)
    (project_home / "state").chmod(0o555)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--codex",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(tmp_path),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 4
    assert "cannot write FirstMate state" in result.stderr


def test_firstmate_visible_launcher_rejects_missing_codex(tmp_path: Path) -> None:
    firstmate, _pi_log, _cursor_log = _install_visible_harness_stubs(tmp_path)
    state_home = tmp_path / "xdg-state"
    project_home = state_home / "firstmate" / "dotfiles"
    (project_home / "state").mkdir(parents=True)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--codex",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(state_home),
            "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
        },
    )
    assert result.returncode == 1
    assert "codex not found" in result.stderr


def test_firstmate_visible_launcher_cursor_auto_refuses_held_lock(
    tmp_path: Path,
) -> None:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    firstmate_bin.mkdir(parents=True)
    (firstmate / ".git").mkdir()
    (firstmate_bin / "fm-inbox.sh").write_text(
        "#!/usr/bin/env bash\n"
        "printf '%s\\n' '{\"lock\":{\"state\":\"held\",\"pid\":4242,\"live_harness\":true}}'\n",
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--cursor-auto",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home-project"),
        },
    )
    assert result.returncode == 3
    assert "already holds the session lock" in result.stderr
    assert str(tmp_path / "fm-home-project") in result.stderr


def _install_visible_harness_stubs(
    tmp_path: Path,
    *,
    lock_state: str = "free",
    lock_pid: int = 0,
    live_harness: bool = False,
) -> tuple[Path, Path, Path]:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    firstmate_bin.mkdir(parents=True)
    (firstmate / ".git").mkdir()
    live = "true" if live_harness else "false"
    (firstmate_bin / "fm-inbox.sh").write_text(
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' '{{\"lock\":{{\"state\":\"{lock_state}\",\"pid\":{lock_pid},\"live_harness\":{live}}}}}'\n",
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pi_log = tmp_path / "pi.log"
    cursor_log = tmp_path / "cursor-agent.log"
    (bin_dir / "pi").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "cwd=$PWD" "args=$*" "FM_HOME=$FM_HOME" >> {pi_log}\n',
        encoding="utf-8",
    )
    (bin_dir / "pi").chmod(0o755)
    (bin_dir / "cursor-agent").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "cwd=$PWD" "args=$*" "FM_HOME=$FM_HOME" >> {cursor_log}\n',
        encoding="utf-8",
    )
    (bin_dir / "cursor-agent").chmod(0o755)
    return firstmate, pi_log, cursor_log


def test_firstmate_visible_launcher_default_execs_pi(tmp_path: Path) -> None:
    firstmate, pi_log, cursor_log = _install_visible_harness_stubs(tmp_path)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "FM_HOME": str(tmp_path / "fm-home"),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    result = _run("bash", str(ROOT / "scripts/pkc-firstmate-visible.sh"), env=env)
    assert result.returncode == 0, result.stderr
    assert pi_log.exists()
    assert not cursor_log.exists()
    lines = pi_log.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith(f"cwd={firstmate}") for line in lines)
    assert any(f"FM_HOME={tmp_path / 'fm-home'}" in line for line in lines)


def test_firstmate_visible_launcher_cursor_auto_argv_and_project_home(
    tmp_path: Path,
) -> None:
    firstmate, pi_log, cursor_log = _install_visible_harness_stubs(tmp_path)
    project_home = tmp_path / "fm-home-dotfiles"
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "FM_HOME": str(project_home),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--cursor-auto",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert cursor_log.exists()
    assert not pi_log.exists()
    text = cursor_log.read_text(encoding="utf-8")
    assert f"cwd={firstmate}" in text
    assert "args=--yolo --sandbox disabled --approve-mcps --trust --model auto" in text
    assert f"FM_HOME={project_home}" in text


def test_firstmate_visible_launcher_codex_is_explicit_and_approval_gated(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, _cursor_log = _install_visible_harness_stubs(tmp_path)
    state_home = tmp_path / "xdg-state"
    project_home = state_home / "firstmate" / "dotfiles"
    (project_home / "state").mkdir(parents=True)
    codex_log = tmp_path / "codex.log"
    codex = tmp_path / "bin" / "codex"
    codex.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> {codex_log}\n'
        'if [[ "$1" == login && "$2" == status ]]; then exit 0; fi\n',
        encoding="utf-8",
    )
    codex.chmod(0o755)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "XDG_STATE_HOME": str(state_home),
        "FM_HOME": str(tmp_path / "unscoped-prior-home"),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--codex",
        "--model",
        "gpt-test",
        "--effort",
        "medium",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    calls = codex_log.read_text(encoding="utf-8").splitlines()
    assert "login status" in calls
    args = calls[-1]
    assert '--model gpt-test' in args
    assert '--sandbox danger-full-access' in args
    assert '--ask-for-approval never' in args
    assert '--dangerously-bypass-approvals-and-sandbox' not in args


def test_firstmate_visible_launcher_rejects_failed_codex_login_before_exec(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, _cursor_log = _install_visible_harness_stubs(tmp_path)
    state_home = tmp_path / "xdg-state"
    project_home = state_home / "firstmate" / "dotfiles"
    (project_home / "state").mkdir(parents=True)
    codex_log = tmp_path / "codex.log"
    codex = tmp_path / "bin" / "codex"
    codex.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> {codex_log}\n'
        "if [[ \"$1\" == login && \"$2\" == status ]]; then exit 1; fi\n"
        "exit 99\n",
        encoding="utf-8",
    )
    codex.chmod(0o755)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--codex",
        env={
            **os.environ,
            "HERDR_ENV": "1",
            "FIRSTMATE_SRC": str(firstmate),
            "XDG_STATE_HOME": str(state_home),
            "FM_HOME": str(tmp_path / "unscoped-prior-home"),
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        },
    )
    assert result.returncode == 4
    assert "login preflight failed" in result.stderr
    assert codex_log.read_text(encoding="utf-8").splitlines() == ["login status"]


def test_codex_trust_is_exact_and_declarative() -> None:
    import tomllib

    config = tomllib.loads((ROOT / "config/home/codex-config.toml").read_text())
    assert config["model"] == "gpt-5.6-sol"
    assert config["model_reasoning_effort"] == "medium"
    projects = config["projects"]
    assert projects["/home/jesus/workstationkit"]["trust_level"] == "trusted"
    assert projects["/home/jesus/dotfiles"]["trust_level"] == "trusted"  # legacy until the human cutover
    assert projects["/home/jesus/.local/share/firstmate-src"]["trust_level"] == "trusted"
    assert projects[
        "/home/jesus/.local/state/firstmate/dotfiles/projects/dotfiles"
    ]["trust_level"] == "trusted"
    assert not any(path.endswith(".treehouse") for path in projects)


def test_codex_trust_does_not_globalize_home_or_treehouse() -> None:
    import tomllib

    projects = tomllib.loads(
        (ROOT / "config/home/codex-config.toml").read_text()
    )["projects"]
    assert "/home/jesus" not in projects
    assert "/home/jesus/.treehouse" not in projects


def test_codex_config_has_one_template_owner_and_mutable_activation_boundary() -> None:
    module = (ROOT / "nix/modules/workstation.nix").read_text()
    assert '".codex/config.declarative.toml"' in module
    assert '".codex/config.toml"' not in module
    assert "codex-config-sync.py" in module
    assert "CODEX_CONFIG_UPDATE" in module
    assert "writeBoundary" in module


def _codex_sync_script() -> Path:
    return ROOT / "scripts/codex-config-sync.py"


def _run_codex_sync(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(_codex_sync_script()), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def test_codex_activation_preserves_hook_state_and_supports_rollback(tmp_path: Path) -> None:
    template = tmp_path / "template.toml"
    target = tmp_path / ".codex" / "config.toml"
    template.write_text(
        'model = "gpt-5.6-sol"\nmodel_reasoning_effort = "medium"\n'
        '[projects."/authorized"]\ntrust_level = "trusted"\n',
        encoding="utf-8",
    )
    target.parent.mkdir()
    target.write_text(
        template.read_text(encoding="utf-8")
            + '\n[hooks.state]\n'
            '[hooks.state."/authorized/hooks.json:session_start:0:0"]\n'
            'trusted_hash = "secret-local-value"\n'
            '[hooks.state-extra]\n'
            'trusted_hash = "lookalike-local-value"\n',
        encoding="utf-8",
    )
    prior = target.read_bytes()
    result = _run_codex_sync(
        "--template", str(template), "--target", str(target), "--update"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "updated"
    updated = target.read_text(encoding="utf-8")
    assert 'model = "gpt-5.6-sol"' in updated
    assert 'model_reasoning_effort = "medium"' in updated
    assert "trusted_hash = \"secret-local-value\"" in updated
    backup = target.with_name("config.toml.pre-codex-sync")
    assert backup.read_bytes() == prior
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert '[hooks.state."/authorized/hooks.json:unapproved:0:0"]' not in updated
    assert "unapproved" not in updated
    assert "lookalike-local-value" not in updated
    assert "secret-local-value" not in result.stdout

    future_approval = (
        updated
        + '\n[hooks.state."/authorized/hooks.json:future:0:0"]\n'
        'trusted_hash = "future-local-value"\n'
    )
    target.write_text(future_approval, encoding="utf-8")
    template.write_text('model = "gpt-5.6-sol"\n', encoding="utf-8")
    preserved = target.read_bytes()
    noop = _run_codex_sync("--template", str(template), "--target", str(target))
    assert noop.returncode == 0, noop.stderr
    assert noop.stdout.strip() == "preserved"
    assert target.read_bytes() == preserved

    rolled = _run_codex_sync("--target", str(target), "--rollback")
    assert rolled.returncode == 0, rolled.stderr
    assert rolled.stdout.strip() == "rolled-back"
    assert target.read_bytes() == prior

    target.unlink()
    initialized = _run_codex_sync("--template", str(template), "--target", str(target))
    assert initialized.returncode == 0, initialized.stderr
    assert initialized.stdout.strip() == "initialized"
    assert target.read_text(encoding="utf-8") == 'model = "gpt-5.6-sol"\n'


def test_codex_store_symlink_migration_detection_and_rollback(tmp_path: Path) -> None:
    """Legacy Home Manager store symlink → mutable operational file."""

    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "codex_config_sync", _codex_sync_script()
    )
    assert spec is not None and spec.loader is not None
    sync_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync_mod)

    template = tmp_path / "template.toml"
    target = tmp_path / "home" / ".codex" / "config.toml"
    target.parent.mkdir(parents=True)
    declarative = (
        'model = "gpt-5.6-sol"\nmodel_reasoning_effort = "medium"\n'
        '[projects."/authorized"]\ntrust_level = "trusted"\n'
    )
    template.write_text(declarative, encoding="utf-8")

    # initialize-absent
    absent = _run_codex_sync("--template", str(template), "--target", str(target))
    assert absent.returncode == 0, absent.stderr
    assert absent.stdout.strip() == "initialized"
    assert target.is_file() and not target.is_symlink()

    # preserve-mutable-without-update
    prior_mutable = target.read_bytes()
    preserved = _run_codex_sync("--template", str(template), "--target", str(target))
    assert preserved.returncode == 0, preserved.stderr
    assert preserved.stdout.strip() == "preserved"
    assert target.read_bytes() == prior_mutable

    # update-with-hook-state
    target.write_text(
        prior_mutable.decode("utf-8")
        + '\n[hooks.state]\n'
        '[hooks.state."/authorized/hooks.json:session_start:0:0"]\n'
        'trusted_hash = "secret-local-value"\n'
        '[hooks.state-extra]\n'
        'trusted_hash = "lookalike-local-value"\n',
        encoding="utf-8",
    )
    updated = _run_codex_sync(
        "--template", str(template), "--target", str(target), "--update"
    )
    assert updated.returncode == 0, updated.stderr
    assert updated.stdout.strip() == "updated"
    body = target.read_text(encoding="utf-8")
    assert "secret-local-value" in body
    assert "lookalike-local-value" not in body
    assert "secret-local-value" not in updated.stdout

    # lookalike rejection against the real /nix/store root
    lookalike_root = tmp_path / "nix" / "store" / "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-codex"
    lookalike_root.mkdir(parents=True)
    lookalike_store_file = lookalike_root / "config.toml"
    lookalike_store_file.write_text('model = "lookalike"\n', encoding="utf-8")
    lookalike_target = tmp_path / "lookalike-home" / ".codex" / "config.toml"
    lookalike_target.parent.mkdir(parents=True)
    lookalike_target.symlink_to(lookalike_store_file)
    assert not sync_mod.is_nix_store_symlink(lookalike_target)
    lookalike_run = _run_codex_sync(
        "--template", str(template), "--target", str(lookalike_target)
    )
    assert lookalike_run.returncode == 0, lookalike_run.stderr
    assert lookalike_run.stdout.strip() == "preserved"
    assert lookalike_target.is_symlink()

    # Direct real /nix/store targets are refused (no accidental store writes)
    store_target = Path("/nix/store/codex-config-sync-refusal-sentinel.toml")
    refused = _run_codex_sync(
        "--template", str(template), "--target", str(store_target)
    )
    assert refused.returncode != 0
    assert "refusing write into /nix/store" in (refused.stderr + refused.stdout)

    # store-symlink detection + authorized migration + rollback in a fake store
    # root (subprocess inherits the same detection rules via env override path:
    # exercise the module API directly so the fake root stays hermetic).
    fake_store = tmp_path / "fake-nix" / "store"
    store_pkg = fake_store / "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb-codex-config"
    store_pkg.mkdir(parents=True)
    store_payload = store_pkg / "config.toml"
    store_payload.write_text(
        'model = "store-old"\n\n[hooks.state]\n'
        '[hooks.state."/authorized/hooks.json:session_start:0:0"]\n'
        'trusted_hash = "secret-migrated-value"\n'
        '[hooks.state-extra]\n'
        'trusted_hash = "lookalike-migrated-value"\n',
        encoding="utf-8",
    )
    sync_mod.NIX_STORE = fake_store

    migrate_target = tmp_path / "migrate-home" / ".codex" / "config.toml"
    migrate_target.parent.mkdir(parents=True)
    migrate_target.symlink_to(store_payload)
    assert sync_mod.is_nix_store_symlink(migrate_target)
    pre_link = os.readlink(migrate_target)

    assert sync_mod.sync(template, migrate_target, update=False) == "migrated"
    assert migrate_target.is_file() and not migrate_target.is_symlink()
    migrated_text = migrate_target.read_text(encoding="utf-8")
    assert 'model = "gpt-5.6-sol"' in migrated_text
    assert "secret-migrated-value" in migrated_text
    assert "lookalike-migrated-value" not in migrated_text
    assert not sync_mod._is_under_nix_store(migrate_target.resolve())
    backup = migrate_target.with_name("config.toml.pre-codex-sync")
    assert backup.is_symlink()
    assert os.readlink(backup) == pre_link

    assert sync_mod.rollback(migrate_target) == "rolled-back"
    assert migrate_target.is_symlink()
    assert os.readlink(migrate_target) == pre_link
    assert migrate_target.resolve() == store_payload.resolve()

    # Real /nix/store symlink detection + CLI migration/rollback in temp HOME.
    sync_mod.NIX_STORE = Path("/nix/store")
    real_store_file = next(Path("/nix/store").glob("*/bin/sh"), None)
    if real_store_file is None:
        pytest.skip("/nix/store unavailable for live detection probe")
    real_link = tmp_path / "cli-migrate-home" / ".codex" / "config.toml"
    real_link.parent.mkdir(parents=True)
    real_link.symlink_to(real_store_file.resolve())
    assert sync_mod.is_nix_store_symlink(real_link)
    pre_real = os.readlink(real_link)
    cli_migrated = _run_codex_sync(
        "--template", str(template), "--target", str(real_link)
    )
    assert cli_migrated.returncode == 0, cli_migrated.stderr
    assert cli_migrated.stdout.strip() == "migrated"
    assert real_link.is_file() and not real_link.is_symlink()
    assert real_link.read_text(encoding="utf-8") == declarative
    cli_rolled = _run_codex_sync("--target", str(real_link), "--rollback")
    assert cli_rolled.returncode == 0, cli_rolled.stderr
    assert cli_rolled.stdout.strip() == "rolled-back"
    assert real_link.is_symlink()
    assert os.readlink(real_link) == pre_real


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("--codex", "--effort", "bogus"), "invalid Codex effort"),
        (("--codex", "--model", ""), "invalid Codex model"),
        (("--model", "gpt-test"), "valid only with --codex"),
    ],
)
def test_firstmate_visible_launcher_rejects_invalid_codex_configuration(
    tmp_path: Path, args: tuple[str, ...], expected: str
) -> None:
    firstmate, _pi_log, _cursor_log = _install_visible_harness_stubs(tmp_path)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "FM_HOME": str(tmp_path / "fm-home"),
    }
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        *args,
        env=env,
    )
    assert result.returncode == 2
    assert expected in result.stderr


def test_firstmate_visible_launcher_project_flag_scopes_fm_home(
    tmp_path: Path,
) -> None:
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(tmp_path)
    state_home = tmp_path / "xdg-state"
    project_home = state_home / "firstmate" / "dotfiles"
    project_home.mkdir(parents=True)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "XDG_STATE_HOME": str(state_home),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    env.pop("FM_HOME", None)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
        "--cursor-auto",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    text = cursor_log.read_text(encoding="utf-8")
    assert f"FM_HOME={project_home}" in text
    assert "args=--yolo --sandbox disabled --approve-mcps --trust --model auto" in text


def test_firstmate_visible_launcher_rejects_invalid_project_ids(
    tmp_path: Path,
) -> None:
    firstmate, _, _ = _install_visible_harness_stubs(tmp_path)
    state_home = tmp_path / "xdg-state"
    (state_home / "firstmate" / "dotfiles").mkdir(parents=True)
    base_env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "XDG_STATE_HOME": str(state_home),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    base_env.pop("FM_HOME", None)
    script = str(ROOT / "scripts/pkc-firstmate-visible.sh")

    for bad in ("", "foo/bar", "..", "foo..bar", "-leading", "trail-", ".dot"):
        result = _run(
            "bash",
            script,
            "--project",
            bad,
            "--cursor-auto",
            env=base_env,
        )
        assert result.returncode == 2, (bad, result.stderr)
        combined = result.stderr.lower()
        assert (
            "generic" in combined
            or "invalid" in combined
            or "requires" in combined
            or "non-empty" in combined
        ), result.stderr

    missing_value = _run(
        "bash",
        script,
        "--project",
        "--cursor-auto",
        env=base_env,
    )
    assert missing_value.returncode == 2
    assert "invalid" in missing_value.stderr.lower() or "requires" in missing_value.stderr.lower()

    missing = _run(
        "bash",
        script,
        "--project",
        "jesuserro.com",
        "--cursor-auto",
        env=base_env,
    )
    assert missing.returncode == 2
    assert "missing" in missing.stderr
    assert "jesuserro.com" in missing.stderr
    assert "generic" in missing.stderr.lower()


def test_firstmate_visible_launcher_cursor_auto_refuses_generic_fallback(
    tmp_path: Path,
) -> None:
    firstmate, _, _ = _install_visible_harness_stubs(tmp_path)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    env.pop("FM_HOME", None)
    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--cursor-auto",
        env=env,
    )
    assert result.returncode == 2
    assert "refuses unscoped generic" in result.stderr
    assert "pkc-fm-cursor" in result.stderr


def test_pkc_fm_cursor_function_passes_project_to_visible_launcher(
    tmp_path: Path,
) -> None:
    """pkc-fm-cursor <id> must select scoped home without requiring FM_HOME export."""
    firstmate, _pi_log, cursor_log = _install_visible_harness_stubs(tmp_path)
    state_home = tmp_path / "xdg-state"
    project_home = state_home / "firstmate" / "dotfiles"
    project_home.mkdir(parents=True)
    wrapper = tmp_path / "pkc-firstmate-visible"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        f'exec bash {ROOT / "scripts/pkc-firstmate-visible.sh"} "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "XDG_STATE_HOME": str(state_home),
        "PATH": f"{tmp_path}{os.pathsep}{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    env.pop("FM_HOME", None)
    result = _run(
        "bash",
        "-c",
        f"source '{ROOT / 'aliases'}' && pkc-fm-cursor dotfiles",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    text = cursor_log.read_text(encoding="utf-8")
    assert f"FM_HOME={project_home}" in text
    assert "args=--yolo --sandbox disabled --approve-mcps --trust --model auto" in text

    missing_arg = _run(
        "bash",
        "-c",
        f"source '{ROOT / 'aliases'}' && pkc-fm-cursor",
        env=env,
    )
    assert missing_arg.returncode == 2
    assert "Usage: pkc-fm-cursor" in missing_arg.stderr


def test_firstmate_external_handoff_checks_ready_and_repairs_wake(tmp_path: Path) -> None:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    log = tmp_path / "inbox.log"
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            printf '%s\\n' "$*" >> {log}
            case "$1" in
              ready) printf '%s\\n' '{{"can_receive":true}}' ;;
              note) printf '%s\\n' '{{"id":"1791311093-gcNDIu","announced":true}}' ;;
              announce) printf '%s\\n' '{{"id":"1791311093-gcNDIu","outcome":"replay","announced":true}}' ;;
              *) exit 99 ;;
            esac
            """
        ),
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-note.sh"),
        "--request-id",
        "dotfiles-267-visible-loop",
        "--",
        "handoff",
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home"),
        },
    )
    assert result.returncode == 0
    assert json.loads(result.stdout)["id"] == "1791311093-gcNDIu"
    assert log.read_text(encoding="utf-8").splitlines() == [
        "ready",
        "note --json --request-id dotfiles-267-visible-loop -- handoff",
        "announce --json 1791311093-gcNDIu",
    ]


def _install_firstmate_note_stub(tmp_path: Path, body: str) -> tuple[Path, Path]:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    log = tmp_path / "inbox.log"
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        f"#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> {log}\n{body}",
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)
    return firstmate, log


def _run_firstmate_note(
    tmp_path: Path, firstmate: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    return _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-note.sh"),
        *args,
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home"),
        },
    )


def test_firstmate_wait_reply_requires_actual_reply_not_ack_only(
    tmp_path: Path,
) -> None:
    firstmate, _log = _install_firstmate_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\n' '{"can_receive":true}' ;;
              note) printf '%s\n' '{"id":"1791612820-Tgn4V2","request_id":"dotfiles-280-ack-only","announced":true}' ;;
              announce) printf '%s\n' '{"id":"1791612820-Tgn4V2","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1790000000-pending","body":"UNRELATED PENDING"}],"handled":[{"id":"1791612820-Tgn4V2","request_id":"dotfiles-280-ack-only","acknowledged":true,"reply":null,"replies":[],"body":"TARGET NOTE BODY"},{"id":"1790000000-handled","acknowledged":true,"reply":{"id":"1790000000-handled","body":"UNRELATED REPLY"},"body":"UNRELATED HANDLED"}],"replies":[],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )

    result = _run_firstmate_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        "dotfiles-280-ack-only",
        "--",
        "handoff",
    )

    assert result.returncode == 4
    payload = json.loads(result.stdout)
    assert payload["wait_reply_timed_out"] is True
    assert payload["reply_received"] is False
    assert payload["acknowledgement"] == {
        "pending": False,
        "handled": True,
        "acknowledged": True,
        "reply_received": False,
    }
    assert payload["receipts"]["handled"][0]["id"] == "1791612820-Tgn4V2"
    assert "body" not in payload["receipts"]["handled"][0]
    assert "UNRELATED" not in result.stdout
    assert "1790000000" not in result.stdout
    assert "timed out waiting" in result.stderr


def test_firstmate_wait_reply_returns_matching_reply_only(tmp_path: Path) -> None:
    firstmate, log = _install_firstmate_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\n' '{"can_receive":true}' ;;
              note) printf '%s\n' '{"id":"1791612820-Tgn4V2","request_id":"dotfiles-280-real-reply","announced":true}' ;;
              announce) printf '%s\n' '{"id":"1791612820-Tgn4V2","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1790000000-pending","body":"UNRELATED PENDING"}],"handled":[{"id":"1791612820-Tgn4V2","request_id":"dotfiles-280-real-reply","acknowledged":true,"reply":{"id":"1791612820-Tgn4V2","body":"ACK"}}],"replies":[{"id":"1791612820-Tgn4V2","body":"ACK"},{"id":"1790000000-reply","body":"UNRELATED REPLY"}],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )

    result = _run_firstmate_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        "dotfiles-280-real-reply",
        "--",
        "handoff",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["schema"] == "pkc-firstmate-note-result.v1"
    assert payload["id"] == "1791612820-Tgn4V2"
    assert payload["wait_reply_timed_out"] is False
    assert payload["reply_received"] is True
    assert payload["acknowledgement"]["acknowledged"] is True
    assert [reply["body"] for reply in payload["receipts"]["replies"]] == ["ACK"]
    assert "UNRELATED" not in result.stdout
    assert "1790000000" not in result.stdout
    assert log.read_text(encoding="utf-8").splitlines() == [
        "ready",
        "note --json --request-id dotfiles-280-real-reply -- handoff",
        "announce --json 1791612820-Tgn4V2",
        "receipts --all-pending --all-handled --all-replies",
    ]


def test_firstmate_with_receipts_filters_to_matching_note(tmp_path: Path) -> None:
    firstmate, _log = _install_firstmate_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\n' '{"can_receive":true}' ;;
              note) printf '%s\n' '{"id":"1791613737-9WLS9b","request_id":"dotfiles-280-receipts","announced":true}' ;;
              announce) printf '%s\n' '{"id":"1791613737-9WLS9b","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1791613737-9WLS9b","request_id":"dotfiles-280-receipts","status":"queued","body":"TARGET NOTE BODY"}],"handled":[{"id":"1790000000-handled","acknowledged":true,"body":"UNRELATED HANDLED"}],"replies":[{"id":"1790000000-reply","body":"UNRELATED REPLY"}],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )

    result = _run_firstmate_note(
        tmp_path,
        firstmate,
        "--with-receipts",
        "--request-id",
        "dotfiles-280-receipts",
        "--",
        "handoff",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert "wait_reply_timed_out" not in payload
    assert payload["reply_received"] is False
    assert payload["acknowledgement"] == {
        "pending": True,
        "handled": False,
        "acknowledged": False,
        "reply_received": False,
    }
    assert payload["receipts"]["pending"] == [
        {
            "id": "1791613737-9WLS9b",
            "request_id": "dotfiles-280-receipts",
            "status": "queued",
        }
    ]
    assert payload["receipts"]["handled"] == []
    assert payload["receipts"]["replies"] == []
    assert "UNRELATED" not in result.stdout
    assert "TARGET NOTE BODY" not in result.stdout


def test_firstmate_wait_reply_times_out_without_ack_or_reply(tmp_path: Path) -> None:
    firstmate, _log = _install_firstmate_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\n' '{"can_receive":true}' ;;
              note) printf '%s\n' '{"id":"1791614999-timeout","request_id":"dotfiles-280-timeout","announced":true}' ;;
              announce) printf '%s\n' '{"id":"1791614999-timeout","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\n' '{"schema":"fm-inbox-receipts.v1","pending":[{"id":"1791614999-timeout","request_id":"dotfiles-280-timeout"}],"handled":[],"replies":[],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )

    result = _run_firstmate_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        "dotfiles-280-timeout",
        "--",
        "handoff",
    )

    assert result.returncode == 4
    payload = json.loads(result.stdout)
    assert payload["wait_reply_timed_out"] is True
    assert payload["acknowledgement"] == {
        "pending": True,
        "handled": False,
        "acknowledged": False,
        "reply_received": False,
    }
    assert payload["receipts"]["pending"][0]["id"] == "1791614999-timeout"
    assert payload["receipts"]["replies"] == []


def test_firstmate_wait_reply_accepts_idempotent_request_replay(
    tmp_path: Path,
) -> None:
    firstmate, log = _install_firstmate_note_stub(
        tmp_path,
        textwrap.dedent(
            """\
            case "$1" in
              ready) printf '%s\n' '{"can_receive":true}' ;;
              note)
                printf '%s\n' '{"id":"1791615000-replay","request_id":"dotfiles-280-replay","outcome":"existing"}'
                exit 17
                ;;
              announce) printf '%s\n' '{"id":"1791615000-replay","outcome":"replay","announced":true}' ;;
              receipts) printf '%s\n' '{"schema":"fm-inbox-receipts.v1","pending":[],"handled":[{"id":"1791615000-replay","request_id":"dotfiles-280-replay","acknowledged":true,"reply":{"body":"already handled"}}],"replies":[],"omitted":[]}' ;;
              *) exit 99 ;;
            esac
            """
        ),
    )

    result = _run_firstmate_note(
        tmp_path,
        firstmate,
        "--wait-reply",
        "0",
        "--request-id",
        "dotfiles-280-replay",
        "--",
        "handoff",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["id"] == "1791615000-replay"
    assert payload["request_id"] == "dotfiles-280-replay"
    assert payload["note"]["outcome"] == "existing"
    assert payload["receipts"]["replies"] == [{"body": "already handled"}]
    assert log.read_text(encoding="utf-8").splitlines() == [
        "ready",
        "note --json --request-id dotfiles-280-replay -- handoff",
        "announce --json 1791615000-replay",
        "receipts --all-pending --all-handled --all-replies",
    ]


def test_firstmate_external_handoff_refuses_when_primary_not_receivable(tmp_path: Path) -> None:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    log = tmp_path / "inbox.log"
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            printf '%s\\n' "$*" >> {log}
            case "$1" in
              ready) printf '%s\\n' '{{"can_receive":false}}' ;;
              *) exit 99 ;;
            esac
            """
        ),
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-note.sh"),
        "--request-id",
        "dotfiles-267-visible-loop",
        "--",
        "handoff",
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home"),
        },
    )
    assert result.returncode == 2
    assert "not ready to receive" in result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == ["ready"]


def test_firstmate_external_handoff_requires_request_id(tmp_path: Path) -> None:
    firstmate = tmp_path / "firstmate-src"
    firstmate_bin = firstmate / "bin"
    firstmate_bin.mkdir(parents=True)
    (firstmate_bin / "fm-inbox.sh").write_text(
        "#!/usr/bin/env bash\nexit 99\n",
        encoding="utf-8",
    )
    (firstmate_bin / "fm-inbox.sh").chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-firstmate-note.sh"),
        "--",
        "handoff",
        env={
            **os.environ,
            "FIRSTMATE_SRC": str(firstmate),
            "FM_HOME": str(tmp_path / "fm-home"),
        },
    )
    assert result.returncode == 2
    assert "--request-id" in result.stderr


def test_firstmate_external_handoff_uses_upstream_inbox_not_herdr_control() -> None:
    script = (ROOT / "scripts/pkc-firstmate-note.sh").read_text()
    policy = (ROOT / "config/pkc/AGENTS.md").read_text()
    assert "fm-inbox.sh" in script
    assert "--request-id" in script
    assert "ready" in script
    assert "announce" in script
    assert "herdr session" not in script
    assert "herdr --session" not in script
    assert "pkc-firstmate-visible" in policy
    assert "pkc-firstmate-note" in policy
    assert "hidden" in policy


def test_firstmate_external_handoff_keeps_wake_consumption_upstream_owned() -> None:
    """Announce is PKC-owned; mid-cycle inbox wake is FirstMate."""
    script = (ROOT / "scripts/pkc-firstmate-note.sh").read_text(encoding="utf-8")
    pin = (ROOT / "config/firstmate-pin").read_text(encoding="utf-8")
    adr = (
        ROOT / "docs/adr/0016-visible-agent-loop-and-opt-in-no-mistakes.md"
    ).read_text(encoding="utf-8")
    csi = (ROOT / "docs/CONTINUOUS_SELF_IMPROVEMENT.md").read_text(encoding="utf-8")

    # Wrapper stays a thin Director handoff: no second wake plane.
    for forbidden in (
        "fm-watch-arm",
        "fm-wake-drain",
        "fm-watch.sh",
        "procevent_surface",
        "inotify",
    ):
        assert forbidden not in script, forbidden

    assert "REPO=https://github.com/kunchenguid/firstmate.git" in pin
    assert "firstmate#5967" in pin
    assert "do not pin a fork tip" in pin.lower()
    assert "firstmate#5981" in pin
    assert "kunchenguid/firstmate#5967" in adr
    assert "FM_WATCH_HANDLING_SUCCESSOR" in adr
    assert "firstmate#5967" in csi
    assert "firstmate#5981" in csi


def test_cursor_worktree_verifies_exact_wsl_folder_uri(tmp_path: Path) -> None:
    repo = tmp_path / "dotfiles"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
    cursor = tmp_path / "cursor"
    cursor.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            if [[ "$1" == "--status" ]]; then
              printf '%s\\n' 'Process Argv: --new-window --folder-uri=vscode-remote://wsl+Ubuntu{repo} --remote=wsl+Ubuntu'
              printf '%s\\n' '    0  100  123 window [1] (dotfiles [WSL: Ubuntu] - Cursor)'
              exit 0
            fi
            exit 99
            """
        ),
        encoding="utf-8",
    )
    cursor.chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-cursor-worktree.sh"),
        "--verify-only",
        "--wait-seconds",
        "0",
        str(repo),
        env={
            **os.environ,
            "PKC_CURSOR_BIN": str(cursor),
            "PKC_CURSOR_REMOTE_AUTHORITY": "wsl+Ubuntu",
        },
    )
    assert result.returncode == 0, result.stderr
    assert f"path={repo}" in result.stdout
    assert f"folder_uri=vscode-remote://wsl+Ubuntu{repo}" in result.stdout


def test_cursor_worktree_fails_closed_on_wrong_treehouse_slot(tmp_path: Path) -> None:
    repo = tmp_path / "3" / "dotfiles"
    wrong = tmp_path / "2" / "dotfiles"
    repo.mkdir(parents=True)
    wrong.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
    cursor = tmp_path / "cursor"
    cursor.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            if [[ "$1" == "--status" ]]; then
              printf '%s\\n' 'Process Argv: --new-window --folder-uri=vscode-remote://wsl+Ubuntu{wrong} --remote=wsl+Ubuntu'
              exit 0
            fi
            exit 99
            """
        ),
        encoding="utf-8",
    )
    cursor.chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-cursor-worktree.sh"),
        "--verify-only",
        "--wait-seconds",
        "0",
        str(repo),
        env={
            **os.environ,
            "PKC_CURSOR_BIN": str(cursor),
            "PKC_CURSOR_REMOTE_AUTHORITY": "wsl+Ubuntu",
        },
    )
    assert result.returncode == 3
    assert f"Expected folder URI: vscode-remote://wsl+Ubuntu{repo}" in result.stderr
    assert str(wrong) in result.stderr


def test_cursor_worktree_launches_before_verifying(tmp_path: Path) -> None:
    repo = tmp_path / "dotfiles"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
    log = tmp_path / "cursor.log"
    cursor = tmp_path / "cursor"
    cursor.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            if [[ "$1" == "--status" ]]; then
              printf '%s\\n' 'Process Argv: --new-window --folder-uri=vscode-remote://wsl+Ubuntu{repo} --remote=wsl+Ubuntu'
              exit 0
            fi
            printf '%s\\n' "$*" >> {log}
            exit 0
            """
        ),
        encoding="utf-8",
    )
    cursor.chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-cursor-worktree.sh"),
        "--wait-seconds",
        "0",
        str(repo),
        env={
            **os.environ,
            "PKC_CURSOR_BIN": str(cursor),
            "PKC_CURSOR_REMOTE_AUTHORITY": "wsl+Ubuntu",
        },
    )
    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").strip() == f"--new-window {repo}"


def test_cursor_worktree_fails_closed_on_branch_mismatch(tmp_path: Path) -> None:
    repo = tmp_path / "dotfiles"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
    (repo / "README").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-m", "seed"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(["git", "checkout", "-b", "fm/actual"], cwd=repo, check=True, capture_output=True, text=True)
    cursor = tmp_path / "cursor"
    cursor.write_text("#!/usr/bin/env bash\nexit 99\n", encoding="utf-8")
    cursor.chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-cursor-worktree.sh"),
        "--verify-only",
        "--wait-seconds",
        "0",
        "--branch",
        "fm/expected",
        str(repo),
        env={
            **os.environ,
            "PKC_CURSOR_BIN": str(cursor),
            "PKC_CURSOR_REMOTE_AUTHORITY": "wsl+Ubuntu",
        },
    )
    assert result.returncode == 2
    assert "branch mismatch" in result.stderr
    assert "fm/expected" in result.stderr
    assert "fm/actual" in result.stderr


def test_cursor_worktree_fails_closed_on_head_mismatch(tmp_path: Path) -> None:
    repo = tmp_path / "dotfiles"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
    (repo / "README").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-m", "seed"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    wrong_head = "deadbeef" * 5
    cursor = tmp_path / "cursor"
    cursor.write_text("#!/usr/bin/env bash\nexit 99\n", encoding="utf-8")
    cursor.chmod(0o755)

    result = _run(
        "bash",
        str(ROOT / "scripts/pkc-cursor-worktree.sh"),
        "--verify-only",
        "--wait-seconds",
        "0",
        "--head",
        wrong_head,
        str(repo),
        env={
            **os.environ,
            "PKC_CURSOR_BIN": str(cursor),
            "PKC_CURSOR_REMOTE_AUTHORITY": "wsl+Ubuntu",
        },
    )
    assert result.returncode == 2
    assert "HEAD mismatch" in result.stderr
    assert wrong_head in result.stderr
    assert head in result.stderr


def test_cursor_visibility_gate_docs_require_launch_at_dispatch_not_watcher() -> None:
    cheatsheet = (ROOT / "docs/OPERATIONS_CHEATSHEET.md").read_text(encoding="utf-8")
    toolchain = (ROOT / "docs/PKC_TOOLCHAIN.md").read_text(encoding="utf-8")
    workflow = (ROOT / "docs/AGENT_WORKFLOW.md").read_text(encoding="utf-8")
    script = (ROOT / "scripts/pkc-cursor-worktree.sh").read_text(encoding="utf-8")

    for body in (cheatsheet, toolchain, workflow):
        assert "launch-at-dispatch" in body.lower() or "Launch-at-dispatch" in body
        assert "pkc-cursor-worktree" in body

    assert "do not invent a Dotfiles watcher" in cheatsheet.lower() or "Do not invent a Dotfiles watcher" in cheatsheet
    assert "launch-at-dispatch" in script
    for forbidden in ("inotify", "while true; do pkc-cursor", "systemd"):
        assert forbidden not in script
