#!/usr/bin/env python3
"""On-demand, read-only workstation checks shared by maintenance and Herdr."""

import base64
import json
import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path


def observe(args, timeout=3):
    try:
        result = subprocess.run(
            args, capture_output=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False,
        )
        return result.stdout.rstrip("\r\n") if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def wsl_distro():
    release = os.uname().release.lower()
    if not re.search(r"-microsoft$|-microsoft-standard(?:-wsl2)?(?:$|[-+])", release):
        return ""
    name = os.environ.get("WSL_DISTRO_NAME", "")
    if not valid_distro(name):
        root = observe(["wslpath", "-w", "/"])
        match = re.fullmatch(r"\\\\(?:wsl\.localhost|wsl\$)\\([^\\]+)\\?", root, re.IGNORECASE)
        name = match[1] if match else ""
    return name if valid_distro(name) else ""


def valid_distro(name):
    return (
        0 < len(name) <= 128 and name.isprintable() and name == name.strip()
        and not name.endswith(".") and not any(char in name for char in '<>:"/\\|?*')
    )


def windows_storage(distro):
    if not distro:
        return {}
    try:
        script = Path(__file__).with_name("storage-health.ps1").read_text()
        name = base64.b64encode(distro.encode()).decode("ascii")
        assignment = f"$Distro = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{name}'))"
        script = script.replace("param([string]$Distro = '')", assignment, 1)
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        output = observe(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], timeout=15,
        )
        result = json.loads(output.lstrip("\ufeff"))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def size(value):
    return f"{value / 2**30:.1f} GiB" if type(value) is int and value >= 0 else "unavailable"


def low_space(free, total):
    return type(free) is int and type(total) is int and total > 0 and free * 10 < total


def report(distro, host, root, docker, connector):
    windows_connector = host.get("windows_connector")
    if windows_connector not in ("running", "ready", "disabled", "queued"):
        windows_connector = "unavailable"
    wsl_connector = connector if connector in ("active", "inactive", "failed", "activating") else "unavailable"
    lines = [
        f"Snapshot {datetime.now(UTC):%Y-%m-%d %H:%M:%S UTC} · refresh before acting",
        f"Windows system volume free · {size(host.get('system_free'))} / {size(host.get('system_total'))}",
        f"Windows Ubuntu VHDX file · {size(host.get('ubuntu_vhdx'))}",
        f"Windows Docker Desktop data VHDX file · {size(host.get('docker_vhdx'))}",
        f"Windows connector task · {windows_connector}",
        "WSL Core · responding" if distro else "WSL Core · unavailable",
        f"WSL root filesystem used · {size(root.used)} / {size(root.total)}" if root else "WSL root filesystem · unavailable",
        f"WSL Docker local engine · {'responding' if docker else 'unavailable'}",
        f"WSL connector service · {wsl_connector}",
    ]
    if low_space(host.get("system_free"), host.get("system_total")) or (root and low_space(root.free, root.total)):
        lines.append("Low free space (<10%) · review usage and backups before maintenance.")
    return lines


def main():
    distro = wsl_distro()
    try:
        root = shutil.disk_usage("/") if distro else None
    except OSError:
        root = None
    docker = observe([
        "curl", "--disable", "--noproxy", "*", "--silent", "--fail",
        "--unix-socket", "/var/run/docker.sock", "http://localhost/_ping",
    ]) == "OK" if distro else False
    connector_status = observe([
        "systemctl", "--user", "show", "--property=LoadState,ActiveState", "home-mcp-tunnel.service",
    ]) if distro else ""
    connector = ""
    if "LoadState=loaded" in connector_status.splitlines():
        connector = next(
            (line.removeprefix("ActiveState=") for line in connector_status.splitlines()
             if line.startswith("ActiveState=")), "",
        )
    print("\n".join(report(distro, windows_storage(distro), root, docker, connector)))


if __name__ == "__main__":
    main()
