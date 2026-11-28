#!/usr/bin/env python3
"""Neon readiness: installed, version, auth and connectivity as separate facts.

Default mode is offline: it checks file presence and runs `neon --version`.
`--probe` adds one bounded read-only API request and one unauthenticated MCP
discovery request. Nothing logs in, refreshes tokens, opens a browser or mutates
Neon, except explicit `--renew`: one bounded native `me` that lets the CLI refresh
its own expired stored session (never a login); response bodies, account data, paths and credentials are never printed.
"""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = ROOT / "nix/pkgs/neon-cli.nix"
MCP_METADATA = "https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp"
# A refresh would rotate the stored OAuth session. Nothing listens here, so the
# CLI cannot present a refresh token to the real authorization server.
REFRESH_BLOCKED = "http://127.0.0.1:9"
PASS_ENV = ("PATH", "HOME", "XDG_CONFIG_HOME", "NEON_CONFIG_DIR", "NEONCTL_CONFIG_DIR",
            "NEON_PROFILE", "NEON_API_KEY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
            "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")
STDERR_LIMIT = 65536


def pinned_version():
    match = re.search(r'(?m)^  version = "([0-9.]+)";', PIN.read_text())
    return match[1] if match else "unknown"


def child_environment(env, renew=False):
    # NEON_API_HOST/NEON_OAUTH_HOST overrides are dropped: a credential must only
    # ever reach the CLI's built-in production API host. Only an explicit renewal
    # leaves the production OAuth host reachable so the CLI may refresh itself.
    child = {k: env[k] for k in PASS_ENV if env.get(k)}
    child.update(CI="1", NO_COLOR="1", NO_UPDATE_NOTIFIER="1", DO_NOT_TRACK="1",
                 BROWSER="/bin/false", NO_OPEN_BROWSER="1")
    if not renew:
        child["NEON_OAUTH_HOST"] = REFRESH_BLOCKED
    return child


def run_cli(binary, args, env, timeout):
    """Return status and bounded diagnostics; validate successful JSON privately."""
    with tempfile.TemporaryDirectory(prefix="neon-readiness-") as cwd, \
            tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        wants_version = args == ["--version"]
        if wants_version:  # no credential, profile or real HOME is needed
            env = {"PATH": env.get("PATH", ""), "HOME": cwd, "CI": "1",
                   "NO_COLOR": "1", "NO_UPDATE_NOTIFIER": "1", "DO_NOT_TRACK": "1"}
        process = subprocess.Popen(
            [binary, *args], cwd=cwd, env=env,
            stdin=subprocess.DEVNULL, stdout=out,
            stderr=err, start_new_session=True,
        )
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:  # reap only this probe's own process group
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            process.wait()
        if not wants_version and code == 0:
            out.seek(0)
            try:
                raw = out.read(1024 * 1024 + 1)
                if len(raw) > 1024 * 1024:
                    raise ValueError("response too large")
                data = json.loads(raw)
                if args[0] == "me":
                    valid = isinstance(data, dict) and isinstance(data.get("id"), str) and bool(data["id"])
                else:
                    rows = data.get("projects") if isinstance(data, dict) else data
                    valid = isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
                if not valid:
                    raise ValueError("unexpected response shape")
            except (ValueError, UnicodeError, TypeError):
                return 1, "INVALID_READ_RESPONSE"
        stream = out if wants_version else err
        stream.seek(0)
        return code, stream.read(STDERR_LIMIT).decode(errors="replace")


def config_file(name, env):
    """Mirror the CLI: explicit directory is exact, otherwise neon then legacy neonctl."""
    explicit = env.get("NEON_CONFIG_DIR", "").strip() or env.get("NEONCTL_CONFIG_DIR", "").strip()
    if explicit:
        return Path(explicit) / name
    base = Path(env.get("XDG_CONFIG_HOME", "").strip() or Path(env.get("HOME", "")) / ".config")
    legacy = base / "neonctl" / name
    current = base / "neon" / name
    return legacy if legacy.exists() and not current.exists() else current


