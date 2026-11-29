"""Offline maintenance preview and activation failure contracts."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location(
    "maintenance_preflight", ROOT / "scripts/maintenance_preflight.py"
)
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)
from nix_drift import Result


class FixtureRunner:
    def __init__(self, packages=None, failure=False, active=None):
        self.packages = (
            packages
            if packages is not None
            else [{"tool": tool, "version": "2.0.0"} for tool in preflight.TOOLS]
        )
        self.failure = failure
        self.active = active or {}
        self.calls = []

    def run(self, args, **kwargs):
        self.calls.append(tuple(args))
        if args[0] == "git":
            if "rev-parse" in args:
                return Result(0, "a" * 40)
            if "show" in args:
                return Result(0, json.dumps({"nodes": {"root": {}}}))
            raise AssertionError(args)
        if args[0] == "/fake/nix":
            return (
                Result(1, stderr="offline source unavailable")
                if self.failure
                else Result(0, json.dumps(self.packages))
            )
        return self.active.get(Path(args[0]).name, Result(0, "tool 2.0.0"))


def setup_probes(monkeypatch):
    monkeypatch.setattr(preflight, "find_nix", lambda: "/fake/nix")
    monkeypatch.setattr(preflight.shutil, "which", lambda name: f"/fake/{name}")


def test_plan_uses_exact_committed_profile_and_scopes_noop(monkeypatch):
    setup_probes(monkeypatch)
    runner = FixtureRunner(active={"ruff": Result(0, "ruff 1.0.0")})
    result = preflight.collect(ROOT, runner)
    rows = {r["tool"]: r for r in result["rows"]}
    assert rows["ruff"]["status"] == "CHANGE"
    assert rows["uv"]["status"] == "NOOP"
    assert result["commit"] == "a" * 40
    evaluation = next(c for c in runner.calls if c[0] == "/fake/nix")
    for flag in (
        "--offline",
        "--read-only",
        "--no-eval-cache",
        "--no-update-lock-file",
        "--no-write-lock-file",
    ):
        assert flag in evaluation
    assert "allow-import-from-derivation" in evaluation
    assert "false" in evaluation
    assert any(f"?rev={'a' * 40}#homeConfigurations." in a for a in evaluation)
    assert "config.home.packages" in " ".join(evaluation)
    assert all(
        c[0] in ("git", "/fake/nix") or c[1:] == ("--version",) for c in runner.calls
    )


def test_missing_unknown_ambiguous_and_failed_probe(monkeypatch):
    setup_probes(monkeypatch)
    monkeypatch.setattr(
        preflight.shutil,
        "which",
        lambda name: None if name == "neon" else f"/fake/{name}",
    )
    packages = [{"tool": t, "version": "2.0.0"} for t in preflight.TOOLS if t != "cf"]
    packages.append({"tool": "vercel", "version": "3.0.0"})
    runner = FixtureRunner(packages, active={"ty": Result(42, stderr="broken CLI")})
    rows = {r["tool"]: r for r in preflight.collect(ROOT, runner)["rows"]}
    assert rows["neon"]["status"] == "MISSING"
    for tool in ("ty", "cf", "vercel"):
        assert rows[tool]["status"] == "UNKNOWN"


def test_unavailable_evaluation_never_falls_back_to_latest(monkeypatch):
    setup_probes(monkeypatch)
    runner = FixtureRunner(failure=True)
    result = preflight.collect(ROOT, runner)
    assert all(r["status"] == "UNKNOWN" for r in result["rows"])
    assert "offline source unavailable" in result["notes"][0]
    assert len(runner.calls) == 9  # two git reads, one eval, six version probes


def test_unknown_preflight_returns_failure(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["preflight"])
    monkeypatch.setattr(
        preflight, "collect", lambda repo: {"error": "UNKNOWN: unavailable"}
    )
    assert preflight.main() == 1
    assert "UNKNOWN" in capsys.readouterr().out


def test_preview_and_dry_run_leave_state_and_git_unchanged(tmp_path):
    source = tmp_path / "repo"
    source.mkdir()
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    snapshot = {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }
    env = {
        **os.environ,
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "DOTFILES_SOURCE": str(source),
    }
    for mode in ("--dry-run", "--status"):
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/maintenance/manual-linux.sh"), mode],
            check=False,
            env=env,
            text=True,
            capture_output=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stderr
    assert not (tmp_path / "state").exists()
    assert snapshot == {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }


@pytest.mark.parametrize(
    "preparation", ["legacy", "ready", "failed", "placeholder-old"]
)
def test_maintenance_runtime_preparation_and_activation_failure(tmp_path, preparation):
    # Bash functions mock every Git/Nix/activation boundary; no host mutation.
    source = tmp_path / "source"
    source.mkdir()
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    (source / "flake.nix").write_text('nixpkgs-unstable.url = "fixture";')
    nodes = {
        n: {"locked": {"rev": "a" * 40}}
        for n in ("nixpkgs", "home-manager", "nixpkgs-unstable")
    }
    (source / "flake.lock").write_text(json.dumps({"nodes": nodes}))
    (source / "scripts").mkdir()
    (source / "scripts/home_mcp_host_selector.py").write_text(
        """#!/usr/bin/env python3
import os
import sys
from pathlib import Path

args = sys.argv[1:]
if "--check-unit" in args:
    unit = Path(args[args.index("--check-unit") + 1]).read_text()
    raise SystemExit(0 if "ConditionHost=fixture-home\\n" in unit else 78)
if "--check" in args:
    raise SystemExit(0)
