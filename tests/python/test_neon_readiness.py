"""Neon readiness: fixed categories, no refresh/login/mutation, no leaked output."""

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/neon_readiness.py"
SECRET = "test-only-neon-credential-do-not-print"
BODY = "private-project-name"
spec = importlib.util.spec_from_file_location("neon_readiness", SCRIPT)
n = importlib.util.module_from_spec(spec)
spec.loader.exec_module(n)

FAKE = f"#!{sys.executable}\n" + '''
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
with (here / "calls").open("a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "env": dict(os.environ), "tty": sys.stdin.isatty()}) + "\\n")
if sys.argv[1:] == ["--version"]:
    print((here / "version").read_text())
    raise SystemExit
if (here / "invalid").exists():
    print("PRIVATE_BODY")
elif sys.argv[1] == "projects":
    print(json.dumps([{"name": "PRIVATE_BODY"}]))
else:
    print(json.dumps({"id": "fixture-id", "name": "PRIVATE_BODY"}))
print((here / "stderr").read_text(), file=sys.stderr)
if (here / "hang").exists():
    time.sleep(60)
raise SystemExit(int((here / "code").read_text()))
'''


@pytest.fixture
def host(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    binary = bin_dir / "neon"
    binary.write_text(FAKE.replace("PRIVATE_BODY", BODY))
    binary.chmod(0o755)
    (bin_dir / "version").write_text(n.pinned_version())
    (bin_dir / "stderr").write_text("")
    (bin_dir / "code").write_text("0")
    home = tmp_path / "home"
    (home / ".config/neon").mkdir(parents=True)
    return {"bin": bin_dir, "home": home, "cfg": home / ".config/neon",
            "env": {"PATH": str(bin_dir), "HOME": str(home)}}


def store(host, name="credentials.json", **data):
    data = data or {"type": "oauth", "access_token": SECRET, "refresh_token": SECRET,
                    "expires_at": (time.time() + 3600) * 1000}
    (host["cfg"] / name).write_text(json.dumps(data))


def calls(host):
    log = host["bin"] / "calls"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_offline_status_separates_facts_and_never_calls_the_api(host):
    store(host)
    row = n.cli_status(host["env"], False, 5)
    assert row == {"installed": "YES", "pin": n.pinned_version(), "version": n.pinned_version(),
                   "version_state": "PINNED", "auth": "STORED_UNVERIFIED", "connectivity": "NOT_PROBED",
                   "renewal": "NOT_REQUESTED"}
    assert [c["args"] for c in calls(host)] == [["--version"]]
    assert calls(host)[0]["env"]["HOME"] != str(host["home"])


def test_missing_cli_and_version_drift(host):
    (host["bin"] / "version").write_text("99.0.0")
    assert n.cli_status(host["env"], False, 5)["version_state"] == "DRIFT"
    row = n.cli_status({**host["env"], "PATH": "/nonexistent"}, True, 5)
    assert (row["installed"], row["version"], row["connectivity"]) == ("MISSING", "UNKNOWN", "NOT_PROBED")


def test_probe_is_noninteractive_refresh_blocked_and_scrubbed(host):
    store(host)
    before = {p: p.read_bytes() for p in host["cfg"].iterdir()}
    env = {**host["env"], "NEON_API_HOST": "https://evil.invalid", "NEON_OAUTH_HOST": "https://evil.invalid",
           "GITHUB_TOKEN": SECRET, "NODE_OPTIONS": "--inspect"}
    row = n.cli_status(env, True, 5)
    assert (row["auth"], row["connectivity"]) == ("VERIFIED", "VERIFIED_READONLY")
    call = calls(host)[-1]
    assert call["args"] == ["me", "--output", "json", "--no-analytics"]
    assert call["env"]["CI"] == "1" and call["tty"] is False
    assert call["env"]["NEON_OAUTH_HOST"] == n.REFRESH_BLOCKED
    assert not {"NEON_API_HOST", "GITHUB_TOKEN", "NODE_OPTIONS"} & set(call["env"])
    assert {p: p.read_bytes() for p in host["cfg"].iterdir()} == before


@pytest.mark.parametrize("data,state", [
    ({"type": "oauth", "access_token": SECRET, "expires_at": 1}, "AUTH_EXPIRED"),
    ({"access_token": SECRET}, "AUTH_EXPIRED"),
    ({"access_token": SECRET, "expires_at": True}, "AUTH_EXPIRED"),
])
def test_expired_session_is_reported_without_contacting_neon(host, data, state):
    store(host, **data)
    row = n.cli_status(host["env"], True, 5)
    assert (row["auth"], row["connectivity"]) == (state, "NOT_PROBED")
    assert len(calls(host)) == 1  # --version only


def test_unreadable_store_and_absent_credentials_never_probe(host):
    assert n.cli_status(host["env"], True, 5)["auth"] == "AUTH_REQUIRED"
    (host["cfg"] / "credentials.json").write_text("{")
    assert n.cli_status(host["env"], True, 5)["auth"] == "STORED_UNREADABLE"
    assert all(c["args"] == ["--version"] for c in calls(host))


def test_credential_selection_matches_cli_precedence(host):
    env = host["env"]
    assert n.credential_source({**env, "NEON_API_KEY": SECRET, "NEON_PROFILE": "x"})[0] == "API_KEY_ENV"
    assert n.credential_source({**env, "NEON_PROFILE": "x"})[0] == "PROFILE_UNKNOWN"
    store(host, "credentials.agent.json", type="api_key", api_key=SECRET)
    (host["cfg"] / "profiles.json").write_text(json.dumps({"profiles": {
        "agent": {"credentials": "credentials.agent.json", "label": BODY},
        "ring": {"credentials": "keyring"}, "bad": {"credentials": 3}}}))
    assert n.credential_source({**env, "NEON_PROFILE": "agent"})[0] == "STORED_UNVERIFIED"
    assert n.credential_source({**env, "NEON_PROFILE": "ring"})[0] == "KEYRING_UNVERIFIED"
    assert n.credential_source({**env, "NEON_PROFILE": "bad"})[0] == "PROFILE_UNREADABLE"
    assert n.credential_source({**env, "NEON_PROFILE": "nope"})[0] == "PROFILE_UNKNOWN"
    assert n.credential_source(env)[0] == "AUTH_REQUIRED"
    (host["cfg"] / "profiles.json").write_text("[]")
    assert n.credential_source(env)[0] == "PROFILE_UNREADABLE"


def test_explicit_config_dir_is_exact_and_legacy_is_fallback(host, tmp_path):
    legacy = host["home"] / ".config/neonctl"
    legacy.mkdir()
    (legacy / "credentials.json").write_text("{}")
    assert n.credential_source(host["env"])[0] == "STORED_UNVERIFIED"
    assert n.credential_source({**host["env"], "NEON_CONFIG_DIR": str(tmp_path)})[0] == "AUTH_REQUIRED"


@pytest.mark.parametrize("code,stderr,expected", [
    (0, "", ("VERIFIED", "VERIFIED_READONLY")),
    (None, "", ("UNVERIFIED", "TIMEOUT")),
    (1, "ERROR: Cannot run interactive auth in CI", ("AUTH_REQUIRED", "UNVERIFIED")),
    (1, "Could not reach the Neon authorization server to refresh", ("AUTH_EXPIRED", "UNVERIFIED")),
    (1, "Authentication failed: the Neon API rejected", ("AUTH_REJECTED", "UNVERIFIED")),
    (1, "Could not reach the Neon API.", ("UNVERIFIED", "NETWORK_ERROR")),
    (1, "HTTP 500 " + SECRET, ("UNVERIFIED", "CLI_ERROR")),
])
def test_vendor_output_maps_to_fixed_categories(code, stderr, expected):
    assert n.classify(code, stderr) == expected


def test_probe_timeout_is_bounded(host):
    store(host)
    (host["bin"] / "hang").touch()
    started = time.monotonic()
    row = n.cli_status(host["env"], True, 1)
    assert row["connectivity"] == "TIMEOUT" and time.monotonic() - started < 10


def test_cli_prints_no_body_credential_path_or_stderr(host):
    store(host)
    (host["bin"] / "stderr").write_text(SECRET + " " + BODY)
    (host["bin"] / "code").write_text("1")
    for extra in ([], ["--json"]):
        result = subprocess.run([sys.executable, str(SCRIPT), *extra], env=host["env"],
                                capture_output=True, text=True, timeout=30, check=False)
        assert result.returncode == 0, result.stderr
        output = result.stdout + result.stderr
        assert "HOLD" in output
        for private in (SECRET, BODY, str(host["home"])):
            assert private not in output


def test_gate_requires_both_pinned_version_and_verified_connectivity(host, monkeypatch):
    store(host)
    monkeypatch.setattr(n, "mcp_endpoint", lambda timeout: "REACHABLE")
    assert n.collect(host["env"], True, 5)["cli_gate"] == "VERIFIED"
    (host["bin"] / "version").write_text("99.0.0")
    candidate = n.collect(host["env"], True, 5)
    assert candidate["cli"]["connectivity"] == "VERIFIED_READONLY" and candidate["cli_gate"] == "HOLD"


def test_postgres_is_presence_only(host):
    assert n.postgres_status(host["env"]) == {
        "installed": "MISSING", "auth": "DSN_MISSING", "connectivity": "NOT_PROBED"}
    dsn = host["home"] / ".config/sops-nix/secrets/mcp/postgres_dsn"
    dsn.parent.mkdir(parents=True)
    dsn.write_text(SECRET)
    os.chmod(dsn, 0)  # proves the secret is never opened
    assert n.postgres_status(host["env"])["auth"] == "DSN_PRESENT_UNVERIFIED"


def test_org_specific_probe_and_invalid_success_response(host):
    store(host)
    env = {**host["env"], "NEON_ORG_ID": "org-test"}
    assert n.cli_status(env, True, 5)["connectivity"] == "VERIFIED_READONLY"
    assert calls(host)[-1]["args"] == ["projects", "list", "--org-id", "org-test", "--output", "json", "--no-analytics"]
    (host["bin"] / "invalid").touch()
    row = n.cli_status(env, True, 5)
    assert (row["auth"], row["connectivity"]) == ("UNVERIFIED", "INVALID_RESPONSE")