def credential_source(env):
    """Return (state, path). Presence only: the credentials file is not opened here."""
    if env.get("NEON_API_KEY", "").strip():
        return "API_KEY_ENV", None
    profile = env.get("NEON_PROFILE", "").strip() or "DEFAULT"
    profiles_path = config_file("profiles.json", env)
    path = config_file("credentials.json", env)
    if profiles_path.exists():
        try:
            entry = json.loads(profiles_path.read_text())["profiles"].get(profile)
            pointer = entry["credentials"] if entry is not None else None
            if pointer is not None and not isinstance(pointer, str):
                raise TypeError("credentials pointer")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return "PROFILE_UNREADABLE", None
        if pointer == "keyring":
            return "KEYRING_UNVERIFIED", None
        if pointer is not None:
            path = profiles_path.parent / pointer
        elif profile != "DEFAULT":
            return "PROFILE_UNKNOWN", None
    elif profile != "DEFAULT":
        return "PROFILE_UNKNOWN", None
    return ("STORED_UNVERIFIED", path) if path.is_file() else ("AUTH_REQUIRED", None)


def session_lifecycle(path, margin, now=None):
    """Token-free facts: state, expiry (epoch seconds) and refresh-token presence."""
    unreadable = {"state": "STORED_UNREADABLE", "expires_at": None, "refresh": "UNKNOWN"}
    try:
        data = json.loads(path.read_text())
        if data.get("type") == "api_key":
            return {"state": "USABLE", "expires_at": None, "refresh": "NOT_APPLICABLE"}
        expires = data.get("expires_at")
        refresh = "PRESENT" if isinstance(data.get("refresh_token"), str) and data["refresh_token"] else "ABSENT"
    except (OSError, ValueError, AttributeError):
        return unreadable
    if isinstance(expires, bool) or not isinstance(expires, (int, float)):
        return {"state": "AUTH_EXPIRED", "expires_at": None, "refresh": refresh}
    now = time.time() if now is None else now
    state = "USABLE" if expires / 1000 > now + margin else "AUTH_EXPIRED"
    return {"state": state, "expires_at": int(expires / 1000), "refresh": refresh}


def stored_session_state(path, margin, now=None):
    """Only `type` and `expires_at` are used; token values are never returned."""
    return session_lifecycle(path, margin, now)["state"]


def classify_renewal(code, stderr, before, after):
    """Fixed renewal outcome. RENEWED needs a verified read AND a later stored expiry."""
    if code is None:
        return "TRANSIENT_FAILURE"
    if code == 0:
        advanced = (after["state"] == "USABLE" and isinstance(after["expires_at"], int) and
                    after["expires_at"] > (before["expires_at"] or 0))
        return "RENEWED" if advanced else "UNPROVEN"
    text = stderr.lower()
    if "invalid_read_response" in text:
        return "FAILED_UNCLASSIFIED"
    if "could not reach the neon" in text or "request timed out" in text:
        return "TRANSIENT_FAILURE"
    dead = ("invalid_grant", "token_inactive", "invalid_token")
    if ("neon login" in text or "no refresh token" in text or "cannot run interactive auth" in text or
            ("rejected the stored session" in text and any(word in text for word in dead))):
        return "LOGIN_REQUIRED"
    return "FAILED_UNCLASSIFIED"


