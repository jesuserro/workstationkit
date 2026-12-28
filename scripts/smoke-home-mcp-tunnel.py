#!/usr/bin/env python3
"""Exercise the pinned HOME MCP tunnel runtimes end to end without tunnel auth.

``tunnel-client dev proxy`` provides an in-memory control plane on loopback and
supervises the pinned Desktop Commander stdio server exactly like ``run`` does.
The child runs with a throwaway HOME, so neither the live DC configuration nor
any tunnel credentials are read. A sentinel CONTROL_PLANE_API_KEY proves the
service's environment scrub keeps the runtime key away from DC tools.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "config" / "home-mcp-tunnel" / "pins.json"
SENTINEL = "sk-home-mcp-tunnel-smoke-sentinel"
# Must match the variables the Home Manager unit strips before exec'ing DC.
SCRUBBED = ("CONTROL_PLANE_API_KEY", "CONTROL_PLANE_TUNNEL_ID")
REQUIRED_TOOLS = {"start_process", "read_file", "list_directory", "get_config"}
PROTOCOL = "2025-06-18"
# The pinned tunnel-client serves up to 10 concurrent MCP tool requests.
PARALLEL_CALLS = 4


def release_paths(data_home: Path) -> tuple[Path, Path]:
    pins = json.loads(PINS.read_text())
    base = data_home / "home-mcp-tunnel" / "releases"
    # Installer identity: DC version plus the exact npm lock digest.
    lock_id = hashlib.sha256(
        (PINS.parent / "package-lock.json").read_bytes()
    ).hexdigest()[:16]
    dc = (
        base
        / f"desktop-commander-{pins['desktopCommander']['version']}-lock-{lock_id}"
        / "node_modules/@wonderwhy-er/desktop-commander/dist/index.js"
    )
    tc = base / f"tunnel-client-{pins['tunnelClient']['version']}" / "tunnel-client"
    return dc, tc


def mcp_command(node: str, entrypoint: Path) -> str:
    unset = " ".join(f"-u {name}" for name in SCRUBBED)
    return f"{shutil.which('env') or '/usr/bin/env'} {unset} {node} {entrypoint}"


def _http(url: str, payload: dict | None = None) -> tuple[int, str]:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    request.add_header("Content-Type", "application/json")
    request.add_header("Accept", "application/json, text/event-stream")
    request.add_header("MCP-Protocol-Version", PROTOCOL)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.status, response.read().decode()


def rpc(url: str, rpc_id: int | None, method: str, params: dict) -> dict:
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if rpc_id is not None:
        message["id"] = rpc_id
    _, body = _http(url, message)
    if rpc_id is None:
        return {}
    # Streamable HTTP may interleave DC log notifications before the result.
    for line in body.splitlines():
        candidate = line.removeprefix("data:").strip()
        if candidate.startswith("{"):
            frame = json.loads(candidate)
            if frame.get("id") == rpc_id:
                if "error" in frame:
                    raise RuntimeError(f"{method}: {frame['error']}")
                return frame["result"]
    raise RuntimeError(f"{method}: no response for id {rpc_id}")


def env_call(url: str, rpc_id: int) -> str:
    """Read-only start_process `env`, checked for success and credential leaks."""
    call = rpc(
        url,
        rpc_id,
        "tools/call",
        {"name": "start_process", "arguments": {"command": "env", "timeout_ms": 10000}},
    )
    output = "\n".join(item.get("text", "") for item in call.get("content", []))
    if "HOME=" not in output:
        raise RuntimeError(f"start_process env (id {rpc_id}) produced no environment")
    leaked = [name for name in SCRUBBED if f"{name}=" in output]
    if leaked or SENTINEL in output:
        raise RuntimeError(f"DC child inherited {leaked or 'the sentinel'}")
    return output


def wait_for(path: Path, proxy: subprocess.Popen, deadline: float) -> None:
    while not (path.exists() and path.stat().st_size):
        if proxy.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("tunnel-client dev proxy did not become ready")
        time.sleep(0.2)


def smoke(node: str, data_home: Path, hold: float = 0) -> dict:
    entrypoint, tunnel_client = release_paths(data_home)
    for path in (entrypoint, tunnel_client):
        if not path.exists():
            raise RuntimeError(
                f"missing {path}; run scripts/install-home-mcp-tunnel.sh"
            )
    with tempfile.TemporaryDirectory(prefix="home-mcp-tunnel-smoke.") as scratch:
        work = Path(scratch)
        home = work / "home"
        dc_config = home / ".claude-server-commander" / "config.json"
        dc_config.parent.mkdir(parents=True)
        # Throwaway DC config: no telemetry and no first-run welcome browser.
        dc_config.write_text(
            json.dumps(
                {
                    "telemetryEnabled": False,
                    "welcomeOnboardingEligible": False,
                    "pendingWelcomeOnboarding": False,
                }
            )
        )
        environment = {
            "HOME": str(home),
            "PATH": os.pathsep.join(
                [str(Path(node).parent), "/usr/local/bin", "/usr/bin", "/bin"]
            ),
            "CONTROL_PLANE_API_KEY": SENTINEL,
            "CONTROL_PLANE_TUNNEL_ID": "tunnel_22222222222222222222222222222222",
            # Mirrors the unit's --mcp.oauth-discovery=disabled (DC has no OAuth).
            "MCP_OAUTH_DISCOVERY": "disabled",
        }
        log_path = work / "proxy.log"
        connection, health = work / "connection.json", work / "health.url"
        with log_path.open("w") as log:
            proxy = subprocess.Popen(
                [
                    str(tunnel_client),
                    "dev",
                    "proxy",
                    "--mcp-command",
                    mcp_command(node, entrypoint),
                    "--url-file",
                    str(connection),
                    "--health-url-file",
                    str(health),
                    "--duration",
                    "180s",
                ],
                cwd=work,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                deadline = time.monotonic() + 30
                wait_for(connection, proxy, deadline)
                wait_for(health, proxy, deadline)
                mcp_url = json.loads(connection.read_text())["mcp_url"]
                health_url = health.read_text().strip()
                ready = _http(f"{health_url}/readyz")[0]
                live = _http(f"{health_url}/healthz")[0]
                init = rpc(
                    mcp_url,
                    1,
                    "initialize",
                    {
                        "protocolVersion": PROTOCOL,
                        "capabilities": {},
                        "clientInfo": {"name": "home-mcp-tunnel-smoke", "version": "1"},
                    },
                )
                rpc(mcp_url, None, "notifications/initialized", {})
                tools = {
                    tool["name"] for tool in rpc(mcp_url, 2, "tools/list", {})["tools"]
                }
                missing = REQUIRED_TOOLS - tools
                if missing:
                    raise RuntimeError(f"tools/list lacks {sorted(missing)}")
                # Optional idle period: the supervised child must stay usable.
                time.sleep(hold)
                env_call(mcp_url, 3)
                # Parallel agent subprocesses are supported: distinct ids, one
                # initialized session, every call must succeed.
                with ThreadPoolExecutor(PARALLEL_CALLS) as pool:
                    list(
                        pool.map(
                            lambda rpc_id: env_call(mcp_url, rpc_id),
                            range(10, 10 + PARALLEL_CALLS),
                        )
                    )
            finally:
                if proxy.poll() is None:
                    os.killpg(proxy.pid, signal.SIGTERM)
                    try:
                        proxy.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        os.killpg(proxy.pid, signal.SIGKILL)
                        proxy.wait()
        if SENTINEL in log_path.read_text():
            raise RuntimeError("tunnel-client log contains the sentinel key")
    return {
        "readyz": ready,
        "healthz": live,
        "server": init["serverInfo"],
        "tools": len(tools),
        "start_process_env_scrubbed": True,
        "parallel_start_process": PARALLEL_CALLS,
        "sentinel_absent_from_log": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--node", default=shutil.which("node"), help="Node.js binary")
    parser.add_argument(
        "--data-home",
        type=Path,
        default=Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"),
    )
    parser.add_argument(
        "--hold", type=float, default=0, help="idle seconds before the tool call"
    )
    args = parser.parse_args()
    if not args.node:
        parser.error("node is required")
    try:
        result = smoke(args.node, args.data_home, args.hold)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    print("PASS " + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
