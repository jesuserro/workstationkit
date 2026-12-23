#!/usr/bin/env python3
"""Bounded runtime evidence, never an agent prompt, login or quota check."""

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import neon_readiness as neon

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1024 * 1024
TOOLS = {"codex": "codex", "claude": "claude", "opencode": "opencode",
         "go": "opencode", "cursor": "cursor-agent", "vercel": "vercel"}
PASS_ENV = ("PATH", "HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "SSL_CERT_FILE",
            "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
SAFE_TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
VERSION = re.compile(r"(?:\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?|\d{4}\.\d{2}\.\d{2}-[a-f0-9]+)\Z")


def environment(env):
    """No billing keys, endpoint overrides, debug flags or ambient agent hooks."""
    child = {key: env[key] for key in PASS_ENV if env.get(key)}
    child.update(CI="1", NO_COLOR="1", TERM="dumb", DO_NOT_TRACK="1",
                 NO_UPDATE_NOTIFIER="1", VERCEL_TELEMETRY_DISABLED="1",
                 NO_OPEN_BROWSER="1", BROWSER="/bin/false",
                 AGENT_CLI_CREDENTIAL_STORE="file", DISABLE_AUTOUPDATER="1")
    return child


def run(args, env, timeout, *, isolated=False):
    """Own exactly one PID/process group. No TTY, shell, raw logs or argv report."""
    with tempfile.TemporaryDirectory(prefix="runtime-health-") as cwd, \
            tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = environment(env)
        if isolated:
            child.update(HOME=cwd, XDG_CONFIG_HOME=cwd, XDG_DATA_HOME=cwd)
        try:
            process = subprocess.Popen(args, cwd=cwd, env=child, stdin=subprocess.DEVNULL,
                                       stdout=out, stderr=err, start_new_session=True)
        except OSError:
            return {"pid": None, "exit_code": None, "timed_out": False,
                    "state": "SPAWN_ERROR"}, "", ""
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            # Only descendants of this probe, never an ambient agent/service.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(LIMIT + 1), err.read(LIMIT + 1)
        state = "TIMEOUT" if timed_out else "OK" if process.returncode == 0 else "ERROR"
        if len(stdout) > LIMIT or len(stderr) > LIMIT:
            state = "OUTPUT_LIMIT"
            stdout = stderr = b""
        return {"pid": process.pid, "exit_code": process.returncode,
                "timed_out": timed_out, "state": state}, stdout.decode(errors="replace"), stderr.decode(errors="replace")


def version_value(text):
    # Only complete vendor version lines are accepted; arbitrary output stays private.
    for line in text.splitlines():
        candidate = re.sub(r"^(?:codex-cli |opencode v?|Claude Code |Vercel CLI |v)", "", line.strip())
        candidate = re.sub(r" \((?:Claude Code|native)\)$", "", candidate)
        if VERSION.fullmatch(candidate):
            return candidate
    return "UNKNOWN"


def pin(tool):
    if tool != "vercel":
        return "UNKNOWN"  # nixpkgs lock is an owner, not an evaluated package version
    match = re.search(r'version = "([0-9.]+)";', (ROOT / "nix/pkgs/vercel-native.nix").read_text())
    return match[1] if match else "UNKNOWN"


def stored_auth(tool, env):
    """Presence is never proof of login. Do not open user credential files."""
    home = Path(env.get("HOME", ""))
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    data = Path(env.get("XDG_DATA_HOME") or home / ".local/share")
    paths = {"codex": home / ".codex/auth.json", "claude": home / ".claude/.credentials.json",
             "opencode": data / "opencode/auth.json", "go": data / "opencode/auth.json",
             "vercel": data / "com.vercel.cli/auth.json"}
    if tool == "cursor":
        return "STORED_UNVERIFIED" if (config / "cursor/auth.json").is_file() else "AUTH_REQUIRED"
    present = paths[tool].is_file()
    if tool == "vercel":
        present = present or (home / ".now/auth.json").is_file() or (data / "now/auth.json").is_file()
    if tool == "go":
        return "PROVIDER_UNVERIFIED" if present else "AUTH_REQUIRED"
    return "STORED_UNVERIFIED" if present else "AUTH_REQUIRED"


def json_object(text):
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def auth_failure(text):
    return any(word in text.lower() for word in
               ("logged out", "not logged", "unauthorized", "login_required", "login required",
                "authentication required", "no existing credentials", "token expired", "invalid token"))


def session_source(tool, env):
    """Native store file for this tool, mirroring Vercel's first existing directory."""
    home = Path(env.get("HOME", ""))
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    data = Path(env.get("XDG_DATA_HOME") or home / ".local/share")
    candidates = ([config / "cursor/auth.json"] if tool == "cursor" else
                  [data / "com.vercel.cli/auth.json", home / ".now/auth.json", data / "now/auth.json"])
    return next((p for p in candidates if p.parent.is_dir()), candidates[0])


def vercel_lifecycle(source, margin, now=None):
    """Token-free facts only: state, expiry (epoch seconds), refresh presence."""
    try:
        if source.stat().st_size > LIMIT:
            raise ValueError("too large")
        data = json.loads(source.read_text())
        token = isinstance(data.get("token"), str) and bool(data["token"])
        refresh = "PRESENT" if isinstance(data.get("refreshToken"), str) and data["refreshToken"] else "ABSENT"
        expires = data.get("expiresAt")
    except FileNotFoundError:
        return {"state": "ABSENT", "expires_at": None, "refresh": "UNKNOWN"}
    except (OSError, ValueError, AttributeError):
        return {"state": "UNREADABLE", "expires_at": None, "refresh": "UNKNOWN"}
    if not token:
        return {"state": "ABSENT", "expires_at": None, "refresh": refresh}
    if expires is None:  # legacy non-expiring token
        return {"state": "NO_EXPIRY", "expires_at": None, "refresh": refresh}
    if isinstance(expires, bool) or not isinstance(expires, (int, float)):
        return {"state": "UNREADABLE", "expires_at": None, "refresh": refresh}
    seconds = int(expires / 1000 if expires > 1e11 else expires)
    now = time.time() if now is None else now
    return {"state": "VALID" if seconds > now + margin else "EXPIRED", "expires_at": seconds, "refresh": refresh}


TRANSIENT = ("econnrefused", "enotfound", "etimedout", "econnreset", "eai_again", "fetch failed",
             "network", "timed out", "socket", " 502", " 503", " 504", "rate limit", " 429")
DEFINITIVE = ("invalid_grant", "vercel login", "refresh token", "not logged", "logged out",
              "unauthorized", "invalid token", "token expired", "login required", "authentication required")


def classify_vercel_renewal(result, identity, text, before, after):
    """RENEWED needs a verified identity AND a later stored expiry; never inferred."""
    if result["state"] == "OK" and isinstance(identity.get("username"), str) and identity["username"]:
        advanced = (after["state"] in ("VALID", "NO_EXPIRY") and isinstance(after["expires_at"], int) and
                    after["expires_at"] > (before["expires_at"] or 0))
        return "RENEWED" if advanced else "UNPROVEN"
    if result["state"] in ("TIMEOUT", "SPAWN_ERROR", "OUTPUT_LIMIT"):
        return "TRANSIENT_FAILURE"
    lowered = text.lower()
    if any(word in lowered for word in TRANSIENT):
        return "TRANSIENT_FAILURE"
    if any(word in lowered for word in DEFINITIVE):
        return "LOGIN_REQUIRED"
    return "FAILED_UNCLASSIFIED"


def vercel_renew(binary, env, scope, source, timeout, before):
    """One native `whoami` against the user's own store: the CLI refreshes itself.

    No token argument/env, no login, no retry. Returns (renewal, after, probe result)."""
    result, out, err = run([binary, "whoami", "--json", "--non-interactive", "--scope", scope,
                            "--global-config", str(source.parent)], env, min(max(timeout, 10), 15))
    identity = json_object(out)
    after = vercel_lifecycle(source, timeout + 60)
    return classify_vercel_renewal(result, identity, out + err, before, after), after, result


@contextlib.contextmanager
def session_snapshot(tool, env):
    """Native read commands may chmod/cache. Protect originals and disable Vercel refresh."""
    source = session_source(tool, env)
    with tempfile.TemporaryDirectory(prefix="runtime-session-") as directory:
        target = Path(directory) / ("cursor" if tool == "cursor" else "com.vercel.cli")
        target.mkdir(mode=0o700)
        try:
            if not source.is_file() or source.stat().st_size > LIMIT:
                raise ValueError("session unavailable")
            with source.open() as stream:
                value = json.load(stream)
            keys = ("accessToken",) if tool == "cursor" else ("token",)
            snapshot = {key: value[key] for key in keys if isinstance(value.get(key), str)}
            if tool == "cursor" and value.get("refreshToken"):
                # Native status requires a pair even for getMe. A non-secret
                # placeholder preserves that shape without granting refresh.
                snapshot["refreshToken"] = "runtime-health-refresh-disabled"
            credential = target / "auth.json"
            credential.touch(mode=0o600)
            credential.write_text(json.dumps(snapshot))
        except (OSError, ValueError, TypeError, AttributeError):
            snapshot = {}
        child = {**env, "XDG_CONFIG_HOME": directory, "XDG_DATA_HOME": directory}
        # HOME is also isolated: no legacy fallback, project hooks or local links.
        child["HOME"] = directory
        yield child, target, bool(snapshot.get("accessToken" if tool == "cursor" else "token"))


def find_binary(name, env):
    """PATH first, then ~/.local/bin and the Home Manager profile (stale PATH)."""
    return neon.find_binary(name, env)


def hm_selector(name, env):
    """Non-secret selector from the *current* Home Manager session file.

    Parsed as text, never sourced; used only when the process did not inherit it."""
    home = env.get("HOME")
    if not home:
        return ""
    try:
        text = (Path(home) / ".nix-profile/etc/profile.d/hm-session-vars.sh").read_text()
    except OSError:
        return ""
    match = re.search(rf'^export {name}="([^"\n]*)"$', text, re.MULTILINE)
    return match[1] if match and SAFE_TARGET.fullmatch(match[1]) else ""


def vercel_expired(row, binary, env, scope, timeout, renew):
    """Classify the local session; optionally let the native CLI renew it once.

    True means the identity probe must be skipped (expired or login needed)."""
    source = session_source("vercel", env)
    before = vercel_lifecycle(source, timeout + 60)
    row["session"] = before
    if before["state"] != "EXPIRED":
        if renew:
            row["renewal"] = "NOT_NEEDED" if before["state"] in ("VALID", "NO_EXPIRY") else "NOT_APPLICABLE"
        return False
    row["auth"] = "AUTH_EXPIRED"
    row["recovery"] = "RENEW_AVAILABLE" if before["refresh"] == "PRESENT" else "LOGIN_REQUIRED"
    if not renew:
        return True
    if row["recovery"] != "RENEW_AVAILABLE":
        row["renewal"] = "LOGIN_REQUIRED"
        return True
    row["renewal"], after, result = vercel_renew(binary, env, scope, source, timeout, before)
    row["session_after"] = after
    row["probes"]["renewal"] = result
    if row["renewal"] in ("RENEWED", "UNPROVEN"):
        row["auth"], row["recovery"] = "STORED_UNVERIFIED", "NONE"
        return False  # identity and project are then verified by the normal probe
    if row["renewal"] == "LOGIN_REQUIRED":
        row["recovery"] = "LOGIN_REQUIRED"
    return True


def cli(tool, env, probe, timeout, scope, project, renew=False):
    binary = find_binary(TOOLS[tool], env)
    row = {"path": "PRESENT" if binary else "MISSING", "version": "UNKNOWN",
           "pin": pin(tool), "version_state": "UNKNOWN", "auth": stored_auth(tool, env),
           "execution": "NOT_PROBED", "quota": "UNKNOWN", "gate": "UNKNOWN", "probes": {}}
    if tool == "vercel":
        row["renewal"] = "NOT_ATTEMPTED" if renew else "NOT_REQUESTED"
    if not binary:
        row["gate"] = "HOLD"
        return row
    result, out, err = run([binary, "--version"], env, timeout, isolated=True)
    row["probes"]["version"] = result
    if result["state"] == "OK":
        row["version"] = version_value(out + "\n" + err)
        if row["version"] != "UNKNOWN":
            row["version_state"] = ("PINNED" if row["version"] == row["pin"] else "DRIFT") if row["pin"] != "UNKNOWN" else "OBSERVED"
    if probe and tool == "cursor":
        with session_snapshot(tool, env) as (child, _, usable):
            if usable:
                result, out, err = run([binary, "status", "--format", "json"], child, timeout)
            else:
                result, out, err = {"state": "AUTH_REQUIRED"}, "", ""
        row["probes"]["auth"] = result
        value = json_object(out)
        # Cursor exits 0 for unauthenticated, and even for failed getMe!
        if result["state"] == "OK" and value.get("status") == "authenticated" and value.get("isAuthenticated") is True:
            row["auth"] = "STORED_UNVERIFIED"
            user = value.get("userInfo")
            if isinstance(user, dict) and (user.get("userId") or user.get("email")):
                row.update(auth="VERIFIED", execution="VERIFIED_READONLY")
        elif not usable or value.get("status") in ("unauthenticated", "partially-authenticated"):
            row["auth"] = "AUTH_REQUIRED"
        else:
            row["execution"] = result["state"] if result["state"] != "OK" else "INVALID_RESPONSE"
    if probe and tool == "vercel":
        if not SAFE_TARGET.fullmatch(scope) or not SAFE_TARGET.fullmatch(project):
            row["execution"] = "SCOPE_PROJECT_REQUIRED"
        elif row["auth"] != "AUTH_REQUIRED" and not vercel_expired(row, binary, env, scope, timeout, renew):
            with session_snapshot(tool, env) as (child, directory, usable):
                common = ["--non-interactive", "--scope", scope, "--global-config", str(directory)]
                if usable:
                    result, out, err = run([binary, "whoami", "--json", *common], child, timeout)
                else:
                    result, out, err = {"state": "AUTH_REQUIRED"}, "", ""
                row["probes"]["auth"] = result
                identity = json_object(out)
                team = identity.get("team")
                team = team if isinstance(team, dict) else {}
                owner = team.get("id") if scope in (team.get("id"), team.get("slug")) else None
                if not usable or auth_failure(out + err):
                    row["auth"] = "AUTH_REQUIRED"
                elif result["state"] == "OK" and isinstance(identity.get("username"), str) and identity["username"]:
                    row["auth"] = "VERIFIED"
                    result, out, err = run([binary, "project", "inspect", project, "--json", *common], child, timeout)
                    row["probes"]["project"] = result
                    value = json_object(out)
                    project_owner = value.get("owner")
                    project_owner = project_owner if isinstance(project_owner, dict) else {}
                    # Every supplied ownership field must agree. A matching
                    # legacy ID must never mask a contradictory owner slug.
                    slug_present = "slug" in project_owner
                    account_present = "accountId" in value
                    slug_matches = (isinstance(team.get("slug"), str) and
                                    bool(team["slug"]) and project_owner.get("slug") == team["slug"])
                    ownership_matches = (
                        (slug_present or account_present) and
                        (not slug_present or slug_matches) and
                        (not account_present or value["accountId"] == owner)
                    )
                    if (result["state"] == "OK" and isinstance(value.get("id"), str) and
                            project in (value.get("name"), value.get("id")) and owner and ownership_matches):
                        row["execution"] = "VERIFIED_READONLY"
                    else:
                        row["execution"] = result["state"] if result["state"] != "OK" else "TARGET_UNVERIFIED"
                else:
                    row["execution"] = result["state"] if result["state"] != "OK" else "INVALID_RESPONSE"
    if probe and tool == "go":
        # Reuse the native OpenCode store reader. --check never calls a model,
        # creates a smoke receipt or exposes the credential in output/argv.
        result, out, err = run([sys.executable, str(ROOT / "scripts/opencode_go_smoke.py"),
                                "--harness", "opencode", "--check"], env, timeout)
        row["probes"]["auth"] = result
        value = json_object(out)
        if (result["state"] == "OK" and value.get("harness") == "opencode" and
                value.get("status") == "CREDENTIAL_AVAILABLE" and
                value.get("execution_verified") is False and
                value.get("credential_source") in ("opencode-store:opencode-go", "opencode-store:opencode")):
            row["auth"] = "CREDENTIAL_AVAILABLE"
        elif value.get("reason") == "credentials_not_configured":
            row["auth"] = "AUTH_REQUIRED"
        else:
            row["auth"] = "PROVIDER_UNVERIFIED"
    if row["execution"] == "VERIFIED_READONLY" and row["version_state"] in ("PINNED", "OBSERVED"):
        row["gate"] = "PASS"
    elif (row["auth"] in ("AUTH_REQUIRED", "AUTH_EXPIRED") or row["version_state"] == "DRIFT" or
          row["execution"] not in ("NOT_PROBED", "VERIFIED_READONLY") or result["state"] != "OK"):
        row["gate"] = "HOLD"
    return row


def http_status(url, timeout):
    """Loopback only, no proxy, no redirect, no response body or credential."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), neon._NoRedirect)
        with opener.open(url, timeout=timeout) as response:
            return str(response.status)
    except urllib.error.HTTPError as exc:
        return str(exc.code)
    except (OSError, ValueError):
        return "UNREACHABLE"


def dc_status(env, probe, timeout):
    row = {"gate": "UNKNOWN", "auth": "TUNNEL_UNVERIFIED", "execution": "NOT_PROBED",
           "session": "NOT_PROBED", "incident_cause": "UNPROVEN",
           "version_state": "UNKNOWN", "quota": "NOT_APPLICABLE", "probes": {}}
    systemctl = shutil.which("systemctl", path=env.get("PATH", ""))
    if not systemctl:
        row.update(gate="HOLD", manager="MISSING")
        return row
    properties = ("LoadState", "ActiveState", "SubState", "Result", "NRestarts", "MainPID", "NeedDaemonReload", "ConditionResult")
    # systemctl needs the current user bus; never forward its raw diagnostics.
    child = {**env}
    result, out, _ = run([systemctl, "--user", "show", "home-mcp-tunnel.service",
                          *[f"--property={p}" for p in properties]], child, timeout)
    row["probes"]["unit"] = result
    if result["state"] != "OK":
        row.update(gate="HOLD", manager="UNAVAILABLE")
        return row
    values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    allowed = {"LoadState": {"loaded", "not-found", "masked", "error"},
               "ActiveState": {"active", "inactive", "failed", "activating", "deactivating"},
               "SubState": {"running", "dead", "failed", "start", "auto-restart"},
               "Result": {"success", "exit-code", "signal", "timeout", "start-limit-hit", "resources"},
               "NeedDaemonReload": {"yes", "no"}, "ConditionResult": {"yes", "no"}}
    row["unit"] = {key: values.get(key) if values.get(key) in choices else "UNKNOWN" for key, choices in allowed.items()}
    for key in ("MainPID", "NRestarts"):
        value = values.get(key, "")
        row["unit"][key] = int(value) if re.fullmatch(r"[0-9]{1,10}", value) else None
    pins = json.loads((ROOT / "config/home-mcp-tunnel/pins.json").read_text())
    pid = row["unit"]["MainPID"]
    data = Path(env.get("XDG_DATA_HOME") or Path(env.get("HOME", "")) / ".local/share")
    expected = data / "home-mcp-tunnel/releases" / f"tunnel-client-{pins['tunnelClient']['version']}" / "tunnel-client"
    # Installer identity: DC version plus the exact npm lock digest.
    lock_id = hashlib.sha256((ROOT / "config/home-mcp-tunnel/package-lock.json").read_bytes()).hexdigest()[:16]
    entrypoint = data / "home-mcp-tunnel/releases" / f"desktop-commander-{pins['desktopCommander']['version']}-lock-{lock_id}" / "node_modules/@wonderwhy-er/desktop-commander/dist/index.js"
    row["pins"] = {"tunnel_client": pins["tunnelClient"]["version"], "desktop_commander": pins["desktopCommander"]["version"]}
    row["installed"] = {"tunnel_client": expected.is_file(), "desktop_commander": entrypoint.is_file()}
    row["child_version_state"] = "UNKNOWN"
    try:
        actual = Path(f"/proc/{pid}/exe").readlink() if pid else None
        row["version_state"] = "PINNED" if actual == expected else "DRIFT" if actual else "UNKNOWN"
        if actual == expected:
            # Only this systemd MainPID's children, never a process-name search.
            children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
            for child in children:
                if child.isdecimal():
                    command = Path(f"/proc/{child}/cmdline").read_bytes().split(b"\0")
                    if str(entrypoint).encode() in command:
                        row["child_version_state"] = "PINNED"
                        break
    except OSError:
        pass
    if probe:
        address = pins["healthListenAddr"]
        # The repository pin must remain loopback, even if accidentally edited.
        if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", address):
            row.update(gate="HOLD", execution="UNSAFE_HEALTH_ADDRESS")
            return row
        row["http"] = {path: http_status(f"http://{address}/{path}", timeout)
                       for path in ("readyz", "health/control-plane", "health/mcp")}
        row["execution"] = "LOCAL_READY" if all(v == "200" for v in row["http"].values()) else "NOT_READY"
    row["gate"] = "HOLD" if (row["unit"]["ActiveState"] != "active" or
        row["unit"]["NeedDaemonReload"] == "yes" or row["version_state"] == "DRIFT" or
        row["execution"] == "NOT_READY") else "UNKNOWN"
    # Local readyz never proves the ChatGPT route, OAuth or tool execution.
    return row


def collect(env, probe=False, timeout=5, scope="", project="", renew=False):
    probe = probe or renew
    rows = {tool: cli(tool, env, probe, timeout, scope, project, renew) for tool in TOOLS}
    status = neon.collect(env, probe, timeout, renew)
    missing_or_drift = status["cli"]["installed"] == "MISSING" or status["cli"]["version_state"] == "DRIFT" or status["cli"]["auth"] == "AUTH_REQUIRED"
    rows["neon"] = {**status["cli"], "gate": "PASS" if status["cli_gate"] == "VERIFIED" else "HOLD" if probe or missing_or_drift else "UNKNOWN",
                    "execution": status["cli"]["connectivity"], "quota": "UNKNOWN"}
    rows["dc"] = dc_status(env, probe, timeout)
    gates = [row["gate"] for row in rows.values()]
    return {"gate": "HOLD" if "HOLD" in gates else "UNKNOWN" if "UNKNOWN" in gates else "PASS",
            "runtimes": rows, "neon_mcp": status["mcp"],
            "policy": "NATIVE_RENEWAL_NO_MODEL_EXECUTION" if renew else "READ_ONLY_NO_MODEL_EXECUTION"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="bounded status/identity reads; no agent prompts")
    parser.add_argument("--renew", action="store_true",
                        help="implies --probe; one native renewal attempt for expired Vercel/Neon sessions")
    parser.add_argument("--timeout", type=int, choices=range(1, 16), default=5, metavar="1..15")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--vercel-scope", default=os.environ.get("DOTFILES_VERCEL_SCOPE", ""))
    parser.add_argument("--vercel-project", default=os.environ.get("DOTFILES_VERCEL_PROJECT", ""))
    args = parser.parse_args()
    env = dict(os.environ)
    scope = args.vercel_scope or hm_selector("DOTFILES_VERCEL_SCOPE", env)
    project = args.vercel_project or hm_selector("DOTFILES_VERCEL_PROJECT", env)
    status = collect(env, args.probe or args.renew, args.timeout, scope, project, args.renew)
    print(json.dumps(status, indent=2, sort_keys=True) if args.json else "\n".join(neon.flatten("", status)))
    return int((args.probe or args.renew) and status["gate"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
