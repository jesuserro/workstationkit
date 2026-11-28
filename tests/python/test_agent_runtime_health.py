"""Runtime evidence contracts: no network, real auth, TTY or model execution."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_runtime_health as h

SECRET = "fixture-private-session-never-report"
FAKE = f"#!{sys.executable}\n" + '''
import json, os, sys, time
from pathlib import Path
base = Path(__file__).parent
args = sys.argv[1:]
with (base / 'calls').open('a') as f:
    f.write(json.dumps({'args':args, 'env':dict(os.environ), 'tty':sys.stdin.isatty()})+'\\n')
if args == ['--version']:
    print((base / 'version').read_text())
elif (base / 'hang').exists():
    time.sleep(60)
else:
    print((base / ('project' if args[:2] == ['project', 'inspect'] else 'auth')).read_text())
    print('fixture-private-session-never-report', file=sys.stderr)
    if (base / 'fail').exists(): sys.exit(1)
'''


@pytest.fixture
def host(tmp_path):
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in h.TOOLS.values():
        executable = binary / name
        executable.write_text(FAKE)
        executable.chmod(0o755)
    (binary / "version").write_text(h.pin("vercel"))
    (binary / "auth").write_text(json.dumps({"username": "private-user", "team": {"id": "team_fixture", "slug": "fixture"}}))
    (binary / "project").write_text(json.dumps({"id": "prj_fixture", "name": "site", "accountId": "team_fixture"}))
    home = tmp_path / "home"
    for path, data in ((".config/cursor/auth.json", {"accessToken": SECRET, "refreshToken": SECRET}),
                       (".local/share/com.vercel.cli/auth.json", {"token": SECRET, "refreshToken": SECRET})):
        credential = home / path
        credential.parent.mkdir(parents=True)
        credential.write_text(json.dumps(data))
        credential.chmod(0o600)
    return binary, home, {"PATH": str(binary), "HOME": str(home),
                          "CURSOR_API_KEY": SECRET, "VERCEL_TOKEN": SECRET, "CONTROL_PLANE_API_KEY": SECRET,
                          "CURSOR_API_ENDPOINT": "https://invalid.example"}


def calls(binary):
    path = binary / "calls"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def check(host, tool="vercel", probe=True, timeout=5, scope="fixture", project="site"):
    return h.cli(tool, host[2], probe, timeout, scope, project)


def test_vercel_success_scope_identity_and_secret_suppression(host):
    row = check(host)
    assert row["gate"] == "PASS" and row["execution"] == "VERIFIED_READONLY"
    assert row["probes"]["auth"]["pid"] != row["probes"]["project"]["pid"]
    assert row["probes"]["project"]["exit_code"] == 0
    assert SECRET not in json.dumps(row) and "private-user" not in json.dumps(row)
    for call in calls(host[0]):
        assert not call["tty"]
        assert not {"VERCEL_TOKEN", "CURSOR_API_KEY", "CURSOR_API_ENDPOINT", "CONTROL_PLANE_API_KEY"} & call["env"].keys()
        assert SECRET not in json.dumps(call)
        if call["args"] != ["--version"]:
            assert call["args"][call["args"].index("--scope") + 1] == "fixture"
            assert "--non-interactive" in call["args"]
            assert "--global-config" in call["args"]
            assert not Path(call["args"][-1]).exists()  # temporary session removed


def test_offline_missing_auth_and_no_scope_do_not_contact_service(host):
    assert check(host, probe=False)["execution"] == "NOT_PROBED"
    assert [c["args"] for c in calls(host[0])] == [["--version"]]
    assert check(host, scope="")["execution"] == "SCOPE_PROJECT_REQUIRED"
    (host[1] / ".local/share/com.vercel.cli/auth.json").unlink()
    assert check(host)["auth"] == "AUTH_REQUIRED"
    assert all(c["args"] == ["--version"] for c in calls(host[0]))


@pytest.mark.parametrize("scope", ["--token", "x\nsecret", "$(touch sentinel)", "x/y"])
def test_target_is_data_never_shell_or_option(host, scope):
    assert check(host, scope=scope)["gate"] == "HOLD"
    assert len(calls(host[0])) == 1


@pytest.mark.parametrize("body", [{}, {"id": "other", "name": "site", "accountId": "wrong"},
                                  {"id": "prj_fixture", "name": "wrong", "accountId": "team_fixture"}])
def test_project_response_requires_matching_identity_and_scope(host, body):
    (host[0] / "project").write_text(json.dumps(body))
    assert check(host)["execution"] == "TARGET_UNVERIFIED"
    assert check(host)["gate"] == "HOLD"


def test_private_snapshot_cannot_refresh_or_modify_original(host):
    credential = host[1] / ".local/share/com.vercel.cli/auth.json"
    before, stat = credential.read_bytes(), credential.stat()
    with h.session_snapshot("vercel", host[2]) as (_, directory, usable):
        assert usable
        data = json.loads((directory / "auth.json").read_text())
        assert data == {"token": SECRET}
        assert (directory / "auth.json").stat().st_mode & 0o777 == 0o600
        (directory / "auth.json").write_text("changed")
    assert credential.read_bytes() == before
    assert credential.stat().st_mtime_ns == stat.st_mtime_ns
    assert credential.stat().st_mode == stat.st_mode


def test_timeout_exact_owned_pid_and_exit_code(host):
    (host[0] / "hang").touch()
    row = check(host, timeout=1)
    result = row["probes"]["auth"]
    assert row["gate"] == "HOLD" and result["timed_out"]
    assert result["exit_code"] == -9
    with pytest.raises(ProcessLookupError):
        os.kill(result["pid"], 0)
    assert SECRET not in json.dumps(row)


def test_cursor_zero_exit_without_identity_is_not_pass(host):
    (host[0] / "auth").write_text(json.dumps({"status": "authenticated", "isAuthenticated": True,
                                              "message": "Logged in (unable to fetch user details)"}))
    row = check(host, "cursor")
    assert row["gate"] == "UNKNOWN" and row["auth"] == "STORED_UNVERIFIED"
    (host[0] / "auth").write_text(json.dumps({"status": "unauthenticated", "isAuthenticated": False}))
    assert check(host, "cursor")["gate"] == "HOLD"


def test_cursor_account_success_does_not_claim_neon_or_quota(host):
    (host[0] / "auth").write_text(json.dumps({"status": "authenticated", "isAuthenticated": True,
                                              "userInfo": {"email": "private@example.invalid"}}))
    row = check(host, "cursor")
    assert row["gate"] == "PASS" and row["quota"] == "UNKNOWN"
    assert "private@example" not in json.dumps(row)
    assert calls(host[0])[-1]["args"] == ["status", "--format", "json"]


def test_version_drift_bad_output_and_missing_path(host):
    (host[0] / "version").write_text("99.0.0")
    assert check(host)["version_state"] == "DRIFT"
    assert check(host)["gate"] == "HOLD"
    (host[0] / "version").write_text(SECRET)
    row = check(host, probe=False)
    assert row["version"] == "UNKNOWN" and SECRET not in json.dumps(row)
    assert h.cli("vercel", {"PATH": "/missing"}, False, 1, "", "")["gate"] == "HOLD"


@pytest.mark.parametrize("provider", ["opencode-go", "opencode"])
def test_go_checks_exact_provider_without_refresh_or_generation(host, provider):
    credential = host[1] / ".local/share/opencode/auth.json"
    credential.parent.mkdir(parents=True)
    credential.write_text(json.dumps({provider: {"type": "api", "key": SECRET}}))
    row = check(host, "go")
    assert h.TOOLS["go"] == "opencode"
    assert row["auth"] == "CREDENTIAL_AVAILABLE" and row["execution"] == "NOT_PROBED"
    assert row["gate"] == "UNKNOWN" and row["quota"] == "UNKNOWN"
    assert [c["args"] for c in calls(host[0])] == [["--version"]]
    assert SECRET not in json.dumps(row)


def test_dc_manager_unavailable_is_sanitized_hold(host):
    source = host[0] / "systemctl"
    source.write_text(f'#!{sys.executable}\nimport sys\nprint({SECRET!r},file=sys.stderr)\nsys.exit(1)\n')
    source.chmod(0o755)
    row = h.dc_status(host[2], True, 1)
    assert row["gate"] == "HOLD" and row["manager"] == "UNAVAILABLE"
    assert SECRET not in json.dumps(row)


@pytest.mark.parametrize("active,reload,ready,gate", [("active", "no", "200", "UNKNOWN"),
    ("active", "yes", "200", "HOLD"), ("failed", "no", "200", "HOLD"), ("active", "no", "503", "HOLD")])
def test_dc_local_ready_is_not_plugin_evidence(host, monkeypatch, active, reload, ready, gate):
    monkeypatch.setattr(h.shutil, "which", lambda *args, **kwargs: "systemctl")
    monkeypatch.setattr(h, "run", lambda *args, **kwargs: ({"state": "OK"},
        f"LoadState=loaded\nActiveState={active}\nSubState=running\nResult=success\nNRestarts=2\nMainPID=0\nNeedDaemonReload={reload}\nConditionResult=yes\n", ""))
    monkeypatch.setattr(h, "http_status", lambda *args: ready)
    row = h.dc_status(host[2], True, 1)
    assert row["gate"] == gate and row["auth"] == "TUNNEL_UNVERIFIED"
    assert row["unit"]["NRestarts"] == 2


def test_hm_preserves_native_stores_and_maintenance_uses_common_report():
    nix = (ROOT / "nix/modules/workstation.nix").read_text()
    assert 'home.sessionVariables.AGENT_CLI_CREDENTIAL_STORE = "file"' in nix
    assert "auth.json" not in nix
    maintenance = (ROOT / "scripts/maintenance/manual-linux.sh").read_text()
    assert 'probe_args=(--probe --json --timeout 5)' in maintenance
    assert 'probe_args+=(--renew)' in maintenance
    assert '"$TOOLS_DIR/agent_runtime_health.py" --json --timeout 3' in maintenance
    assert '"$TOOLS_DIR/neon_readiness.py" --probe' not in maintenance
    source = (ROOT / "scripts/agent_runtime_health.py").read_text()
    assert "pgrep" not in source and "shell=True" not in source


def test_cli_without_tty_has_fixed_output_and_does_not_login(tmp_path):
    result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/agent_runtime_health.py"), "--json"],
        env={"HOME": str(tmp_path), "PATH": "/missing"}, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=5, check=False)
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["gate"] == "HOLD"
    assert payload["policy"] == "READ_ONLY_NO_MODEL_EXECUTION"


def test_cursor_snapshot_has_no_real_refresh_capability(host):
    original = host[1] / ".config/cursor/auth.json"
    before = original.read_bytes(), original.stat().st_mtime_ns
    with h.session_snapshot("cursor", host[2]) as (_, directory, usable):
        assert usable
        snapshot = json.loads((directory / "auth.json").read_text())
        assert snapshot["accessToken"] == SECRET
        assert snapshot["refreshToken"] != SECRET
        assert snapshot["refreshToken"] == "runtime-health-refresh-disabled"
    assert (original.read_bytes(), original.stat().st_mtime_ns) == before


def test_domain_project_name_and_opencode_native_version(host):
    (host[0] / "project").write_text(json.dumps({"id": "prj_fixture", "name": "jesuserro.com", "accountId": "team_fixture"}))
    assert check(host, project="jesuserro.com")["gate"] == "PASS"
    assert h.version_value("opencode v2.3.0\n") == "2.3.0"


@pytest.mark.parametrize("ownership,gate", [
    ({"owner": {"name": "Fixture owner", "slug": "jesus-erro"}}, "PASS"),
    ({"owner": {"slug": "other"}}, "HOLD"),
    ({"owner": {"slug": "jesus-erro"}, "accountId": "team_fixture"}, "PASS"),
    ({"owner": {"slug": "jesus-erro"}, "accountId": "wrong"}, "HOLD"),
    ({"owner": {"slug": "other"}, "accountId": "team_fixture"}, "HOLD"),
    ({"owner": {"slug": None}, "accountId": "team_fixture"}, "HOLD"),
    ({"owner": {"slug": "jesus-erro"}, "accountId": None}, "HOLD"),
    ({}, "HOLD"),
])
@pytest.mark.parametrize("scope", ["jesus-erro", "team_fixture", "other"])
def test_vercel_director_response_shape_and_conflicting_ownership(host, ownership, gate, scope):
    # Actual host response shapes, with synthetic IDs and identity only.
    (host[0] / "auth").write_text(json.dumps({
        "username": "private-user", "team": {"id": "team_fixture", "slug": "jesus-erro"},
    }))
    (host[0] / "project").write_text(json.dumps({
        "id": "prj_fixture", "name": "jesuserro.com", **ownership,
    }))
    row = check(host, scope=scope, project="jesuserro.com")
    expected = "HOLD" if scope == "other" else gate
    assert row["gate"] == expected
    assert row["execution"] == ("VERIFIED_READONLY" if expected == "PASS" else "TARGET_UNVERIFIED")


def test_home_defaults_and_dc_file_store_are_scoped_to_home():
    home = (ROOT / "nix/hosts/home-wsl.nix").read_text()
    office = (ROOT / "nix/hosts/office-wsl.nix").read_text()
    shared = (ROOT / "nix/modules/workstation.nix").read_text()
    assert 'DOTFILES_VERCEL_SCOPE = lib.mkDefault "jesus-erro"' in home
    assert 'DOTFILES_VERCEL_PROJECT = lib.mkDefault "jesuserro.com"' in home
    assert 'systemd.user.services.home-mcp-tunnel.Service.Environment' in home
    assert '"AGENT_CLI_CREDENTIAL_STORE=file"' in home
    for selector in ("DOTFILES_VERCEL_SCOPE", "DOTFILES_VERCEL_PROJECT"):
        assert f'"{selector}=${{config.home.sessionVariables.{selector}}}"' in home
        assert selector not in office and selector not in shared


def test_pi_go_credentials_are_not_native_opencode_evidence(host):
    credential = host[1] / ".pi/agent/auth.json"
    credential.parent.mkdir(parents=True)
    credential.write_text(json.dumps({"opencode-go": {"type": "api_key", "key": SECRET}}))
    row = check(host, "go")
    assert row["auth"] == "AUTH_REQUIRED"
    assert row["execution"] == "NOT_PROBED" and row["gate"] == "HOLD"
    assert SECRET not in json.dumps(row)


def test_go_malformed_store_is_not_available(host):
    credential = host[1] / ".local/share/opencode/auth.json"
    credential.parent.mkdir(parents=True)
    credential.write_text("invalid-json")
    row = check(host, "go")
    assert row["auth"] == "PROVIDER_UNVERIFIED" and row["gate"] == "HOLD"


def test_binary_falls_back_to_home_local_bin_when_path_is_stale(host):
    binary, home, env = host
    local = home / ".local/bin"
    local.mkdir(parents=True)
    (local / "cursor-agent").symlink_to(binary / "cursor-agent")
    stale = {**env, "PATH": "/nonexistent"}
    assert h.find_binary("cursor-agent", stale) == str(local / "cursor-agent")
    assert h.cli("cursor", stale, False, 3, "", "")["path"] == "PRESENT"
    assert h.find_binary("cursor-agent", {"PATH": "/nonexistent"}) is None


def test_selectors_read_current_hm_session_file_as_text_only(host):
    _, home, env = host
    session = home / ".nix-profile/etc/profile.d/hm-session-vars.sh"
    session.parent.mkdir(parents=True)
    session.write_text('export DOTFILES_VERCEL_PROJECT="site.com"\nexport DOTFILES_VERCEL_SCOPE="team-x"\n'
                       'export DOTFILES_VERCEL_BAD="$(touch pwned)"\n')
    assert h.hm_selector("DOTFILES_VERCEL_SCOPE", env) == "team-x"
    assert h.hm_selector("DOTFILES_VERCEL_PROJECT", env) == "site.com"
    assert h.hm_selector("DOTFILES_VERCEL_BAD", env) == ""
    assert h.hm_selector("DOTFILES_VERCEL_SCOPE", {"HOME": str(home / "none")}) == ""
    assert not (home / "pwned").exists()


def test_binary_falls_back_to_home_manager_profile_when_path_is_stale(host):
    binary, home, env = host
    profile = home / ".nix-profile/bin"
    profile.mkdir(parents=True)
    (profile / "vercel").symlink_to(binary / "cursor-agent")
    (profile / "neon").symlink_to(binary / "cursor-agent")
    stale = {**env, "PATH": "/nonexistent"}
    assert h.find_binary("vercel", stale) == str(profile / "vercel")
    assert h.neon.find_binary("neon", stale) == str(profile / "neon")
    assert h.find_binary("vercel", {"PATH": "/nonexistent"}) is None


def _stub(directory, label):
    """Real executable that records only its own label and argv (no network, no auth)."""
    directory.mkdir(parents=True, exist_ok=True)
    stub = directory / "neon"
    stub.write_text(f"#!{sys.executable}\n"
                    "import sys\n"
                    f"open({str(directory / 'calls')!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                    f"print({h.neon.pinned_version()!r} if sys.argv[1:] == ['--version'] else 'unexpected')\n")
    stub.chmod(0o755)
    return stub


def _snapshot(root):
    return sorted((str(p), p.read_bytes()) for p in root.rglob("*") if p.is_file() and p.name != "calls")


@pytest.mark.parametrize("layers, winner", [
    (("path", "local", "profile"), "path"),
    (("local", "profile"), "local"),
    (("profile",), "profile"),
])
def test_neon_lookup_precedence_executes_the_winning_stub(tmp_path, layers, winner):
    home = tmp_path / "home"
    dirs = {"path": tmp_path / "explicit", "local": home / ".local/bin", "profile": home / ".nix-profile/bin"}
    for layer in layers:
        _stub(dirs[layer], layer)
    env = {"PATH": f"{tmp_path / 'empty'}:{dirs['path']}", "HOME": str(home)}
    expected = str(dirs[winner] / "neon")
    assert h.neon.find_binary("neon", env) == expected
    assert h.find_binary("neon", env) == expected
    before = _snapshot(home)
    for report in (h.neon.cli_status(env, False, 5)["version_state"],
                   h.collect(env, False, 5)["runtimes"]["neon"]["version_state"]):
        assert report == "PINNED"  # the real stub ran and printed the pin
    for layer in layers:
        ran = (dirs[layer] / "calls").exists()
        assert ran == (layer == winner)
        if ran:
            assert set((dirs[layer] / "calls").read_text().split("\n")) == {"--version", ""}
    assert _snapshot(home) == before


def test_neon_profile_fallback_is_offline_without_credential_mutation(tmp_path, monkeypatch):
    home = tmp_path / "home"
    _stub(home / ".nix-profile/bin", "profile")
    credentials = home / ".config/neonctl/credentials.json"
    credentials.parent.mkdir(parents=True)
    credentials.write_text(json.dumps({"access_token": SECRET, "refresh_token": SECRET}))
    credentials.chmod(0o600)
    before = (credentials.read_bytes(), credentials.stat().st_mtime_ns)
    monkeypatch.setattr(h.urllib.request, "build_opener", lambda *a, **k: pytest.fail("network"))
    env = {"PATH": "/nonexistent", "HOME": str(home), "NEON_API_KEY": SECRET}
    row = h.neon.cli_status(env, False, 5)
    assert row["installed"] == "YES" and row["connectivity"] == "NOT_PROBED"
    assert row["renewal"] == "NOT_REQUESTED"
    assert SECRET not in json.dumps(row)
    assert (credentials.read_bytes(), credentials.stat().st_mtime_ns) == before
    assert (home / ".nix-profile/bin/calls").read_text() == "--version\n"


@pytest.mark.parametrize("env", [{}, {"PATH": ""}, {"HOME": ""}, {"PATH": "/nonexistent", "HOME": ""}])
def test_missing_home_or_path_is_safe(env):
    assert h.neon.find_binary("neon", env) is None
    assert h.find_binary("neon", env) is None
    assert h.neon.cli_status(env, False, 5)["installed"] == "MISSING"