def classify(code, stderr):
    """Map vendor output to fixed (auth, connectivity) categories; never echo it."""
    if code is None:
        return "UNVERIFIED", "TIMEOUT"
    if code == 0:
        return "VERIFIED", "VERIFIED_READONLY"
    text = stderr.lower()
    if "invalid_read_response" in text:
        return "UNVERIFIED", "INVALID_RESPONSE"
    if "organization" in text and ("org-id" in text or "specify" in text or "select" in text):
        return "UNVERIFIED", "ORG_REQUIRED"
    if "cannot run interactive auth" in text:
        return "AUTH_REQUIRED", "UNVERIFIED"
    if "neon authorization server" in text:  # 401 reached the blocked refresh
        return "AUTH_EXPIRED", "UNVERIFIED"
    if "authentication failed" in text:
        return "AUTH_REJECTED", "UNVERIFIED"
    if "could not reach the neon api" in text or "request timed out" in text:
        return "UNVERIFIED", "NETWORK_ERROR"
    return "UNVERIFIED", "CLI_ERROR"


def find_binary(name, env):
    """PATH first, then the user's HOME bin and current Home Manager profile.

    Maintenance, systemd and headless agent launches may carry a PATH that
    predates the current Home Manager generation."""
    found = shutil.which(name, path=env.get("PATH", ""))
    if found or not env.get("HOME"):
        return found
    home = Path(env["HOME"])
    return shutil.which(name, path=f"{home / '.local/bin'}:{home / '.nix-profile/bin'}")


def cli_status(env, probe, timeout, renew=False):
    pin = pinned_version()
    binary = find_binary("neon", env)
    auth, path = credential_source(env)
    row = {"installed": "YES" if binary else "MISSING", "pin": pin, "version": "UNKNOWN",
           "version_state": "UNVERIFIED", "auth": auth, "connectivity": "NOT_PROBED",
           "renewal": "NOT_ATTEMPTED" if renew else "NOT_REQUESTED"}
    if not binary:
        return row
    child = child_environment(env)
    try:
        code, text = run_cli(binary, ["--version"], child, min(timeout, 10))
        if code == 0 and re.fullmatch(r"\d+\.\d+\.\d+", text.strip()):
            row["version"] = text.strip()
            row["version_state"] = "PINNED" if text.strip() == pin else "DRIFT"
        if not probe or auth not in ("API_KEY_ENV", "STORED_UNVERIFIED"):
            return row
        org = env.get("NEON_ORG_ID", "").strip()
        command = [*(["projects", "list", "--org-id", org] if org else ["me"]),
                   "--output", "json", "--no-analytics"]
        if path is not None:
            before = session_lifecycle(path, timeout + 60)
            row["session"] = before
            if before["state"] != "USABLE":
                row["auth"] = before["state"]
                if before["state"] == "AUTH_EXPIRED":
                    # An expired access token is not "login required" while a
                    # refresh token exists; only the native CLI may use it.
                    row["recovery"] = "RENEW_AVAILABLE" if before["refresh"] == "PRESENT" else "LOGIN_REQUIRED"
                if renew and before["state"] == "AUTH_EXPIRED" and row["recovery"] == "RENEW_AVAILABLE":
                    # Exactly one native attempt, no retry, no login, no browser.
                    code, text = run_cli(binary, command, child_environment(env, renew=True),
                                         min(max(timeout, 10), 60))
                    after = session_lifecycle(path, timeout + 60)
                    row["renewal"] = classify_renewal(code, text, before, after)
                    row["session_after"] = after
                    if row["renewal"] in ("RENEWED", "UNPROVEN"):
                        row["auth"], row["connectivity"] = "VERIFIED", "VERIFIED_READONLY"
                        row["recovery"] = "NONE"
                    elif row["renewal"] == "LOGIN_REQUIRED":
                        row["recovery"] = "LOGIN_REQUIRED"
                elif renew:
                    row["renewal"] = "LOGIN_REQUIRED" if row.get("recovery") == "LOGIN_REQUIRED" else "NOT_APPLICABLE"
                return row
            if renew:
                row["renewal"] = "NOT_NEEDED"
        elif renew:
            row["renewal"] = "NOT_APPLICABLE"  # API key: nothing stored to renew
        row["auth"], row["connectivity"] = classify(*run_cli(binary, command, child, timeout))
    except OSError:
        row["connectivity"] = "CLI_ERROR"
    return row