command = args[args.index("--") + 1:]
os.execv("/bin/bash", ["bash", "-c", 'nix "$@"', "bash", *command[1:]])
""",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(source), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    candidate = tmp_path / "candidate"
    (candidate / "home-path/bin").mkdir(parents=True)
    for path, body in (
        (candidate / "home-path/bin/ty", 'echo "ty 99.0.0"'),
        (
            candidate / "activate",
            'echo candidate >> "$TRACE"; ln -sfn "$CANDIDATE" "$PROFILE"; exit 42',
        ),
        (
            tmp_path / "old/activate",
            'echo rollback >> "$TRACE"; ln -sfn "$OLD_GENERATION" "$PROFILE"',
        ),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)
    old_unit = tmp_path / "old/home-files/.config/systemd/user/home-mcp-tunnel.service"
    old_unit.parent.mkdir(parents=True)
    old_condition = "home-host" if preparation == "placeholder-old" else "fixture-home"
    old_unit.write_text(f"[Unit]\nConditionHost={old_condition}\n", encoding="utf-8")
    profile = tmp_path / "profile"
    profile.symlink_to(tmp_path / "old")
    if preparation != "legacy":
        preparer = candidate / "prepare-home-mcp-tunnel-runtimes"
        rc = 43 if preparation == "failed" else 0
        preparer.write_text(f'#!/bin/bash\necho prepare >> "$TRACE"\nexit {rc}\n')
        preparer.chmod(0o755)
    bash_env = tmp_path / "mock.sh"
    bash_env.write_text("""
git() {
    case "$*" in
        *"remote get-url origin") echo https://github.com/jesuserro/workstationkit ;;
        clone*) cp -R "$DOTFILES_SOURCE" "${@: -1}" ;;
        *"rev-parse HEAD") printf '%040d\\n' 0 ;;
        diff*) return 0 ;;
        *) echo "unexpected git: $*" >&2; return 99 ;;
    esac
}
nix() {
    case "$1" in
        flake) return 0 ;;
        build) echo "$CANDIDATE" ;;
        *) echo "unexpected nix: $*" >&2; return 99 ;;
    esac
}
ty() { echo 'ty 0.0.1'; }
readlink() { command readlink -f "$PROFILE"; }
""")
    trace = tmp_path / "trace"
    env = {
        **os.environ,
        "BASH_ENV": str(bash_env),
        "DOTFILES_SOURCE": str(source),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "CANDIDATE": str(candidate),
        "OLD_GENERATION": str(tmp_path / "old"),
        "TRACE": str(trace),
        "PROFILE": str(profile),
    }
    env.pop("WORKSTATIONKIT_ROOT", None)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/maintenance/manual-linux.sh"), "--run"],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    expected_profile = (
        candidate if preparation == "placeholder-old" else tmp_path / "old"
    )
    assert profile.readlink() == expected_profile
    latest = (tmp_path / "state/dotfiles/manual-maintenance/latest.tsv").read_text()
    assert "status=FAIL" in latest
    if preparation == "failed":
        assert result.returncode == 43, result.stdout + result.stderr
        assert trace.read_text() == "prepare\n"
        assert "Home Manager activation skipped" in result.stdout
        assert "phase=prepare-home-mcp-tunnel" in latest and "exit=43" in latest
    elif preparation == "placeholder-old":
        assert result.returncode == 42, result.stdout + result.stderr
        assert trace.read_text() == "prepare\ncandidate\n"
        assert "previous generation recovery refused" in result.stdout
        assert "rollback" not in trace.read_text()
    else:
        assert result.returncode == 42, result.stdout + result.stderr
        expected = (
            "prepare\ncandidate\nrollback\n"
            if preparation == "ready"
            else "candidate\nrollback\n"
        )
        assert trace.read_text() == expected
        assert "previous Home Manager generation reactivated" in result.stdout
        assert "phase=activate" in latest and "exit=42" in latest
    generations = next((tmp_path / "state").rglob("generations.tsv")).read_text()
    assert f"previous_generation={tmp_path / 'old'}" in generations


def test_preflight_no_state_or_git_writes(tmp_path, monkeypatch):
    setup_probes(monkeypatch)
    state = tmp_path / "state"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    repo = tmp_path / "repo"
    before = {
        p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()
    }
    result = preflight.collect(repo, FixtureRunner())
    assert all(r["status"] == "NOOP" for r in result["rows"])
    assert not state.exists()
    assert before == {
        p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()
    }


def test_missing_main_lock_and_nix_fail_honestly(monkeypatch):
    class MissingMain:
        def run(self, args, **kwargs):
            return Result(128, stderr="missing ref")

    assert (
        "cached origin/main unavailable"
        in preflight.collect(ROOT, MissingMain())["error"]
    )

    class MissingLock(FixtureRunner):
        def run(self, args, **kwargs):
            return (
                Result(0, "not json") if "show" in args else super().run(args, **kwargs)
            )

    assert "flake.lock unavailable" in preflight.collect(ROOT, MissingLock())["error"]
    setup_probes(monkeypatch)
    monkeypatch.setattr(preflight, "find_nix", lambda: None)
    result = preflight.collect(ROOT, FixtureRunner())
    assert all(r["status"] == "UNKNOWN" for r in result["rows"])
    assert "Nix unavailable" in result["notes"][0]


def test_infrastructure_package_deltas_remain_visible_after_manual_activation():
    # The diff-closures package names, not executable aliases, must be whitelisted.
    script = (ROOT / "scripts/maintenance/manual-linux.sh").read_text()
    package_case = script.split('case "$package" in', 1)[1].split(")", 1)[0]
    owners = {entry.strip() for entry in package_case.split("|")}
    assert {"cloudflare-cli", "cloudflared", "vercel", "neon", "ruff", "ty"} <= owners
    assert 'emit_event UPDATED "$package" "$before" "$after"' in script
