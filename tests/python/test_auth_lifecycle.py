"""v1.0.67 auth lifecycle: opt-in native renewal, evidence-based, never a login."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_runtime_health as h
import neon_readiness as n

SECRET = "fixture-private-session-never-report"
NOW = int(time.time())

# One fake for both CLIs. `mode` selects renewal behaviour; a successful refresh
# rewrites the native store (the only mutation) exactly like the real CLI would.
FAKE = f"#!{sys.executable}\n" + '''
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
args = sys.argv[1:]
with (here / "calls").open("a") as log:
    log.write(json.dumps({"args": args, "env": dict(os.environ), "tty": sys.stdin.isatty()}) + "\\n")
if args == ["--version"]:
    print((here / "version").read_text()); raise SystemExit
mode = (here / "mode").read_text() if (here / "mode").exists() else "ok"
store = Path((here / "store").read_text())
if mode == "hang":
    time.sleep(60)
if mode == "ok" and args[0] in ("whoami", "me") and "expired" in (here / "state").read_text():
    data = json.loads(store.read_text())
    key = "expiresAt" if "expiresAt" in data else "expires_at"
    data[key] = int(time.time()) + 3600 if key == "expiresAt" else (int(time.time()) + 3600) * 1000
    store.write_text(json.dumps(data))
if mode == "transient":
    print("Could not reach the Neon authorization server to refresh the stored session: fetch failed", file=sys.stderr); raise SystemExit(1)
if mode == "dead":
    print("The Neon authorization server rejected the stored session: invalid_grant", file=sys.stderr)
    print("Run `neon login --profile DEFAULT` to sign in again.", file=sys.stderr); raise SystemExit(1)
if mode == "weird":
    print("something else went wrong", file=sys.stderr); raise SystemExit(1)
if args[0] == "whoami":
    print(json.dumps({"username": "private-user", "team": {"id": "team_fixture", "slug": "fixture"}}))
elif args[:2] == ["project", "inspect"]:
    print(json.dumps({"id": "prj_fixture", "name": "site", "owner": {"slug": "fixture"}, "accountId": "team_fixture"}))
else:
    print(json.dumps({"id": "fixture-id"}))
'''


@pytest.fixture
def host(tmp_path):
    binary = tmp_path / "bin"
    binary.mkdir()
    for name in ("vercel", "neon", "cursor-agent", "codex", "claude", "opencode"):
        (binary / name).write_text(FAKE)
        (binary / name).chmod(0o755)
    (binary / "version").write_text(h.pin("vercel"))
    home = tmp_path / "home"
    return binary, home, {"PATH": str(binary), "HOME": str(home), "VERCEL_TOKEN": SECRET}


def vercel_store(host, **fields):
    path = host[1] / ".local/share/com.vercel.cli/auth.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"token": SECRET, "refreshToken": SECRET, "expiresAt": NOW - 3600, **fields}
    path.write_text(json.dumps({k: v for k, v in data.items() if v is not None}))
    path.chmod(0o600)
    (host[0] / "store").write_text(str(path))
    (host[0] / "state").write_text("expired" if data.get("expiresAt", NOW) <= NOW else "valid")
    return path


def neon_store(host, **fields):
    path = host[1] / ".config/neon/credentials.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"type": "oauth", "access_token": SECRET, "refresh_token": SECRET,
            "expires_at": (NOW - 3600) * 1000, **fields}
    path.write_text(json.dumps({k: v for k, v in data.items() if v is not None}))
    (host[0] / "store").write_text(str(path))
    (host[0] / "state").write_text("expired" if (data.get("expires_at") or 0) / 1000 <= NOW else "valid")
    (host[0] / "version").write_text(n.pinned_version())
    return path


def calls(host):
    log = host[0] / "calls"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def non_version(host):
    return [c for c in calls(host) if c["args"] != ["--version"]]


def vercel(host, renew=False, scope="fixture", timeout=5):
    return h.cli("vercel", host[2], True, timeout, scope, "site", renew)


def neon(host, renew=False, timeout=5):
    return n.cli_status(host[2], True, timeout, renew)


# ---------------------------------------------------------------- Vercel


def test_vercel_expired_snapshot_is_expired_not_login_and_default_never_refreshes(host):
    path = vercel_store(host)
    before = path.read_bytes()
    row = vercel(host)
    assert row["auth"] == "AUTH_EXPIRED" and row["recovery"] == "RENEW_AVAILABLE"
    assert row["renewal"] == "NOT_REQUESTED" and row["gate"] == "HOLD"
    assert non_version(host) == [] and path.read_bytes() == before
    assert SECRET not in json.dumps(row)


def test_vercel_expired_without_refresh_token_is_login_required_and_never_runs(host):
    vercel_store(host, refreshToken=None)
    row = vercel(host, renew=True)
    assert row["recovery"] == "LOGIN_REQUIRED" and row["renewal"] == "LOGIN_REQUIRED"
    assert row["gate"] == "HOLD" and non_version(host) == []


def test_vercel_renew_success_needs_verified_identity_and_later_expiry(host):
    path = vercel_store(host)
    row = vercel(host, renew=True)
    assert row["renewal"] == "RENEWED"
    assert row["session"]["state"] == "EXPIRED" and row["session_after"]["state"] == "VALID"
    assert row["session_after"]["expires_at"] > row["session"]["expires_at"]
    assert row["auth"] == "VERIFIED" and row["execution"] == "VERIFIED_READONLY" and row["gate"] == "PASS"
    renew_call = non_version(host)[0]
    assert renew_call["args"][:2] == ["whoami", "--json"]
    assert "--non-interactive" in renew_call["args"]
    assert renew_call["args"][renew_call["args"].index("--scope") + 1] == "fixture"
    assert renew_call["args"][renew_call["args"].index("--global-config") + 1] == str(path.parent)
    assert "login" not in json.dumps([c["args"] for c in calls(host)])
    assert not renew_call["tty"] and renew_call["env"]["BROWSER"] == "/bin/false"
    assert "VERCEL_TOKEN" not in renew_call["env"]
    assert SECRET not in json.dumps(row) and "private-user" not in json.dumps(row)
    assert len([c for c in non_version(host) if c["args"][0] == "whoami"]) == 2  # renew + snapshot identity


def test_vercel_identity_without_expiry_advance_is_unproven_not_renewed(host):
    vercel_store(host)
    (host[0] / "state").write_text("valid")  # fake leaves the store untouched
    assert vercel(host, renew=True)["renewal"] == "UNPROVEN"


@pytest.mark.parametrize("mode,renewal,recovery", [
    ("dead", "LOGIN_REQUIRED", "LOGIN_REQUIRED"),
    ("transient", "TRANSIENT_FAILURE", "RENEW_AVAILABLE"),
    ("weird", "FAILED_UNCLASSIFIED", "RENEW_AVAILABLE"),
])
def test_vercel_failures_are_classified_once_with_no_retry(host, mode, renewal, recovery):
    path = vercel_store(host)
    before = path.read_bytes()
    (host[0] / "mode").write_text(mode)
    row = vercel(host, renew=True)
    assert row["renewal"] == renewal and row["recovery"] == recovery
    assert row["auth"] == "AUTH_EXPIRED" and row["gate"] == "HOLD"
    assert len(non_version(host)) == 1 and path.read_bytes() == before
    assert SECRET not in json.dumps(row)


def test_vercel_renew_timeout_is_transient_bounded_and_reaped(host):
    vercel_store(host)
    (host[0] / "mode").write_text("hang")
    started = time.monotonic()
    row = vercel(host, renew=True, timeout=1)
    assert time.monotonic() - started < 20
    result = row["probes"]["renewal"]
    assert row["renewal"] == "TRANSIENT_FAILURE" and result["timed_out"]
    with pytest.raises(ProcessLookupError):
        os.kill(result["pid"], 0)
    assert len(non_version(host)) == 1


def test_vercel_renew_requires_explicit_scope_and_valid_session_is_not_renewed(host):
    vercel_store(host)
    row = vercel(host, renew=True, scope="")
    assert row["execution"] == "SCOPE_PROJECT_REQUIRED" and row["renewal"] == "NOT_ATTEMPTED"
    assert non_version(host) == []
    vercel_store(host, expiresAt=NOW + 86400)
    row = vercel(host, renew=True)
    assert row["renewal"] == "NOT_NEEDED" and row["gate"] == "PASS"
    assert [c["args"][0] for c in non_version(host)] == ["whoami", "project"]  # snapshot reads only


# ------------------------------------------------------------------ Neon


def test_neon_default_and_probe_do_not_refresh_and_distinguish_recovery(host):
    path = neon_store(host)
    before = path.read_bytes()
    row = neon(host)
    assert row["auth"] == "AUTH_EXPIRED" and row["recovery"] == "RENEW_AVAILABLE"
    assert row["renewal"] == "NOT_REQUESTED" and non_version(host) == [] and path.read_bytes() == before
    neon_store(host, refresh_token=None)
    assert neon(host)["recovery"] == "LOGIN_REQUIRED"


def test_neon_renew_success_uses_production_oauth_host_and_proves_expiry(host):
    neon_store(host)
    row = neon(host, renew=True)
    assert row["renewal"] == "RENEWED"
    assert row["session_after"]["expires_at"] > row["session"]["expires_at"]
    assert row["auth"] == "VERIFIED" and row["connectivity"] == "VERIFIED_READONLY"
    call = non_version(host)[0]
    assert call["args"] == ["me", "--output", "json", "--no-analytics"]
    assert "NEON_OAUTH_HOST" not in call["env"] and call["env"]["BROWSER"] == "/bin/false"
    assert not call["tty"] and len(non_version(host)) == 1
    assert "login" not in json.dumps([c["args"] for c in calls(host)])
    assert SECRET not in json.dumps(row)


def test_neon_valid_session_keeps_refresh_blocked_even_with_renew(host):
    neon_store(host, expires_at=(NOW + 86400) * 1000)
    row = neon(host, renew=True)
    call = non_version(host)[0]
    assert row["renewal"] == "NOT_NEEDED" and row["connectivity"] == "VERIFIED_READONLY"
    assert call["env"]["NEON_OAUTH_HOST"] == n.REFRESH_BLOCKED


@pytest.mark.parametrize("mode,renewal,recovery", [
    ("dead", "LOGIN_REQUIRED", "LOGIN_REQUIRED"),
    ("transient", "TRANSIENT_FAILURE", "RENEW_AVAILABLE"),
    ("weird", "FAILED_UNCLASSIFIED", "RENEW_AVAILABLE"),
])
def test_neon_failure_is_classified_once_and_not_reported_renewed(host, mode, renewal, recovery):
    path = neon_store(host)
    before = path.read_bytes()
    (host[0] / "mode").write_text(mode)
    row = neon(host, renew=True)
    assert row["renewal"] == renewal and row["recovery"] == recovery
    assert row["auth"] == "AUTH_EXPIRED" and row["connectivity"] == "NOT_PROBED"
    assert len(non_version(host)) == 1 and path.read_bytes() == before


def test_neon_timeout_is_transient_and_gate_stays_hold(host):
    neon_store(host)
    (host[0] / "mode").write_text("hang")
    row = neon(host, renew=True, timeout=1)
    assert row["renewal"] == "TRANSIENT_FAILURE" and len(non_version(host)) == 1
    assert n.collect(host[2], True, 1, True)["cli_gate"] == "HOLD"


def test_neon_renew_without_refresh_token_never_runs_cli(host):
    neon_store(host, refresh_token=None)
    row = neon(host, renew=True)
    assert row["renewal"] == "LOGIN_REQUIRED" and non_version(host) == []


def test_neon_api_key_and_unreadable_store_are_not_renewal_targets(host):
    row = n.cli_status({**host[2], "NEON_API_KEY": SECRET}, True, 5, True)
    assert row["renewal"] == "NOT_APPLICABLE"
    assert SECRET not in json.dumps(row)


# --------------------------------------------------------------- wiring


def test_renew_flag_is_opt_in_and_make_wires_it():
    mk = (ROOT / "versions.mk").read_text()
    assert "$(filter 1,$(RENEW)),--renew" in mk and mk.count("--renew") == 2
    text = (ROOT / "scripts/agent_runtime_health.py").read_text()
    assert 'args.probe or args.renew' in text


def test_collect_default_probe_never_renews(host):
    vercel_store(host)
    neon_store(host)
    result = h.collect(host[2], probe=True, timeout=3, scope="fixture", project="site")
    assert result["runtimes"]["vercel"]["renewal"] == "NOT_REQUESTED"
    assert result["runtimes"]["neon"]["renewal"] == "NOT_REQUESTED"
    assert non_version(host) == []
