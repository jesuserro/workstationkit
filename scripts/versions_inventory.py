#!/usr/bin/env python3
"""Read-only workstation version inventory and update-candidate reporting."""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path

SCHEMA_VERSION = 1
DEFAULT_TIMEOUT = 4.0
WINDOWS_TIMEOUT = 25.0
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


@dataclasses.dataclass(frozen=True)
class CommandResult:
    args: tuple[str, ...]
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


class CommandRunner:
    def run(self, args: Sequence[str], timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
        try:
            proc = subprocess.run(
                list(args),
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError:
            return CommandResult(tuple(args), 127, "", "command not found")
        except subprocess.TimeoutExpired as exc:
            return CommandResult(
                tuple(args),
                None,
                exc.stdout or "",
                exc.stderr or "",
                timed_out=True,
            )
        return CommandResult(tuple(args), proc.returncode, proc.stdout, proc.stderr)


@dataclasses.dataclass(frozen=True)
class ProbeSpec:
    name: str
    command: tuple[str, ...] | None
    owner_hint: str
    category: str
    executable: str | None = None
    package_hint: str = ""
    absent_status: str = "missing"


LINUX_PROBES = [
    ProbeSpec("Python", ("python3", "--version"), "Nix/Home Manager or Ubuntu", "linux", "python3"),
    ProbeSpec("pip", ("pip", "--version"), "APT/Ubuntu or Python environment", "linux", "pip"),
    ProbeSpec("uv", ("uv", "--version"), "Nix/Home Manager", "linux", "uv"),
    ProbeSpec("ruff", ("ruff", "--version"), "Nix/Home Manager or project environment", "linux", "ruff"),
    ProbeSpec("ty", ("ty", "--version"), "Nix/Home Manager or project environment", "linux", "ty"),
    ProbeSpec("pyright", ("pyright", "--version"), "Nix dev shell (CI)", "linux", "pyright", absent_status="devshell-only"),
    ProbeSpec("pytest", ("pytest", "--version"), "Nix dev shell or Python environment", "linux", "pytest", absent_status="devshell-only"),
    ProbeSpec("ripgrep", ("rg", "--version"), "Nix/Home Manager", "linux", "rg"),
    ProbeSpec("git", ("git", "--version"), "Nix/Home Manager or Ubuntu", "linux", "git"),
    ProbeSpec("GitHub CLI", ("gh", "--version"), "Nix/Home Manager", "linux", "gh"),
    ProbeSpec("Claude", ("claude", "--version"), "Nix/Home Manager", "agent", "claude"),
    ProbeSpec("Cursor Agent (agent)", (str(Path.home() / ".local/bin/agent"), "--version"), "Cursor vendor", "agent", str(Path.home() / ".local/bin/agent")),
    ProbeSpec("Codex", ("codex", "--version"), "Nix/Home Manager", "agent", "codex"),
    ProbeSpec("Cursor Agent", (str(Path.home() / ".local/bin/cursor-agent"), "--version"), "Cursor vendor", "agent", str(Path.home() / ".local/bin/cursor-agent")),
    ProbeSpec("Herdr", ("herdr", "--version"), "Nix/Home Manager", "agent", "herdr"),
    ProbeSpec("Memex", ("memex", "--version"), "Nix/Home Manager", "agent", "memex"),
    ProbeSpec("Pi", ("pi", "--version"), "Nix/Home Manager", "agent", "pi"),
    ProbeSpec("Treehouse", ("treehouse", "--version"), "Nix/Home Manager", "agent", "treehouse"),
    ProbeSpec("No Mistakes", ("no-mistakes", "--version"), "Nix/Home Manager", "agent", "no-mistakes"),
    ProbeSpec("OpenCode", ("opencode", "--version"), "Nix/Home Manager", "agent", "opencode"),
    ProbeSpec("Docker CLI", ("docker", "--version"), "external host boundary", "linux", "docker"),
    ProbeSpec("Docker Engine", ("docker", "version", "--format", "server={{.Server.Version}}"), "external host boundary", "linux", "docker"),
    ProbeSpec("Docker Compose", ("docker", "compose", "version"), "external host boundary", "linux", "docker"),
    ProbeSpec("Node.js", ("node", "--version"), "Nix/Home Manager", "linux", "node"),
    ProbeSpec("npm", ("npm", "--version"), "Nix/Home Manager", "linux", "npm"),
    ProbeSpec("pnpm", ("pnpm", "--version"), "Nix/Home Manager or external", "linux", "pnpm"),
    ProbeSpec("GitNexus", ("gitnexus", "--version"), "external pinned runtime", "external", "gitnexus", absent_status="optional"),
    ProbeSpec("Nix", ("nix", "--version"), "Nix host", "nix", "nix"),
    ProbeSpec("Home Manager", ("home-manager", "--version"), "Nix/Home Manager", "nix", "home-manager"),
    ProbeSpec("fd", ("fd", "--version"), "Nix/Home Manager", "linux", "fd"),
    ProbeSpec("fzf", ("fzf", "--version"), "Nix/Home Manager", "linux", "fzf"),
    ProbeSpec("ast-grep", ("ast-grep", "--version"), "Nix/Home Manager", "linux", "ast-grep"),
    ProbeSpec("age", ("age", "--version"), "Nix/Home Manager", "linux", "age"),
    ProbeSpec("sops", ("sops", "--version"), "Nix/Home Manager", "linux", "sops"),
    ProbeSpec("gitleaks", ("gitleaks", "version"), "Nix/Home Manager", "linux", "gitleaks"),
    ProbeSpec("actionlint", ("actionlint", "--version"), "Nix/Home Manager", "linux", "actionlint"),
    ProbeSpec("shfmt", ("shfmt", "--version"), "Nix/Home Manager", "linux", "shfmt"),
    ProbeSpec("ShellCheck", ("shellcheck", "--version"), "Nix/Home Manager", "linux", "shellcheck"),
    ProbeSpec("jq", ("jq", "--version"), "Nix/Home Manager", "linux", "jq"),
    ProbeSpec("Zsh", ("zsh", "--version"), "Nix/Home Manager", "linux", "zsh"),
    ProbeSpec("Bash", ("bash", "--version"), "Nix/Home Manager", "linux", "bash"),
    ProbeSpec("Make", ("make", "--version"), "APT/Ubuntu", "linux", "make"),
    ProbeSpec("acpx", ("acpx", "--version"), "Nix/Home Manager", "agent", "acpx"),
    ProbeSpec("gh-axi", ("gh-axi", "--version"), "Nix/Home Manager", "agent", "gh-axi"),
    ProbeSpec("tasks-axi", ("tasks-axi", "--version"), "Nix/Home Manager", "agent", "tasks-axi"),
    ProbeSpec("quota-axi", ("quota-axi", "--version"), "Nix/Home Manager", "agent", "quota-axi"),
    ProbeSpec("chrome-devtools-axi", ("chrome-devtools-axi", "--version"), "Nix/Home Manager", "agent", "chrome-devtools-axi"),
    ProbeSpec("Vercel", ("vercel", "--version"), "Nix/Home Manager", "infra", "vercel"),
    ProbeSpec("Neon", ("neon", "--version"), "Nix/Home Manager", "infra", "neon"),
    ProbeSpec("Cloudflare CLI", ("cf", "--version"), "Nix/Home Manager", "infra", "cf"),
    ProbeSpec("Neon legacy alias", ("neonctl", "--version"), "external legacy alias", "infra", "neonctl", absent_status="optional"),
    ProbeSpec("cloudflared", ("cloudflared", "--version"), "Nix/Home Manager", "infra", "cloudflared"),
    ProbeSpec("Wrangler", ("wrangler", "--version"), "project-local", "infra", "wrangler", absent_status="project-local"),
    ProbeSpec("yq (Mike Farah)", ("yq", "--version"), "Nix/Home Manager", "linux", "yq"),
    ProbeSpec("taplo", ("taplo", "--version"), "Nix/Home Manager", "linux", "taplo"),
    ProbeSpec("act", ("act", "--version"), "Nix/Home Manager", "infra", "act"),
    ProbeSpec("Bats", ("bats", "--version"), "Nix/Home Manager", "linux", "bats"),
    ProbeSpec("nixfmt", ("nixfmt", "--version"), "Nix/Home Manager", "linux", "nixfmt"),
    ProbeSpec("yamllint", ("yamllint", "--version"), "Nix/Home Manager", "linux", "yamllint"),
    ProbeSpec("osv-scanner", ("osv-scanner", "--version"), "Nix/Home Manager", "linux", "osv-scanner"),


]


def _as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _clean_line(value: str | bytes | None, *, limit: int = 220) -> str:
    value = _as_text(value)
    value = value.replace("\r", "\n").replace("\x00", "")
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if not lines:
        return ""
    cleaned = ANSI_ESCAPE_RE.sub("", lines[0])
    cleaned = re.sub(r"[\x01-\x08\x0b-\x1f\x7f]", "", cleaned)
    return cleaned[:limit]


def _first_output_line(result: CommandResult) -> str:
    return _clean_line(result.stdout) or _clean_line(result.stderr)


def _is_wsl() -> bool:
    for candidate in (Path("/proc/sys/kernel/osrelease"), Path("/proc/version")):
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        if "microsoft" in text or "wsl" in text:
            return True
    return False


def _command_path(executable: str | None) -> str:
    if not executable:
        return ""
    return shutil.which(executable) or ""


def classify_owner(path: str, owner_hint: str) -> str:
    if not path:
        return owner_hint
    home = str(Path.home())
    normalized = path.replace("\\", "/")
    resolved = os.path.realpath(path).replace("\\", "/")
    if normalized.startswith("/nix/store/") or "/.nix-profile/" in normalized:
        return "Nix/Home Manager"
    if "/.local/share/cursor-agent/" in normalized:
        return "Cursor agent (session)"
    if resolved.startswith("/mnt/wsl/docker-desktop/"):
        return "Docker Desktop/WSL"
    if normalized.startswith(("/usr/bin/", "/bin/", "/usr/sbin/", "/sbin/")):
        return "APT/Ubuntu"
    if normalized.startswith("/usr/local/"):
        return "external/usr-local"
    if normalized.startswith("/mnt/c/"):
        return "Windows"
    if normalized.startswith(f"{home}/.npm-global/"):
        return "external/npm-global"
    if normalized.startswith(f"{home}/.local/"):
        return "external/local"
    return owner_hint or "unknown"


def classify_path_conflict(row: dict) -> dict:
    """Classify a distinct-target PATH conflict without mutating the host.

    Returns classification metadata:
    - safe-overlap: expected parallels (HM over APT/local) or host boundaries
    - dangerous-shadow: non-authority winner masks Home Manager tooling
    - review: insufficient signal; keep report-only
    """
    winner_owner = row.get("priority_owner") or ""
    winner_path = (row.get("priority_path") or "").replace("\\", "/")
    alternatives = list(row.get("alternatives") or [])
    alt_owners = {(item.get("owner") or "") for item in alternatives}

    if "cursor-agent" in winner_path or winner_owner == "Cursor agent (session)":
        return {
            "classification": "dangerous-shadow",
            "kind": "session-injected",
            "rationale": (
                "Cursor agent session PATH prepend masks Home Manager tooling; "
                "login shells keep HM authority. Do not delete agent binaries."
            ),
            "host_action": "none",
        }

    if winner_owner == "Docker Desktop/WSL" or "Docker Desktop/WSL" in alt_owners:
        return {
            "classification": "safe-overlap",
            "kind": "host-boundary",
            "rationale": "Docker Desktop/WSL CLI boundary; not a Linux user-tool ownership conflict.",
            "host_action": "none",
        }

    if winner_owner == "Nix/Home Manager":
        kind = "hm-authority"
        if "APT/Ubuntu" in alt_owners:
            kind = "nix-apt-parallel"
        elif alt_owners & {"external/local", "external/usr-local", ""}:
            kind = "hm-over-stale-local"
        return {
            "classification": "safe-overlap",
            "kind": kind,
            "rationale": (
                "Home Manager wins PATH resolution; alternate targets stay installed "
                "as legitimate parallels or stale locals (no delete-by-name)."
            ),
            "host_action": "none",
        }

    if "Nix/Home Manager" in alt_owners:
        return {
            "classification": "dangerous-shadow",
            "kind": "non-hm-winner",
            "rationale": (
                "A non-Home-Manager executable wins PATH while an HM alternative exists; "
                "investigate before any host change."
            ),
            "host_action": "review",
        }

    return {
        "classification": "review",
        "kind": "unclassified",
        "rationale": "Distinct targets present; keep report-only until ownership is clear.",
        "host_action": "none",
    }


def _linux_release() -> dict:
    data: dict[str, str] = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" not in line:
                continue
            key, raw = line.split("=", 1)
            data[key] = raw.strip().strip('"')
    except OSError:
        pass
    pretty = data.get("PRETTY_NAME") or platform.platform()
    return {
        "name": "Ubuntu/Linux",
        "category": "linux",
        "status": "ok",
        "version": pretty,
        "path": "/etc/os-release" if data else "",
        "owner": "APT/Ubuntu",
        "source": "os-release",
        "note": "Linux distribution inventory; no update check performed here.",
    }


def _wsl_release() -> dict:
    if not _is_wsl():
        return {
            "name": "WSL",
            "category": "linux",
            "status": "skipped",
            "version": "",
            "path": "",
            "owner": "Windows",
            "source": "platform",
            "note": "Not running under WSL.",
        }
    return {
        "name": "WSL",
        "category": "linux",
        "status": "ok",
        "version": "WSL environment detected",
        "path": "/proc/version",
        "owner": "Windows",
        "source": "platform",
        "note": "Windows-side WSL version is reported in the Windows section when PowerShell is available.",
    }


def probe_linux_tool(spec: ProbeSpec, runner: CommandRunner, timeout: float) -> dict:
    path = _command_path(spec.executable)
    if not spec.command:
        return {}
    if spec.executable and not path:
        return {
            "name": spec.name,
            "category": spec.category,
            "status": spec.absent_status,
            "version": "",
            "path": "",
            "owner": spec.owner_hint,
            "source": "PATH",
            "note": ("Executable not found; no install/update action taken."
                     if spec.absent_status == "missing" else
                     f"Global executable absent by policy ({spec.absent_status}); scoped installation not verified."),
        }
    result = runner.run(spec.command, timeout=timeout)
    status = "ok" if result.returncode == 0 and not result.timed_out else "warn"
    if result.timed_out:
        status = "timeout"
    version = _first_output_line(result)
    if spec.name == "yq (Mike Farah)" and (status != "ok" or "mikefarah/yq" not in version):
        status, version = "unknown", ""
    if spec.owner_hint == "Cursor vendor" and path:
        owner = "Cursor vendor"
    else:
        owner = classify_owner(path, spec.owner_hint)
    if spec.absent_status == "devshell-only" and path.startswith("/nix/store/"):
        owner = "Nix devShell / Python environment"
    if spec.name == "ShellCheck" and result.returncode == 0:
        match = re.search(r"^version:\s*(\S+)", result.stdout, flags=re.MULTILINE)
        if match:
            version = match.group(1)
    return {
        "name": spec.name,
        "category": spec.category,
        "status": status,
        "version": version,
        "path": path,
        "owner": owner,
        "source": " ".join(spec.command),
        "note": "" if status == "ok" else "Version probe failed or timed out; no action taken.",
    }


def _path_entries() -> list[Path]:
    entries = []
    for raw in os.environ.get("PATH", "").split(os.pathsep):
        if raw:
            entries.append(Path(raw))
    return entries


def find_duplicates(names: Iterable[str]) -> list[dict]:
    rows = []
    for name in sorted(set(names)):
        candidates: list[dict] = []
        seen_directories: set[str] = set()
        for directory in _path_entries():
            directory_text = str(directory)
            if directory_text in seen_directories:
                continue
            seen_directories.add(directory_text)
            candidate = directory / name
            try:
                if not candidate.exists() or not os.access(candidate, os.X_OK):
                    continue
                canonical = os.path.realpath(candidate)
            except OSError:
                continue
            try:
                stat = candidate.stat()
                identity = (stat.st_dev, stat.st_ino)
            except OSError:
                identity = None
            if any(
                (identity is not None and item["identity"] == identity)
                or item["canonical"] == canonical
                for item in candidates
            ):
                continue
            path = str(candidate)
            owner = classify_owner(path, "")
            candidates.append(
                {
                    "path": path,
                    "canonical": canonical,
                    "owner": "" if owner == "unknown" else owner,
                    "identity": identity,
                }
            )
        if len(candidates) > 1:
            priority = candidates[0]
            alternatives = candidates[1:]
            row = {
                "name": name,
                "paths": [item["path"] for item in candidates],
                "status": "review",
                "note": "Distinct executable targets found in PATH; report-only, no uninstall/removal.",
                "priority_path": priority["path"],
                "priority_canonical": priority["canonical"],
                "priority_owner": priority["owner"],
                "alternatives": [
                    {
                        "path": item["path"],
                        "canonical": item["canonical"],
                        "owner": item["owner"],
                    }
                    for item in alternatives
                ],
            }
            row.update(classify_path_conflict(row))
            if row.get("classification") == "dangerous-shadow":
                row["status"] = "dangerous-shadow"
            elif row.get("classification") == "safe-overlap":
                row["status"] = "safe-overlap"
            rows.append(row)
    return rows


def windows_inventory(runner: CommandRunner, timeout: float) -> tuple[list[dict], list[str]]:
    powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    if not powershell:
        return [], ["Windows inventory skipped: powershell.exe/pwsh.exe not found."]
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$apps = @(
  @{Name='Docker Desktop'; Id='Docker.DockerDesktop'; Patterns=@('Docker Desktop')},
  @{Name='Cursor'; Id='Anysphere.Cursor'; Patterns=@('Cursor')},
  @{Name='Windows Terminal'; Id='Microsoft.WindowsTerminal'; Patterns=@('Windows Terminal')},
  @{Name='PowerShell'; Id='Microsoft.PowerShell'; Patterns=@('PowerShell 7')},
  @{Name='WSL'; Id='Microsoft.WSL'; Patterns=@('Windows Subsystem for Linux')},
  @{Name='WinGet'; Id='Microsoft.AppInstaller'; Patterns=@('App Installer')},
  @{Name='Obsidian'; Id='Obsidian.Obsidian'; Patterns=@('Obsidian')},
  @{Name='DBeaver'; Id='DBeaver.DBeaver.Community'; Patterns=@('DBeaver')},
  @{Name='GitHub CLI'; Id='GitHub.cli'; Patterns=@('GitHub CLI')}
)
$storePackages = @{
  'Windows Terminal'='Microsoft.WindowsTerminal*'
  'WinGet'='Microsoft.DesktopAppInstaller*'
  'WSL'='MicrosoftCorporationII.WindowsSubsystemForLinux*'
  'PowerShell'='Microsoft.PowerShell'
}
$keys = @(
  'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
  'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
$installed = Get-ItemProperty $keys | Where-Object { $_.DisplayName } |
  Select-Object DisplayName,DisplayVersion,Publisher,InstallLocation
$rows = @()
foreach ($app in $apps) {
  $match = $installed | Where-Object {
    $display = $_.DisplayName
    (($app.Patterns | Where-Object { $display -like "*$_*" }).Count -gt 0) -and
      ($app.Name -ne 'WSL' -or $display -notlike '*Update*')
  } | Sort-Object DisplayVersion -Descending | Select-Object -First 1
  # PowerShell 7.7+ is MSIX-only. Prefer its registered package even when a
  # stale 7.6 MSI uninstall key survives migration; other apps keep the
  # pre-existing registry-first precedence.
  $package = $null
  if ($app.Name -eq 'PowerShell') {
    $package = Get-AppxPackage -Name $storePackages[$app.Name] -ErrorAction SilentlyContinue |
      Sort-Object Version -Descending | Select-Object -First 1
  }
  if ($package -and $app.Name -eq 'PowerShell') {
    $rows += [pscustomobject]@{
      name=$app.Name; id=$app.Id; version=[string]$package.Version;
      path=[string]$package.InstallLocation; status='ok'; owner='Windows';
      source='Windows Appx/MSIX'; note='Registered user package (preferred over MSI records)'
    }
  } elseif ($match) {
    $rows += [pscustomobject]@{
      name=$app.Name; id=$app.Id; version=[string]$match.DisplayVersion;
      path=[string]$match.InstallLocation; status='ok'; owner='Windows';
      source='Windows registry'; note=[string]$match.Publisher
    }
  } else {
    if ($null -eq $package -and $storePackages.ContainsKey($app.Name)) {
      $package = Get-AppxPackage -Name $storePackages[$app.Name] -ErrorAction SilentlyContinue |
        Sort-Object Version -Descending | Select-Object -First 1
    }
    if ($package) {
      $rows += [pscustomobject]@{
        name=$app.Name; id=$app.Id; version=[string]$package.Version;
        path=''; status='ok'; owner='Windows'; source='Windows Appx/MSIX';
        note='User app package'
      }
    } else {
      $rows += [pscustomobject]@{
        name=$app.Name; id=$app.Id; version=''; path=''; status='missing';
        owner='Windows'; source='Windows registry / Appx'; note='Not found'
      }
    }
  }
}
$cv = Get-ItemProperty 'HKLM:\Software\Microsoft\Windows NT\CurrentVersion'
if ($cv) {
  $family = if ([int]$cv.CurrentBuild -ge 22000) { 'Windows 11' } else { 'Windows' }
  $rows += [pscustomobject]@{
    name='Windows'; id='Microsoft.Windows'; version=("$family $($cv.DisplayVersion) (build $($cv.CurrentBuild).$($cv.UBR))");
    path=''; status='ok'; owner='Windows'; source='Windows current-version registry'; note=[string]$cv.EditionID
  }
}
function Add-CommandVersion($name, $command, $arguments, [switch]$ReportMissing) {
  $cmd = Get-Command $command -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd) {
    $value = (& $cmd.Source @arguments 2>$null | Select-Object -First 1)
    $status = if ($LASTEXITCODE -eq 0 -and $value) { 'ok' } else { 'unknown' }
    if ($name -eq 'WSL CLI') { $value = [string]$value -replace '^[^:]+:\s*', '' }
    $script:rows += [pscustomobject]@{
      name=$name; id=$command; version=[string]$value; path=[string]$cmd.Source;
      status=$status; owner='Windows'; source=($command + ' ' + ($arguments -join ' ')); note=''
    }
  } elseif ($ReportMissing) {
    $script:rows += [pscustomobject]@{
      name=$name; id=$command; version=''; path=''; status='missing';
      owner='Windows'; source='Windows PATH'; note='Not found on the inventory process PATH'
    }
  }
}
Add-CommandVersion 'WinGet CLI' 'winget.exe' @('--version')
Add-CommandVersion 'WSL CLI' 'wsl.exe' @('--version')
Add-CommandVersion 'Windows Node.js' 'node.exe' @('--version') -ReportMissing
Add-CommandVersion 'Windows npm' 'npm.cmd' @('--version') -ReportMissing
Add-CommandVersion 'Windows ripgrep' 'rg.exe' @('--version') -ReportMissing
$rows | ConvertTo-Json -Compress -Depth 3
"""
    result = runner.run((powershell, "-NoProfile", "-NonInteractive", "-Command", script), timeout=timeout)
    if result.returncode != 0 or result.timed_out:
        reason = "timed out" if result.timed_out else _first_output_line(result) or "PowerShell failed"
        return [], [f"Windows inventory skipped: {reason}."]
    try:
        parsed = json.loads(result.stdout)
    except json.JSONDecodeError:
        return [], ["Windows inventory skipped: PowerShell returned non-JSON output."]
    if isinstance(parsed, dict):
        parsed = [parsed]
    rows = []
    for row in parsed:
        rows.append(
            {
                "name": str(row.get("name", "")),
                "category": "windows",
                "status": str(row.get("status", "unknown")),
                "version": _clean_line(str(row.get("version", ""))),
                "path": str(row.get("path", "")),
                "owner": str(row.get("owner", "Windows")),
                "source": str(row.get("source", "")),
                "note": str(row.get("note", "")),
                "id": str(row.get("id", "")),
            }
        )
    return rows, []


def firstmate_inventory(repo_root: Path | None = None, checkout: Path | None = None) -> dict:
    """FirstMate is an external pinned source checkout, never an Nix package."""
    repo_root = repo_root or Path(__file__).resolve().parents[1]
    checkout = checkout or Path(os.environ.get("FIRSTMATE_SRC", str(Path.home() / ".local/share/firstmate-src")))
    pin_file = repo_root / "config" / "firstmate-pin"
    pin = ""
    try:
        for raw in pin_file.read_text(encoding="utf-8").splitlines():
            if raw.startswith("SHA="):
                value = raw.partition("=")[2].strip()
                if re.fullmatch(r"[0-9a-f]{40}", value):
                    pin = value
                break
    except OSError:
        pass
    installed = ""
    if (checkout / ".git").is_dir():
        try:
            result = subprocess.run(
                ["git", "-C", str(checkout), "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=3, check=False,
            )
            if result.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", result.stdout.strip()):
                installed = result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    status = "ok" if pin and installed == pin else ("warn" if installed else "missing")
    return {
        "name": "FirstMate", "category": "agent", "status": status,
        "version": (f"{installed[:12]} (pinned SHA)" if installed else "not checked out"),
        "path": str(checkout), "owner": "external pinned checkout",
        "source": "config/firstmate-pin and git HEAD",
        "note": f"pin={pin or 'unknown'}; checkout={installed or 'missing'}; upstream checked separately",
        "pin": pin, "checkout": installed,
    }


def firstmate_upstream_candidate(runner: CommandRunner, timeout: float) -> tuple[dict, str]:
    installed = firstmate_inventory()
    cmd = ("git", "ls-remote", "https://github.com/kunchenguid/firstmate.git", "refs/heads/main")
    result = runner.run(cmd, timeout=min(15.0, max(timeout, 4.0)))
    latest = result.stdout.split()[0] if result.returncode == 0 and result.stdout.split() else ""
    if not re.fullmatch(r"[0-9a-f]{40}", latest):
        latest = ""
    pin = installed.get("pin", "")
    candidate = {
        "name": "FirstMate", "manager": "upstream Git pin",
        "current": (installed.get("checkout", "") or pin or "missing")[:12],
        "available": latest[:12] if latest else "unknown",
        "status": ("manual-review" if latest else "unknown"),
        "scope": "kunchenguid/firstmate main",
        "note": ("upstream matches pinned checkout" if latest and latest == installed.get("checkout", "")
                 else "new upstream commit; requires Pi/Herdr compatibility and idle-supervisor validation"
                 if latest else "upstream unavailable; never claim up to date"),
    }
    return candidate, "FirstMate does not use SemVer releases; upstream commit movement is NOT proof of compatibility."


def _windows_gh_shadow_note(duplicates: list[dict]) -> tuple[dict | None, list[str]]:
    """Best-effort Windows gh shadow summary; never fails inventory collection."""
    try:
        from windows_gh_shadow import build_report, run_windows_diagnose
    except ImportError:
        script_dir = Path(__file__).resolve().parent
        if str(script_dir) not in sys.path:
            sys.path.insert(0, str(script_dir))
        try:
            from windows_gh_shadow import build_report, run_windows_diagnose
        except ImportError:
            return None, ["Windows gh shadow diagnostic skipped: windows_gh_shadow module unavailable."]
    try:
        raw = run_windows_diagnose(timeout=max(WINDOWS_TIMEOUT, 45.0))
        report = build_report(raw, duplicates=duplicates)
    except Exception as exc:  # noqa: BLE001 - inventory must degrade, not fail
        return None, [f"Windows gh shadow diagnostic skipped: {exc}."]
    classification = report.get("classification") or {}
    notes = [
        (
            f"Windows gh shadow: status={classification.get('status')} "
            f"host_action={classification.get('host_action')} — {classification.get('verdict')}"
        ),
        str(classification.get("nix_wsl_boundary") or ""),
    ]
    for hold in classification.get("holds") or []:
        notes.append(f"HOLD [{hold.get('id')}]: {hold.get('reason')}")
    notes = [note for note in notes if note]
    for parallel in report.get("linux_path_parallels") or []:
        if parallel.get("legitimate_parallel"):
            notes.append(
                f"Linux PATH parallel for {parallel.get('name')}: {parallel.get('note')}"
            )
    return report, notes


def collect_inventory(
    runner: CommandRunner | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    include_windows: bool | None = None,
    gh_shadow: bool = True,
) -> dict:
    runner = runner or CommandRunner()
    include_windows = _is_wsl() if include_windows is None else include_windows
    items = [_linux_release(), _wsl_release()]
    items.append(firstmate_inventory())
    items.extend(mcp_launcher_inventory())
    items.extend(home_tunnel_runtime_inventory(runner, timeout=timeout))
    notes = [
        "Inventory is read-only. It probes fixed version commands and reports provenance; it never installs, updates, removes, or activates anything.",
        "Nix/Home Manager packages use reviewed flake locks; Astral binaries use separate reviewed release pins. This inventory never infers upstream freshness.",
        "Linux PATH duplicates that resolve to distinct Nix and APT binaries are legitimate parallels; they stay visible and are not Windows gh shadowing.",
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(probe_linux_tool, spec, runner, timeout) for spec in LINUX_PROBES]
        for future in concurrent.futures.as_completed(futures):
            item = future.result()
            if item:
                items.append(item)
    if include_windows:
        rows, windows_notes = windows_inventory(runner, timeout=max(timeout, WINDOWS_TIMEOUT))
        items.extend(rows)
        notes.extend(windows_notes)
    else:
        notes.append("Windows inventory skipped outside WSL or by request.")
    duplicate_names = [Path(spec.executable).name for spec in LINUX_PROBES if spec.executable]
    duplicates = find_duplicates(duplicate_names)
    dangerous = [row for row in duplicates if row.get("classification") == "dangerous-shadow"]
    if dangerous:
        names = ", ".join(sorted(row["name"] for row in dangerous))
        notes.append(
            f"PATH dangerous-shadow ({len(dangerous)}): {names}. "
            "Session-injected Cursor agent shadows are expected under CURSOR_AGENT; "
            "login PATH must keep Home Manager authority. Never delete by duplicated name alone."
        )
    else:
        notes.append(
            "PATH hygiene: all distinct-target conflicts classified as safe-overlap or review; "
            "no host delete-by-name actions taken."
        )
    windows_gh_shadow = None
    if include_windows and gh_shadow:
        windows_gh_shadow, shadow_notes = _windows_gh_shadow_note(duplicates)
        notes.extend(shadow_notes)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "scope": "Linux/WSL fixed tool inventory plus Windows registry/command inventory when available.",
        "items": sorted(items, key=lambda row: (row.get("category", ""), row.get("name", ""))),
        "duplicates": duplicates,
        "windows_gh_shadow": windows_gh_shadow,
        "notes": notes,
    }


def parse_apt_upgradable(text: str) -> list[dict]:
    rows = []
    pattern = re.compile(r"^(?P<package>[^/\s]+)/\S+\s+(?P<available>\S+)\s+\S+\s+\[upgradable from:\s*(?P<current>[^\]]+)\]")
    for raw in text.replace("\r", "\n").splitlines():
        line = raw.strip()
        match = pattern.match(line)
        if not match:
            continue
        rows.append(
            {
                "name": match.group("package"),
                "manager": "APT",
                "current": match.group("current"),
                "available": match.group("available"),
                "status": "candidate",
                "scope": "APT cache",
                "note": "Read from apt list --upgradable; apt cache freshness depends on the last human apt update.",
            }
        )
    return rows


def parse_winget_upgrade(text: str) -> list[dict]:
    """Parse the fixed-column WinGet upgrade table (English or Spanish locale).

    Do not confuse summary/footer lines with real update candidates.
    No update is installed; only tabular output is parsed.
    """
    cleaned = [
        ANSI_ESCAPE_RE.sub("", line).rstrip()
        for line in text.replace("\r", "\n").splitlines()
    ]
    headers = (
        ("Name", "Id", "Version", "Available", "Source"),
        ("Nombre", "Id", "Versión", "Disponible", "Origen"),
    )
    columns = None
    begin = -1
    for idx, line in enumerate(cleaned):
        for names in headers:
            positions = {name: line.find(name) for name in names}
            if all(positions[name] >= 0 for name in names[:4]) and (
                positions[names[0]] < positions[names[1]] < positions[names[2]] < positions[names[3]]
            ):
                columns = [(name, positions[name]) for name in names if positions[name] >= 0]
                begin = idx
                break
        if columns:
            break
    if not columns:
        return []

    def slice_column(line: str, number: int) -> str:
        start = columns[number][1]
        end = columns[number + 1][1] if number + 1 < len(columns) else len(line)
        return line[start:end].strip()

    rows = []
    for line in cleaned[begin + 1:]:
        if not line.strip() or set(line.strip()) <= {"-"}:
            continue
        name, package_id, current, available = (slice_column(line, i) for i in range(4))
        # Avoid localized footers or malformed/truncated table rows.
        if not package_id or "." not in package_id or not current or not available:
            continue
        rows.append({
            "name": name or package_id,
            "id": package_id,
            "manager": "WinGet",
            "current": current,
            "available": available,
            "status": "candidate",
            "scope": "WinGet",
            "note": "Read from winget upgrade; report-only, no install/update action taken.",
        })
    return rows


def collect_outdated(
    runner: CommandRunner | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    include_windows: bool | None = None,
) -> dict:
    runner = runner or CommandRunner()
    include_windows = _is_wsl() if include_windows is None else include_windows
    notes = [
        "Scope: read-only update candidates from APT cached metadata and WinGet upgrade output when Windows interop is available.",
        "Nix/Home Manager packages are pinned by flake.lock; review with Nix flake CI, never treat absence here as upstream-current.",
        "GitNexus/local/external tools remain manual-review unless their owner has a dedicated read-only status command.",
    ]
    candidates: list[dict] = []
    apt = runner.run(("apt", "list", "--upgradable"), timeout=max(timeout, 8.0))
    if apt.returncode == 0 and not apt.timed_out:
        candidates.extend(parse_apt_upgradable(apt.stdout + "\n" + apt.stderr))
    else:
        notes.append("APT candidates unavailable: apt list --upgradable failed or timed out.")
    if include_windows:
        powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
        if powershell:
            script = "winget upgrade --accept-source-agreements --disable-interactivity"
            winget = runner.run((powershell, "-NoProfile", "-NonInteractive", "-Command", script), timeout=max(timeout, WINDOWS_TIMEOUT))
            if winget.returncode == 0 and not winget.timed_out:
                candidates.extend(parse_winget_upgrade(winget.stdout + "\n" + winget.stderr))
            else:
                notes.append("WinGet candidates unavailable: winget upgrade failed or timed out.")
        else:
            notes.append("WinGet candidates skipped: powershell.exe/pwsh.exe not found.")
    else:
        notes.append("WinGet candidates skipped outside WSL or by request.")
    fm_candidate, fm_note = firstmate_upstream_candidate(runner, timeout)
    candidates.append(fm_candidate)
    notes.append(fm_note)
    candidates.append(
        {
            "name": "Nix/Home Manager flake inputs",
            "manager": "Nix",
            "current": "pinned",
            "available": "manual review",
            "status": "manual-review",
            "scope": "flake.lock",
            "note": "Use reviewed flake.lock changes plus CI/workstation-check; no broad updater is run here.",
        }
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "candidates": sorted(candidates, key=lambda row: (row.get("manager", ""), row.get("name", ""))),
        "notes": notes,
    }


def default_state_dir() -> Path:
    state = os.environ.get("XDG_STATE_HOME")
    if state:
        return Path(state) / "dotfiles" / "versions-inventory"
    return Path.home() / ".local" / "state" / "dotfiles" / "versions-inventory"


def latest_snapshot_path(state_dir: Path | None = None) -> Path:
    base = state_dir or default_state_dir()
    return base / "latest.json"


def save_snapshot(payload: dict, state_dir: Path | None = None) -> Path:
    base = state_dir or default_state_dir()
    snapshots = base / "snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    final_path = snapshots / f"inventory-{stamp}.json"
    data = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(snapshots), delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, final_path)
    latest = base / "latest.json"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(base), delete=False) as tmp:
        tmp.write(data)
        latest_tmp = Path(tmp.name)
    os.replace(latest_tmp, latest)
    return final_path


def load_latest_snapshot(state_dir: Path | None = None) -> dict | None:
    path = latest_snapshot_path(state_dir)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _item_key(item: dict) -> str:
    return f"{item.get('category','')}::{item.get('name','')}"


def diff_inventory(previous: dict | None, current: dict) -> list[dict]:
    if previous is None:
        return []
    old = {_item_key(item): item for item in previous.get("items", [])}
    new = {_item_key(item): item for item in current.get("items", [])}
    rows = []
    for key in sorted(set(old) | set(new)):
        if key not in old:
            rows.append({"change": "added", "name": new[key].get("name", key), "detail": new[key].get("version", "")})
            continue
        if key not in new:
            rows.append({"change": "removed", "name": old[key].get("name", key), "detail": old[key].get("version", "")})
            continue
        changes = []
        for field in ("status", "version", "path", "owner"):
            if old[key].get(field, "") != new[key].get(field, ""):
                changes.append(f"{field}: {old[key].get(field, '')} -> {new[key].get(field, '')}")
        if changes:
            rows.append({"change": "changed", "name": new[key].get("name", key), "detail": "; ".join(changes)})
    return rows


def home_manager_generation_diff(runner: CommandRunner, timeout: float) -> dict:
    if not shutil.which("home-manager") or not shutil.which("nix"):
        return {"status": "skipped", "note": "home-manager or nix not found in PATH.", "lines": []}
    generations = runner.run(("home-manager", "generations"), timeout=timeout)
    if generations.returncode != 0 or generations.timed_out:
        return {"status": "skipped", "note": "home-manager generations failed or timed out.", "lines": []}
    paths = re.findall(r"(/nix/store/\S+)", generations.stdout)
    unique_paths = []
    for path in paths:
        if path not in unique_paths:
            unique_paths.append(path)
    if len(unique_paths) < 2:
        return {"status": "skipped", "note": "Fewer than two Home Manager generations found.", "lines": []}
    diff = runner.run(("nix", "store", "diff-closures", unique_paths[1], unique_paths[0]), timeout=max(timeout, 12.0))
    if diff.returncode != 0 or diff.timed_out:
        return {"status": "warn", "note": "nix store diff-closures failed or timed out.", "lines": []}
    return {
        "status": "ok",
        "note": f"Compared {unique_paths[1]} -> {unique_paths[0]}",
        "lines": [_clean_line(line) for line in diff.stdout.splitlines() if _clean_line(line)],
    }


def collect_diff(
    runner: CommandRunner | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    include_windows: bool | None = None,
    state_dir: Path | None = None,
) -> dict:
    runner = runner or CommandRunner()
    current = collect_inventory(runner, timeout=timeout, include_windows=include_windows)
    previous = load_latest_snapshot(state_dir)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "snapshot": str(latest_snapshot_path(state_dir)),
        "has_previous_snapshot": previous is not None,
        "changes": diff_inventory(previous, current),
        "tooling": tooling_rows(previous, current),
        "home_manager_generations": home_manager_generation_diff(runner, timeout),
        "notes": [
            "Diff is read-only. Ordinary versions/versions-diff do not write snapshots.",
            "Create a comparison baseline explicitly with make versions-snapshot.",
        ],
    }


def _table(rows: list[dict], columns: Sequence[tuple[str, str]]) -> str:
    widths = []
    for key, title in columns:
        values = [title, *[str(row.get(key, "")) for row in rows]]
        widths.append(min(max(len(value) for value in values), 42))
    lines = []
    header = "  ".join(title.ljust(widths[index]) for index, (_key, title) in enumerate(columns))
    lines.append(header)
    lines.append("  ".join("-" * width for width in widths))
    for row in rows:
        cells = []
        for index, (key, _title) in enumerate(columns):
            value = str(row.get(key, ""))
            if len(value) > widths[index]:
                value = value[: widths[index] - 1] + "…"
            cells.append(value.ljust(widths[index]))
        lines.append("  ".join(cells))
    return "\n".join(lines)


def print_inventory(payload: dict) -> None:
    print("WorkstationKit version inventory (read-only)")
    print(f"Generated: {payload['generated_at']}")
    print(_table(payload["items"], [("name", "Tool"), ("status", "Status"), ("version", "Version"), ("owner", "Owner"), ("path", "Path")]))
    if payload.get("duplicates"):
        print("\nDistinct PATH tool conflicts (report-only)")
        for row in payload["duplicates"]:
            owner = f" [{row['priority_owner']}]" if row.get("priority_owner") else ""
            priority_path = row.get("priority_path", row.get("paths", [""])[0])
            priority_canonical = row.get("priority_canonical", os.path.realpath(priority_path))
            classification = row.get("classification") or "review"
            kind = row.get("kind") or ""
            label = f"{classification}/{kind}" if kind else classification
            print(f"- {row['name']} [{label}]: {priority_path} -> {priority_canonical}{owner}")
            for alternative in row.get("alternatives", []):
                owner = f" [{alternative['owner']}]" if alternative.get("owner") else ""
                print(f"  alternative: {alternative['path']} -> {alternative['canonical']}{owner}")
            if row.get("rationale"):
                print(f"  disposition: {row['rationale']}")
    shadow = payload.get("windows_gh_shadow") or {}
    classification = shadow.get("classification") if isinstance(shadow, dict) else None
    if isinstance(classification, dict) and classification.get("status"):
        print("\nWindows GitHub CLI shadow (report-only)")
        print(f"- status: {classification.get('status')} / host_action: {classification.get('host_action')}")
        print(f"- {classification.get('verdict')}")
        for hold in classification.get("holds") or []:
            print(f"- HOLD [{hold.get('id')}]: {hold.get('reason')}")
    print("\nNotes:")
    for note in payload.get("notes", []):
        print(f"- {note}")


def print_outdated(payload: dict) -> None:
    print("WorkstationKit update candidates (read-only)")
    print(f"Generated: {payload['generated_at']}")
    print(_table(payload["candidates"], [("manager", "Manager"), ("name", "Name"), ("current", "Current"), ("available", "Available"), ("status", "Status"), ("scope", "Scope")]))
    print("\nNotes:")
    for note in payload.get("notes", []):
        print(f"- {note}")


def print_diff(payload: dict) -> None:
    print("WorkstationKit version diff (read-only)")
    print(f"Generated: {payload['generated_at']}")
    if payload["has_previous_snapshot"]:
        rows = payload["changes"] or [{"change": "unchanged", "name": "inventory", "detail": "No differences from latest snapshot."}]
    else:
        rows = [{"change": "missing", "name": "snapshot", "detail": f"No previous snapshot at {payload['snapshot']}"}]
    print(_table(rows, [("change", "Change"), ("name", "Name"), ("detail", "Detail")]))
    print("\nAll tracked tools (observed versions; unknown is never updated)")
    print(_table(payload["tooling"], TOOLING_COLUMNS))
    hm = payload["home_manager_generations"]
    print(f"\nHome Manager generations: {hm['status']} - {hm['note']}")
    for line in hm.get("lines", [])[:40]:
        print(f"  {line}")
    print("\nNotes:")
    for note in payload.get("notes", []):
        print(f"- {note}")


TOOLING_COLUMNS = [
    ("category", "Category"), ("name", "Tool"), ("owner", "Owner"),
    ("before", "Before"), ("after", "After"), ("status", "Status"),
]


def mcp_launcher_inventory() -> list[dict]:
    """Read repository intent only. Never inspect runtime config, args or secrets."""
    import yaml

    manifest = Path(__file__).resolve().parents[1] / "ai/assets/mcps/MANIFEST.yaml"
    entries = yaml.safe_load(manifest.read_text(encoding="utf-8"))["mcps"]
    return [
        {
            "category": "mcp", "name": entry["id"],
            "owner": "Home Manager config / " + entry.get("runtime", "unknown"),
            "version": "", "status": "unknown", "path": "",
            "source": "ai/assets/mcps/MANIFEST.yaml",
            "note": "Declared launcher only; server version unknown; never launched.",
        }
        for entry in entries
    ]


def home_tunnel_runtime_inventory(
    runner: CommandRunner,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    pins_path: Path | None = None,
    releases_dir: Path | None = None,
) -> list[dict]:
    """Observe pinned local tunnel releases and the live user unit, without launching MCPs.

    Never read runtime.env or service environment, probe APIs, or start a server.
    An installed release alone does not prove the service is using it.
    """
    pins_path = pins_path or Path(__file__).resolve().parents[1] / "config/home-mcp-tunnel/pins.json"
    releases_dir = releases_dir or Path(
        os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))
    ) / "home-mcp-tunnel/releases"

    names = ("Desktop Commander", "OpenAI Tunnel Client")

    def row(name: str, version: str = "", path: str = "", note: str = "", *, verified: bool = False) -> dict:
        return {
            "name": name, "category": "tunnel", "owner": "HOME DC local (pinned release)",
            "status": "ok" if verified else "unknown",
            "version": version, "path": path, "source": "pins.json / installed release / systemd user unit",
            "note": note,
        }

    try:
        pins = json.loads(pins_path.read_text(encoding="utf-8"))
        dc = pins["desktopCommander"]
        tc = pins["tunnelClient"]
        dc_version, tc_version = dc["version"], tc["version"]
        tc_sha = tc["gitSha"]
        if not all(re.fullmatch(r"[0-9A-Za-z._+-]+", v) for v in (dc_version, tc_version)):
            raise ValueError("invalid pinned version")
        if not re.fullmatch(r"[a-f0-9]{40}", tc_sha):
            raise ValueError("invalid tunnel-client pin")
        # Installer identity: DC version plus the exact npm lock digest.
        dc_lock_id = hashlib.sha256((pins_path.parent / "package-lock.json").read_bytes()).hexdigest()[:16]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [row(name, note=f"Pins unavailable or invalid ({type(exc).__name__}); not verified.") for name in names]

    dc_dir = releases_dir / f"desktop-commander-{dc_version}-lock-{dc_lock_id}"
    dc_pkg = dc_dir / "node_modules/@wonderwhy-er/desktop-commander/package.json"
    dc_entry = dc_dir / "node_modules/@wonderwhy-er/desktop-commander/dist/index.js"
    tc_exe = releases_dir / f"tunnel-client-{tc_version}/tunnel-client"

    try:
        observed_dc = json.loads(dc_pkg.read_text(encoding="utf-8")).get("version", "")
    except (OSError, ValueError, TypeError):
        observed_dc = ""
    dc_ok = observed_dc == dc_version and dc_entry.is_file()

    tc_ok = False
    if tc_exe.is_file() and os.access(tc_exe, os.X_OK):
        try:
            result = runner.run((str(tc_exe), "--version"), timeout=timeout)
            observed_tc = _first_output_line(result)
            tc_ok = (
                result.returncode == 0 and not result.timed_out
                and observed_tc.startswith(f"{tc_version}+{tc_sha} ")
            )
        except OSError:
            pass

    # Compare the active unit command with the exact pinned release paths. The
    # unit's command is only examined in memory, never exported to the report.
    active = False
    unit_command = ""
    try:
        unit = runner.run(
            ("systemctl", "--user", "show", "home-mcp-tunnel.service",
             "--property=ActiveState", "--property=ExecStart", "--no-pager"),
            timeout=timeout,
        )
        if unit.returncode == 0 and not unit.timed_out:
            active = "ActiveState=active" in unit.stdout.splitlines()
            unit_command = unit.stdout
    except OSError:
        pass

    dc_running = dc_ok and active and str(dc_entry) in unit_command
    tc_running = tc_ok and active and str(tc_exe) in unit_command
    active_dc = active_release = ""
    # Read only the release explicitly referenced by the active unit. The Git
    # candidate may differ; its mere installation is not evidence of activation.
    # Legacy version-only and lock-identified releases are both recognized.
    matches = re.findall(re.escape(str(releases_dir)) + r"/(desktop-commander-([0-9]+\.[0-9]+\.[0-9]+)(?:-lock-[0-9a-f]{16})?)/node_modules/@wonderwhy-er/desktop-commander/dist/index\.js", unit_command)
    if active and len(set(matches)) == 1:
        live_release, live_version = matches[0]
        live_dir = releases_dir / f"{live_release}/node_modules/@wonderwhy-er/desktop-commander"
        try:
            if json.loads((live_dir / "package.json").read_text()).get("version") == live_version and (live_dir / "dist/index.js").is_file():
                active_dc, active_release = live_version, live_release
        except (OSError, ValueError, TypeError):
            pass
    # Same version but another release identity (legacy version-only directory
    # or a different lock) is live: report it, never as the current release.
    active_status = "unknown"
    if active_dc:
        active_status = "stale" if active_dc == dc_version and active_release != dc_dir.name else "ok"
    return [
        row(
            "Desktop Commander", observed_dc if dc_ok else "", str(dc_pkg) if dc_ok else "",
            ("Installed package matches pin; active user unit references this release."
             if dc_running else "Pinned release or active user unit not verified; not claiming active."),
            verified=dc_running,
        ) | {"active_version": active_dc, "active_release": active_release, "active_status": active_status},
        row(
            "OpenAI Tunnel Client", tc_version if tc_ok else "", str(tc_exe) if tc_ok else "",
            ("Version/SHA match pin; active user unit references this release."
             if tc_running else "Pinned release or active user unit not verified; not claiming active."),
            verified=tc_running,
        ),
    ]

def tooling_rows(previous: dict | None, current: dict) -> list[dict]:
    """Full outer comparison, retaining unavailable observations and unchanged rows."""
    old = {_item_key(item): item for item in (previous or {}).get("items", [])}
    new = {_item_key(item): item for item in current.get("items", [])}
    # A whole scope absent from the baseline (e.g. Windows probes unavailable)
    # was not observed; it must not read as newly added tooling.
    baseline_categories = {item.get("category", "") for item in old.values()}

    def observed(item, category=""):
        if item is None:
            return "not observed" if category not in baseline_categories else "not tracked"
        if item.get("status") in {"project-local", "devshell-only", "optional"}:
            return item["status"] + " (not globally installed)"
        if item.get("status") == "missing":
            return "missing"
        # A package version may be known even when Desktop Commander's active
        # user unit cannot be verified. Preserve that installed version without
        # promoting the probe to active/healthy.
        if item.get("name") == "Desktop Commander" and item.get("version"):
            return item["version"]
        if item.get("status") != "ok":
            return "unknown"
        if not item.get("version"):
            return "unknown"
        return item["version"]

    rows = []
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key), new.get(key)
        item = b or a
        before, after = observed(a, item.get("category", "")), observed(b, item.get("category", ""))
        if b and b.get("status") in {"project-local", "devshell-only", "optional"}:
            status = b["status"]
        elif a is None:
            status = "no baseline" if before == "not observed" else "added"
        elif b is None:
            status = "removed"
        elif "missing" in (before, after):
            status = "missing" if before == after else "availability changed"
        elif b and b.get("status") not in {"ok", "project-local", "devshell-only", "optional"}:
            status = "unknown"
        elif a.get("status") in {"project-local", "devshell-only", "optional"}:
            status = "scope changed"
        elif a and a.get("status") != "ok" and b and b.get("status") == "ok":
            status = "verification improved"
        elif "unknown" in (before, after):
            # An unversioned observation never proves a version change.
            status = "unknown"
        elif before != after:
            status = "version changed"
        elif a.get("owner") != b.get("owner") or a.get("path") != b.get("path"):
            status = "provenance changed"
        else:
            status = "unchanged"
        rows.append({"category": item.get("category", ""), "name": item["name"],
                     "owner": item.get("owner", "unknown"), "before": before,
                     "after": after, "status": status, "id": item.get("id", ""),
                     "before_probe_state": a.get("status", "not-observed") if a else "not-observed",
                     "after_probe_state": b.get("status", "not-observed") if b else "not-observed"})
    return rows


def _md_cell(value) -> str:
    import html

    return html.escape(str(value)).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")


def tooling_markdown(rows: list[dict], columns: Sequence[tuple[str, str]] = TOOLING_COLUMNS) -> str:
    lines = ["| " + " | ".join(title for _, title in columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    lines.extend("| " + " | ".join(_md_cell(row.get(key, "")) for key, _ in columns) + " |" for row in rows)
    return "\n".join(lines)


# One report per maintenance run: Windows + WSL, observed before APT and after
# the last stage. Groups only order rows; every tracked tool is still listed.
REPORT_COLUMNS = [
    ("scope", "Scope"), ("name", "Tool"), ("owner", "Owner / provenance"),
    ("before", "Installed before"), ("installed_state", "Installed / observed after"),
    ("approved_state", "Approved state"), ("upstream_state", "Upstream / candidate state"),
    ("run_state", "Run state"),
]
PIN_OWNED_REPORT_NAMES = {"ruff", "ty", "uv", "Neon", "Vercel", "Cloudflare CLI", "cf",
                          "cloudflared", "Desktop Commander"}
FOCUS_GROUPS = [
    ("WSL and Windows platform", {"WSL", "WSL CLI", "Windows", "Ubuntu/Linux", "WinGet", "WinGet CLI",
                                  "PowerShell", "Windows Terminal"}),
    ("Nix / Home Manager", {"Nix", "Home Manager"}),
    ("Python: uv, ruff, ty, pyright", {"Python", "pip", "uv", "ruff", "ty", "pyright", "pytest"}),
    ("HOME Desktop Commander (local)", {"Desktop Commander", "OpenAI Tunnel Client"}),
    ("AI coding agents", {"Claude", "Codex", "OpenCode", "Cursor", "Cursor Agent", "Cursor Agent (agent)"}),
    ("Docker", {"Docker CLI", "Docker Engine", "Docker Compose", "Docker Desktop"}),
    ("Git and GitHub CLI", {"git", "GitHub CLI"}),
    ("Cloud CLIs", {"Vercel", "Neon", "Neon legacy alias", "cloudflared", "Wrangler"}),
]
WINGET_RELEVANT_IDS = {
    "Microsoft.WSL", "Canonical.Ubuntu", "Microsoft.PowerShell", "Microsoft.WindowsTerminal",
    "Microsoft.AppInstaller", "Docker.DockerDesktop", "Anysphere.Cursor", "Git.Git", "GitHub.cli",
    "Microsoft.VisualStudioCode", "Google.Chrome.EXE", "Anthropic.Claude", "OpenAI.ChatGPT", "OpenAI.Codex",
    "OpenJS.NodeJS.LTS", "BurntSushi.ripgrep.MSVC",
}
EVENT_LABELS = {
    "UPDATED": "updated", "HELD": "held (intentional)", "PHASED": "deferred (phased rollout, benign)",
    "SKIPPED": "skipped (not applied)", "WARN": "warning", "FAIL": "FAILED",
    "RESTART_REQUIRED": "restart required",
    "RESTART_NOT_REQUIRED": "restart not required (verified)",
    "RESTART_UNKNOWN": "restart unknown (actionable evidence gap)",
    "RESTART_NOT_PROBED": "restart not probed (expected)",
}


def _read_tsv(path: Path | None) -> list[dict]:
    import csv

    if path is None or not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)]


def load_winget_evidence(winget_dir: Path | None) -> dict:
    """Reuse WinGet stage evidence; never re-run winget for the report."""
    if winget_dir is None:
        return {"observed": False, "inventory": [], "results": {}}
    inventory = _read_tsv(winget_dir / "windows-winget-inventory.tsv")
    results = {row.get("package_id", ""): row for row in _read_tsv(winget_dir / "windows-winget-results.tsv")}
    return {"observed": bool(inventory or results), "inventory": inventory, "results": results}


def _winget_result_text(result: dict) -> str:
    status = result.get("status", "")
    target = result.get("version_target") or result.get("version_after") or "?"
    if status == "OK":
        return f"updated -> {result.get('version_after') or 'unknown/not verified'} (verified)"
    if status == "HOLD":
        known = "known MSI->MSIX migration" if "MSIX" in result.get("message", "") else "intentional pin"
        return f"held: {known}; candidate {target} not applied"
    if status == "WARN" and str(result.get("exit_code", "")) == "0":
        return (f"PENDING_VERIFICATION: installer exit=0; observed {result.get('version_after') or 'unknown'}; "
                f"target {target}"
                + ("; after restarting ChatGPT use maintenance-reverify-chatgpt (read-only)"
                   if result.get("package_id") == "OpenAI.ChatGPT" else ""))
    if status == "FAIL":
        return f"FAILED exit={result.get('exit_code') or '?'}; candidate {target}"
    return f"warning: {result.get('message') or 'not verified'}"


def _decorate_report_rows(rows: list[dict], winget: dict) -> list[dict]:
    by_id: dict[str, list[dict]] = {}
    for row in winget["inventory"]:
        by_id.setdefault(row.get("package_id", ""), []).append(row)
    out = []
    for row in rows:
        row = dict(row)
        row["scope"] = "Windows" if row.get("category") == "windows" else "WSL"
        package_id = row.get("id", "")
        result = winget["results"].get(package_id)
        listed = by_id.get(package_id, [])
        if result or listed:
            row["owner"] = f"{row['owner']} (WinGet {package_id})"
        if result:
            row["available"] = result.get("version_target") or "unknown"
            row["status"] = f"{row['status']}; WinGet {_winget_result_text(result)}"
            verified_after = result.get("version_after", "")
            if result.get("status") == "OK" and verified_after and row["after"] in {"missing", "unknown", "not observed"}:
                row["after"] = verified_after
                base_state = ("version changed" if row["before"] not in
                              {"missing", "unknown", "not observed", "not tracked"}
                              else "availability changed")
                row["status"] = base_state + "; package-specific WinGet verification reconciled broad inventory miss"
        elif listed and any(entry.get("available_version") for entry in listed):
            row["available"] = next(e["available_version"] for e in listed if e.get("available_version"))
            row["status"] = f"{row['status']}; update available, not applied"
        elif listed:
            row["available"] = "none offered (WinGet)"
        elif row["name"] in {"uv", "ruff", "ty"}:
            row["available"] = "release-pin owned (Astral PR)"
        elif row["owner"].startswith("Nix") or "Home Manager" in row["owner"]:
            row["available"] = "lock-owned (flake PR)"
        else:
            row["available"] = "not observed"
        # Compatibility for saved snapshots predating scoped absence statuses.
        if row["name"] == "Wrangler" and row["after"] == "missing" and row["owner"] == "project-local":
            row["available"] = "project-local"
            row["status"] = "project-local only (no global install by policy)"
        if row["status"] in {"project-local", "devshell-only", "optional"}:
            row["available"] = "not observed (" + row["status"] + ")"
        row["installed_state"] = row["after"]
        row["approved_state"] = ("PIN_OWNED (see exact pin table)"
                                 if row["name"] in PIN_OWNED_REPORT_NAMES else "NOT_TRACKED")
        row["upstream_state"] = row["available"] if row["available"] != "not observed" else "NOT_PROBED"
        row["run_state"] = row["status"]
        out.append(row)
    return out


def _winget_section(winget: dict) -> list[str]:
    lines = ["## Windows WinGet evidence (from this run's WinGet stage)", ""]
    if not winget["observed"]:
        return lines + ["WinGet evidence not observed for this run (stage skipped or unavailable).", ""]
    inventory = winget["inventory"]
    repeated = sorted({row.get("package_id", "") for row in inventory if int(row.get("duplicate_count") or 1) > 1})
    coverage = {}
    for row in inventory:
        coverage[row.get("coverage_status", "")] = coverage.get(row.get("coverage_status", ""), 0) + 1
    lines.append(
        f"- Listed rows: {len(inventory)}; upgradeable: {coverage.get('upgradeable', 0)}; "
        f"unknown available version: {coverage.get('unknown-version', 0)}; "
        f"ambiguous/unmanaged: {coverage.get('ambiguous-or-unmanaged', 0)}"
    )
    if repeated:
        lines.append(
            f"- Repeated package IDs: {len(repeated)} (informational, not a problem: framework runtimes such as "
            "WindowsAppRuntime/VCLibs/UI.Xaml register one entry per architecture or version)"
        )
    lines.append("- Full per-package evidence: winget-results/windows-winget-inventory.tsv in the Windows run directory")
    lines.append("")
    seen: dict[str, dict] = {}
    for row in inventory:
        package_id = row.get("package_id", "")
        relevant = (package_id in WINGET_RELEVANT_IDS or row.get("available_version")
                    or package_id in winget["results"])
        if not relevant:
            continue
        entry = seen.setdefault(package_id, {"name": row.get("package_name", ""), "id": package_id,
                                             "installed": [], "available": row.get("available_version", "")})
        if row.get("installed_version") and row["installed_version"] not in entry["installed"]:
            entry["installed"].append(row["installed_version"])
    for package_id, result in winget["results"].items():
        seen.setdefault(package_id, {"name": result.get("package_name", ""), "id": package_id,
                                     "installed": [result.get("version_before", "")],
                                     "available": result.get("version_target", "")})
    table = []
    for package_id in sorted(seen):
        entry = seen[package_id]
        result = winget["results"].get(package_id)
        if result:
            outcome = _winget_result_text(result)
        elif entry["available"]:
            outcome = "update available, not applied"
        else:
            outcome = "current (no update offered)"
        table.append({"name": entry["name"], "id": package_id,
                      "installed": ", ".join(entry["installed"]) or "unknown",
                      "available": entry["available"] or "none", "outcome": outcome})
    if table:
        lines.append(tooling_markdown(table, [("name", "Package"), ("id", "WinGet id"),
                                              ("installed", "Installed (pre-upgrade list)"),
                                              ("available", "Available"), ("outcome", "Outcome")]))
        lines.append("")
    return lines


def _freshness_helper():
    import importlib.util

    path = Path(__file__).resolve().parent / "maintenance/tooling_freshness.py"
    spec = importlib.util.spec_from_file_location("tooling_freshness", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tooling_report_markdown(
    before: dict | None,
    after: dict,
    *,
    events: list[dict] | None = None,
    winget: dict | None = None,
    run_id: str = "",
    freshness: dict | None = None,
) -> str:
    # Repeated markers/log imports describe the same event, not another update.
    events = list({tuple(event.get(key, "") for key in
                         ("phase", "state", "item", "before", "after")): event
                   for event in (events or [])}.values())
    winget = winget or load_winget_evidence(None)
    rows = _decorate_report_rows(tooling_rows(before, after), winget)
    windows_observed = any(row["scope"] == "Windows" and row["after"] not in {"not tracked", "missing"} for row in rows)
    title = f"# Tooling report{f' - maintenance run {run_id}' if run_id else ''}"
    lines = [title, ""]
    lines.append(f"- Before: {before.get('generated_at', 'unknown') if before else 'not observed (no pre-maintenance baseline)'}")
    lines.append(f"- After: {after.get('generated_at', 'unknown')}")
    lines.append(f"- Windows inventory: {'observed' if windows_observed else 'not observed in this run'}")
    lines.append(
        "- Legend: Before/Current are versions observed by read-only probes (before APT, after the last stage); "
        "Available comes only from this run's package-manager evidence; unknown = probe ran but no version; "
        "not observed = no probe/evidence; nothing is inferred. "
        "Status describes this run only: UNCHANGED does not mean latest. See pin-owned upstream freshness below."
    )
    lines.append("")
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"].split(";")[0]] = counts.get(row["status"].split(";")[0], 0) + 1
    tally: dict[str, int] = {}
    for event in events:
        tally[event.get("state", "")] = tally.get(event.get("state", ""), 0) + 1
    lines.append("## Summary")
    lines.append("")
    lines.append(
        f"- Tools: {len(rows)} (WSL {sum(r['scope'] == 'WSL' for r in rows)}, "
        f"Windows {sum(r['scope'] == 'Windows' for r in rows)}); "
        + ", ".join(f"{name}: {count}" for name, count in sorted(counts.items()))
    )
    version_changes = counts.get("version changed", 0)
    installations = sum(row["before"] == "missing" and row["after"] not in
                        {"missing", "unknown", "not tracked", "not observed"} and
                        row["status"].split(";")[0] == "availability changed" for row in rows)
    lines.append(f"- Observed versions: {version_changes} changes; {installations} new installations "
                 "(confirmed missing before, version observed after).")
    lines.append("- Counts are separate: maintenance events describe manager evidence; observed changes "
                 "describe scope/tool rows and may include several tools per event. "
                 "Do not add these counts; no baseline/unknown does not prove an installation.")
    if events:
        parts = [f"{label}: {tally[state]}" for state, label in EVENT_LABELS.items() if tally.get(state)]
        lines.append("- Maintenance events (deduplicated): " + (", ".join(parts) or "no updates, holds, deferrals or failures"))
    else:
        lines.append("- Maintenance events: not observed (report rendered without the run's event log)")
    lines.append("")
    restart_events = [
        event for event in events
        if event.get("phase") == "Restart assessment"
        or event.get("item", "").endswith("restart assessment")
    ]
    lines.append("## Restart assessment (read-only; no restart performed)")
    lines.append("")
    if restart_events:
        lines.append(tooling_markdown(
            restart_events,
            [("item", "Component"), ("state", "Evidence state"), ("after", "Assessment"),
             ("message", "Basis / next step")],
        ))
    else:
        lines.append("No restart evidence was captured; assessment is RESTART_UNKNOWN, not success.")
    lines.append("")
    notable = [event for event in events if event.get("state") in EVENT_LABELS]
    if notable:
        lines.append("## Updates, holds, deferrals and failures")
        lines.append("")
        lines.append(tooling_markdown(
            [{**event, "result": EVENT_LABELS[event["state"]]} for event in notable],
            [("phase", "Phase"), ("result", "Result"), ("item", "Item"), ("before", "Before"),
             ("after", "After"), ("message", "Note")],
        ))
        lines.append("")
    grouped = set()
    lines.append("## Focus tooling")
    lines.append("")
    for label, names in FOCUS_GROUPS:
        group = [row for row in rows if row["name"] in names and row.get("category") != "mcp"]
        if not group:
            continue
        grouped.update(id(row) for row in group)
        lines.append(f"### {label}")
        lines.append("")
        lines.append(tooling_markdown(group, REPORT_COLUMNS))
        lines.append("")
    rest = [row for row in rows if id(row) not in grouped]
    if rest:
        lines.append("## Other tracked tools")
        lines.append("")
        lines.append(tooling_markdown(rest, REPORT_COLUMNS))
        lines.append("")
    lines.extend(["## Pin-owned upstream freshness", "",
                  ("Run Status describes local change only: UNCHANGED does not mean latest. "
                  "Freshness compares the observed installation and approved Git HEAD pin with upstream. "
                  "UP TO DATE requires evidence under six hours old; failures/offline are UNVERIFIED. "
                  "HOLD requires an explicit reason from the reviewed pin owner. "
                  "Desktop Commander compares the active unit release separately from the staged Git candidate. "
                  "Review the pin update PR before activation."), ""])
    freshness = freshness or after.get("freshness", {})
    lines.append(f"- Freshness evaluated at: {_md_cell(freshness.get('evaluated_at', 'not checked'))} (saved report, not live status)")
    lines.append("")
    freshness_rows = _freshness_helper().rows(after.get("items", []), freshness)
    if freshness_rows:
        lines.append(tooling_markdown(freshness_rows, [
            ("name", "Tool"), ("pin", "Approved Git pin"), ("latest", "Latest upstream"),
            ("freshness", "Freshness"), ("installed", "Observed installed"),
            ("active", "Observed active / DC unit"), ("candidate", "Reviewed candidate"),
            ("checked", "Last checked (UTC)"),
            ("evidence", "Cache age"), ("attempted", "Last attempted (UTC)"), ("note", "Check / hold note"),
            ("source", "Upstream evidence"), ("pr", "Relevant PR"),
        ]))
    else:
        lines.append("Upstream freshness not checked for these tools (UNVERIFIED).")
    lines.append("")
    lines.extend(_winget_section(winget))
    notes = list(after.get("notes", []))
    if notes:
        lines.append("## Inventory notes")
        lines.append("")
        lines.extend(f"- {_md_cell(note)}" for note in notes)
        lines.append("")
    return "\n".join(lines)


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="Per-probe timeout in seconds.")
    windows = parser.add_mutually_exclusive_group()
    windows.add_argument("--include-windows", action="store_true", help="Probe Windows from WSL even if auto-detection fails.")
    windows.add_argument("--skip-windows", action="store_true", help="Skip Windows PowerShell/WinGet probes.")
    parser.add_argument("--skip-gh-shadow", action="store_true", help="Skip the extra Windows gh shadow diagnostic.")


def _include_windows_arg(args: argparse.Namespace) -> bool | None:
    if args.include_windows:
        return True
    if args.skip_windows:
        return False
    return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("inventory", "outdated", "diff", "snapshot"):
        subparser = subparsers.add_parser(name)
        _add_common_options(subparser)
        if name in {"diff", "snapshot"}:
            subparser.add_argument("--state-dir", type=Path, default=None, help="Override XDG state directory for tests/manual inspection.")
    report = subparsers.add_parser("report", help="Compare saved inventories with bounded read-only upstream checks.")
    report.add_argument("--before", type=Path, default=None, help="Pre-maintenance inventory; omit when not observed.")
    report.add_argument("--after", type=Path, required=True)
    report.add_argument("--events", type=Path, default=None, help="maintenance-events.tsv from manual-windows.ps1.")
    report.add_argument("--winget-dir", type=Path, default=None, help="WinGet stage evidence directory (TSV).")
    report.add_argument("--run-id", default="")
    report.add_argument("--json", action="store_true")
    report.add_argument("--offline", action="store_true", help="Disable upstream requests; cached evidence is UNVERIFIED.")
    report.add_argument("--freshness-cache", type=Path, help="Override the upstream snapshot cache.")
    report.add_argument("--freshness-evidence", type=Path, help="Render supplied upstream evidence without requests or cache writes.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "report":
        after = json.loads(args.after.read_text(encoding="utf-8"))
        after = after.get("payload", after)
        before = None
        if args.before is not None:
            before = json.loads(args.before.read_text(encoding="utf-8"))
            before = before.get("payload", before)
        if args.json:
            print(json.dumps(tooling_rows(before, after), indent=2))
            return 0
        helper = _freshness_helper()
        freshness = (json.loads(args.freshness_evidence.read_text()) if args.freshness_evidence else
                     helper.collect(Path(__file__).resolve().parents[1],
                                    [item["name"] for item in after.get("items", [])],
                                    cache=args.freshness_cache, offline=args.offline))
        print(tooling_report_markdown(
            before, after, events=_read_tsv(args.events), winget=load_winget_evidence(args.winget_dir),
            run_id=args.run_id, freshness=freshness,
        ))
        return 0
    runner = CommandRunner()
    include_windows = _include_windows_arg(args)
    if args.command == "inventory":
        payload = collect_inventory(runner, timeout=args.timeout, include_windows=include_windows,
                                    gh_shadow=not args.skip_gh_shadow)
        if args.json:
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print_inventory(payload)
        return 0
    if args.command == "outdated":
        payload = collect_outdated(runner, timeout=args.timeout, include_windows=include_windows)
        if args.json:
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print_outdated(payload)
        return 0
    if args.command == "diff":
        payload = collect_diff(runner, timeout=args.timeout, include_windows=include_windows, state_dir=args.state_dir)
        if args.json:
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print_diff(payload)
        return 0
    if args.command == "snapshot":
        payload = collect_inventory(runner, timeout=args.timeout, include_windows=include_windows,
                                    gh_shadow=not args.skip_gh_shadow)
        path = save_snapshot(payload, state_dir=args.state_dir)
        if args.json:
            print(json.dumps({"snapshot": str(path), "latest": str(latest_snapshot_path(args.state_dir)), "payload": payload}, indent=2, sort_keys=True))
        else:
            print(f"Saved version inventory snapshot: {path}")
            print(f"Updated latest snapshot pointer: {latest_snapshot_path(args.state_dir)}")
        return 0
    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