def declared_mcp(root=ROOT):
    """Classify the generated intent; only the read-only OAuth shape is accepted."""
    home = root / "config/home"
    servers = {
        "cursor": json.loads((home / "cursor-mcp.json").read_text())["mcpServers"],
        "codex": tomllib.loads((home / "codex-config.toml").read_text())["mcp_servers"],
        "opencode": json.loads((home / "opencode.json").read_text())["mcp"].get("servers", {}),
    }
    allowed = {"url", "type", "enabled", "disabled", "scopes", "oauth"}
    states = {}
    for surface, table in servers.items():
        entry = table.get("neon")
        if entry is None:
            states[surface] = "MISSING"
            continue
        url = urllib.parse.urlsplit(entry.get("url", ""))
        safe = (url.scheme == "https" and url.netloc == "mcp.neon.tech" and url.path == "/mcp"
                and urllib.parse.parse_qs(url.query).get("readonly") == ["true"]
                and set(entry) <= allowed and not entry.get("disabled", False)
                and entry.get("enabled", True) and set(entry.get("oauth") or {}) <= {"scope"}
                and (surface != "codex" or entry.get("scopes") == ["read"])
                and (surface != "opencode" or entry.get("oauth") == {"scope": "read"}))
        states[surface] = "READ_ONLY" if safe else "UNSAFE"
    return states


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def mcp_endpoint(timeout, url=MCP_METADATA):
    """Unauthenticated discovery metadata. The body is never read."""
    try:
        with urllib.request.build_opener(_NoRedirect).open(
                urllib.request.Request(url, headers={"User-Agent": "readiness-check"}),
                timeout=timeout) as response:
            return "REACHABLE" if response.status == 200 else "UNEXPECTED_STATUS"
    except urllib.error.HTTPError:
        return "UNEXPECTED_STATUS"
    except (OSError, ValueError):
        return "NETWORK_ERROR"


def postgres_status(env):
    """Existing PostgreSQL MCP: presence only, never opened and never connected."""
    home = Path(env.get("HOME", ""))
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    dsn = bool(env.get("POSTGRES_DSN")) or (config / "sops-nix/secrets/mcp/postgres_dsn").is_file()
    return {"installed": "YES" if (home / ".local/bin/mcp-postgres-launcher").is_file() else "MISSING",
            "auth": "DSN_PRESENT_UNVERIFIED" if dsn else "DSN_MISSING", "connectivity": "NOT_PROBED"}


def collect(env, probe=False, timeout=20, renew=False):
    probe = probe or renew
    cli = cli_status(env, probe, timeout, renew)
    verified = cli["connectivity"] == "VERIFIED_READONLY" and cli["version_state"] == "PINNED"
    return {
        "cli": cli,
        # Client OAuth stores are owned by each client and are never inspected.
        "mcp": {"declared": declared_mcp(), "auth": "CLIENT_OAUTH_UNVERIFIED",
                "connectivity": mcp_endpoint(min(timeout, 10)) if probe else "NOT_PROBED"},
        "postgres_mcp": postgres_status(env),
        "cli_gate": "VERIFIED" if verified else "HOLD",
    }


def flatten(prefix, value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from flatten(f"{prefix}.{key}" if prefix else key, item)
    else:
        yield f"{prefix}={value}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="one bounded read-only API request")
    parser.add_argument("--renew", action="store_true",
                        help="implies --probe; let the native CLI refresh an expired stored session once")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--timeout", type=int, choices=range(1, 61), metavar="1..60", default=20)
    args = parser.parse_args()
    args.probe = args.probe or args.renew
    status = collect(dict(os.environ), args.probe, args.timeout, args.renew)
    print(json.dumps(status, indent=2, sort_keys=True) if args.json
          else "\n".join(flatten("", status)))
    # Offline status is informational; only an explicit probe is a gate.
    return 1 if args.probe and status["cli_gate"] != "VERIFIED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
