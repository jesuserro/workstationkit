#!/usr/bin/env python3
"""Read-only Docker Desktop/WSL preflight. Never changes host configuration."""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
from pathlib import Path

# Return only the relevant settings, never the settings file or Docker auth.
# Registry enumeration also includes stopped distros without starting them.
WINDOWS_PROBE = r"""
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$processes = @(Get-Process -Name "Docker Desktop", "com.docker.backend" -ErrorAction SilentlyContinue)
$exe = @(
  "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe",
  "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
$settings = $null
foreach ($name in @("settings-store.json", "settings.json")) {
  $path = Join-Path $env:APPDATA "Docker\$name"
  if (Test-Path -LiteralPath $path) {
    try { $settings = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json } catch {}
    break
  }
}
$lxss = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss"
$default = (Get-ItemProperty -LiteralPath $lxss -ErrorAction SilentlyContinue).DefaultDistribution
$distros = @(Get-ChildItem -LiteralPath $lxss -ErrorAction SilentlyContinue | ForEach-Object {
  $d = Get-ItemProperty -LiteralPath $_.PSPath
  if ($d.DistributionName) {
    [pscustomobject]@{name=$d.DistributionName; version=$d.Version; default=($_.PSChildName -eq $default)}
  }
})
[ordered]@{
  installed=([bool]$exe -or $processes.Count -gt 0)
  running=($processes.Count -gt 0)
  version=$(if ($exe) { (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion } else { $null })
  wslEngineEnabled=$settings.wslEngineEnabled
  integratedWslDistros=$settings.integratedWslDistros
  enableIntegrationWithDefaultWslDistro=$settings.enableIntegrationWithDefaultWslDistro
  distros=$distros
} | ConvertTo-Json -Depth 4 -Compress
"""


def probe(args: list[str], timeout: float = 6) -> tuple[int | None, str]:
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, ""
    return result.returncode, result.stdout.strip()


def windows_desktop() -> dict:
    encoded = base64.b64encode(WINDOWS_PROBE.encode("utf-16-le")).decode("ascii")
    code, output = probe(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        15,
    )
    if code == 0:
        try:
            value = json.loads(output.lstrip("\ufeff"))
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    return {}


def integration_status(desktop: dict, distro: dict) -> str:
    if distro.get("version") == 1 or desktop.get("wslEngineEnabled") is False:
        return "disabled"
    enabled = desktop.get("integratedWslDistros")
    default = desktop.get("enableIntegrationWithDefaultWslDistro")
    if isinstance(enabled, list) and distro["name"] in enabled:
        return "enabled"
    if distro.get("default") and default is True:
        return "enabled"
    if isinstance(enabled, list) and (not distro.get("default") or default is False):
        return "disabled"
    return "unknown"


def diagnose(
    *,
    distro: str,
    desktop: dict,
    cli: tuple[int | None, str],
    daemon: tuple[int | None, str],
    completion: Path,
    mount_cli: Path,
) -> dict:
    checks = []

    def add(name: str, state: str, message: str, remediation: str = "") -> None:
        checks.append(
            {
                "check": name,
                "state": state,
                "message": message,
                "remediation": remediation,
            }
        )

    if distro:
        for key, action in (
            ("installed", "Install Docker Desktop on Windows as a human."),
            ("running", "Start Docker Desktop on Windows and wait for its engine."),
        ):
            value = desktop.get(key)
            add(
                "desktop_" + key,
                "PASS" if value is True else "WARN",
                str(value).lower()
                if value is not None
                else "unknown (Windows interop/probe unavailable)",
                action if value is not True else "",
            )
        raw_distros = desktop.get("distros")
        distros = (
            [
                row
                for row in raw_distros
                if isinstance(row, dict)
                and isinstance(row.get("name"), str)
                and row["name"]
            ]
            if isinstance(raw_distros, list)
            else []
        )
        if not any(row.get("name") == distro for row in distros):
            distros = [*distros, {"name": distro}]
        for row in distros:
            if row.get("name") == "docker-desktop":
                continue
            status = integration_status(desktop, row)
            add(
                "integration:" + row["name"],
                "PASS" if status == "enabled" else "WARN",
                "configured "
                + status
                + "; live CLI/daemon probes apply only to the current distro"
                if status != "unknown"
                else "configuration unknown",
                "Human: Docker Desktop > Settings > General: WSL 2 engine; Resources > WSL Integration: enable this distro, then Apply."
                if status != "enabled"
                else "",
            )
        add(
            "integration_mount",
            "PASS" if mount_cli.is_file() else "WARN",
            "Desktop CLI mount present"
            if mount_cli.is_file()
            else "Desktop CLI mount unavailable for " + distro,
            "Check Desktop running and this distro's WSL Integration setting; rerun after Apply."
            if not mount_cli.is_file()
            else "",
        )
    else:
        add("wsl", "SKIP", "Not a WSL session; Desktop/WSL checks do not apply.")

    cli_ok = cli[0] == 0 and bool(cli[1])
    daemon_ok = daemon[0] == 0 and bool(daemon[1])
    add(
        "docker_cli",
        "PASS" if cli_ok else "WARN",
        cli[1] if cli_ok else "CLI missing, inaccessible or timed out",
        "On WSL, restore Docker Desktop integration; do not install another engine."
        if not cli_ok
        else "",
    )
    add(
        "docker_daemon",
        "PASS" if daemon_ok else "WARN",
        "server=" + daemon[1] if daemon_ok else "Daemon inaccessible or timed out",
        "Check Desktop engine and WSL integration; inspect docker context show and any DOCKER_HOST/DOCKER_CONTEXT override."
        if not daemon_ok
        else "",
    )
    if completion.is_symlink() and not completion.exists():
        add(
            "zsh_completion",
            "WARN",
            "Dangling Docker completion symlink: " + str(completion),
            "Restore Desktop integration. The shared Home Manager shell uses a packaged completion first; leave vendor files owned by the host.",
        )
    elif completion.is_file():
        readable = os.access(completion, os.R_OK)
        add(
            "zsh_completion",
            "PASS" if readable else "WARN",
            "Vendor Docker completion readable"
            if readable
            else "Vendor Docker completion exists but is unreadable",
        )
    else:
        add(
            "zsh_completion",
            "SKIP",
            "Vendor Docker completion absent; shared Home Manager supplies it independently.",
        )
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
        add(
            "docker_endpoint",
            "WARN",
            "Docker endpoint override set; daemon success may refer to a remote engine.",
            "Review DOCKER_HOST/DOCKER_CONTEXT locally; their values are deliberately omitted.",
        )
    return {
        "schema_version": 1,
        "distro": distro or None,
        "desktop_version": desktop.get("version"),
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="Emit structured, read-only findings"
    )
    args = parser.parse_args()
    distro = os.environ.get("WSL_DISTRO_NAME", "")
    report = diagnose(
        distro=distro,
        desktop=windows_desktop() if distro else {},
        cli=probe(["docker", "--version"]),
        daemon=probe(["docker", "version", "--format", "{{.Server.Version}}"]),
        completion=Path("/usr/share/zsh/vendor-completions/_docker"),
        mount_cli=Path("/mnt/wsl/docker-desktop/cli-tools/usr/bin/docker"),
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("Docker WSL doctor (read-only) | distro=" + (distro or "non-WSL"))
        for row in report["checks"]:
            print(f"{row['state']} {row['check']}: {row['message']}")
            if row["remediation"]:
                print("  " + row["remediation"])
    return int(any(row["state"] == "WARN" for row in report["checks"]))


if __name__ == "__main__":
    raise SystemExit(main())
