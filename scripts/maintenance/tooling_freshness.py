"""Bounded read-only release evidence for the inventory's explicit reviewed pins."""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = ("ruff", "ty", "uv", "neon", "vercel", "cloudflare-cli", "cloudflared", "desktop-commander")
ALIASES = {"Neon": "neon", "Vercel": "vercel", "Cloudflare CLI": "cloudflare-cli",
           "cf": "cloudflare-cli", "Desktop Commander": "desktop-commander"}
OWNERS = {"neon": "nix/pkgs/neon-cli.nix", "vercel": "nix/pkgs/vercel-native.nix",
          "cloudflare-cli": "nix/pkgs/cloudflare-cli.nix", "cloudflared": "nix/pkgs/cloudflared.nix"}
# Reuse the upstream watcher's validators and registry/release detectors, with
# this report's bounded transport. Importing it performs no I/O or proposals.
_spec = importlib.util.spec_from_file_location("tooling_upstream_pins", Path(__file__).resolve().parents[1] / "upstream_pins.py")
upstream = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = upstream
_spec.loader.exec_module(upstream)
TTL = 6 * 3600
RETRY = 15 * 60
VERSION = re.compile(r"(?:v)?(\d+\.\d+\.\d+)")


def version(value):
    match = VERSION.fullmatch(str(value))
    return tuple(map(int, match[1].split("."))) if match else None


def age(timestamp, now):
    try:
        seconds = int((now - dt.datetime.fromisoformat(timestamp)).total_seconds())
        return seconds if seconds >= 0 else None
    except (ValueError, TypeError, AttributeError):
        return None


def committed_file(root, path):
    """Read reviewed Git intent without evaluating Nix or touching live profiles."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "show", f"HEAD:{path}"],
            capture_output=True, text=True, timeout=2, check=False,
        )
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def approved_pins(root):
    pins = dict(re.findall(
        r'(?m)^  (ruff|ty|uv) = mkAstralBinary \{\s*pname = "\1";\s*version = "([0-9.]+)";',
        committed_file(root, "nix/pkgs/astral-binaries.nix"),
    ))
    for name, path in OWNERS.items():
        matches = upstream.NIX_VERSION_RE.findall(committed_file(root, path))
        if len(matches) == 1:
            pins[name] = matches[0]
    try:
        pins["desktop-commander"] = json.loads(committed_file(root, str(upstream.PINS)))["desktopCommander"]["version"]
    except (ValueError, KeyError, TypeError):
        pass
    return pins


def review_decisions(root):
    """HOLD markers live next to the single Nix pin owner, outside the cache."""
    decisions = {}
    for name in ("neon", "cloudflare-cli"):
        match = re.search(r"(?m)^  # freshness-hold: (\S+) (.+)$", committed_file(root, OWNERS[name]))
        if match:
            decisions[name] = {"candidate": match[1], "hold": match[2]}
    return decisions


def bounded_get(url, limit=1048576):
    """curl bounds DNS, response size and total time; no ambient credentials."""
    result = subprocess.run(
        ["curl", "--disable", "--fail", "--silent", "--show-error", "--proto", "=https",
         "--connect-timeout", "2", "--max-time", "3", "--max-filesize", str(min(limit, 1048576)),
         "--header", "Accept: application/json", url],
        capture_output=True, text=True, timeout=4, check=False,
    )
    if result.returncode:
        raise ValueError("upstream request failed")
    return result.stdout.encode()


def fetch_release(tool):
    if tool in ("ruff", "ty", "uv", "cloudflared"):
        repository = f"astral-sh/{tool}" if tool != "cloudflared" else "cloudflare/cloudflared"
        release = upstream.github_latest(bounded_get, repository)
        return {"latest": release["tag_name"].removeprefix("v"),
                "source": f"{upstream.GITHUB}/repos/{repository}/releases/latest"}
    package = {"neon": "neon", "vercel": "@vercel/vc-native-linux-x64",
               "desktop-commander": "@wonderwhy-er/desktop-commander", "cloudflare-cli": "cf"}[tool]
    latest = (upstream.cloudflare_candidate(bounded_get) if tool == "cloudflare-cli"
              else upstream.npm_latest(bounded_get, package)["version"])
    return {"latest": latest, "source": f"{upstream.NPM}/{upstream.urllib.parse.quote(package, safe='@')}/latest"}


def collect(root, names, *, cache=None, offline=False, now=None, fetch=fetch_release):
    now = now or dt.datetime.now(dt.UTC)
    timestamp = now.isoformat(timespec="seconds")
    cache = cache or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "dotfiles/tooling-upstream.json"
    try:
        saved = json.loads(cache.read_text())
        if not isinstance(saved, dict):
            saved = {}
    except (OSError, ValueError):
        saved = {}
    pins = approved_pins(root)
    selected = sorted({ALIASES.get(name, name) for name in names} & set(TOOLS))

    def check(tool):
        old = saved.get(tool, {})
        old = old if isinstance(old, dict) else {}
        checked_age = age(old.get("checked_at"), now)
        attempt_age = age(old.get("attempted_at"), now)
        if offline:
            return {**old, "error": "offline: upstream not checked"}
        if not old.get("error") and checked_age is not None and checked_age < TTL:
            return old
        if old.get("error") and attempt_age is not None and attempt_age < RETRY:
            return old
        try:
            return {**fetch(tool), "checked_at": timestamp, "attempted_at": timestamp}
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            return {**old, "attempted_at": timestamp, "error": "upstream unavailable or invalid response"}

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        evidence = dict(zip(selected, pool.map(check, selected), strict=True))
    if selected and not offline:
        pending = None
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", dir=cache.parent, delete=False) as stream:
                pending = Path(stream.name)
                json.dump({**saved, **evidence}, stream)
            pending.replace(cache)
        except OSError:
            for entry in evidence.values():
                entry["cache_error"] = "cache could not be saved"
        finally:
            if pending is not None:
                try:
                    pending.unlink(missing_ok=True)
                except OSError:
                    pass
    return {"evaluated_at": timestamp, "pins": pins, "decisions": review_decisions(root), "tools": evidence}


def rows(items, evidence):
    now = evidence.get("evaluated_at", "")
    try:
        now = dt.datetime.fromisoformat(now)
    except (ValueError, AttributeError):
        now = dt.datetime.now(dt.UTC)
    out = []
    grouped = {}
    for item in items:
        name = ALIASES.get(item.get("name"), item.get("name"))
        if name not in TOOLS or item.get("category") in ("windows", "mcp"):
            continue
        grouped.setdefault(name, []).append(item)
    for name, observations in grouped.items():
        item = observations[0]
        # Identical observations collapse; conflicting scopes remain unknown.
        conflict = len({(i.get("version"), i.get("status"), i.get("active_version")) for i in observations}) > 1
        entry = evidence.get("tools", {}).get(name, {})
        pin = evidence.get("pins", {}).get(name, "")
        latest = entry.get("latest", "")
        seconds = age(entry.get("checked_at"), now)
        raw = str(item.get("version", "")).split()
        installed = next((part for part in raw if re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", part)), "")
        active = item.get("active_version", "") if name == "desktop-commander" else (installed if item.get("status") == "ok" else "")
        observed = active if name == "desktop-commander" else installed
        observed_ok = item.get("active_status") == "ok" if name == "desktop-commander" else item.get("status") == "ok"
        verified = (not conflict and seconds is not None and seconds < TTL and not entry.get("error")
                    and version(latest) and version(pin) and version(observed) and observed_ok)
        freshness = "UNVERIFIED"
        if verified:
            if version(latest) > min(version(pin), version(observed)):
                freshness = "UPDATE AVAILABLE"
            elif version(latest) == version(pin) == version(observed):
                freshness = "UP TO DATE"
        # Holds require explicit supplied evidence; a pin alone is never a hold.
        decision = evidence.get("decisions", {}).get(name, {})
        hold = decision.get("hold") or entry.get("hold")
        if hold:
            freshness = "HOLD"
        pr = entry.get("pr", "")
        if not re.fullmatch(r"https://github.com/jesuserro/workstationkit/pull/[0-9]+", pr):
            pr = "not observed"
        out.append({"name": name, "pin": pin or "unknown", "latest": latest or "not observed",
                    "checked": entry.get("checked_at") or "not checked", "freshness": freshness,
                    "attempted": entry.get("attempted_at") or "not observed",
                    "evidence": f"age={seconds}s" if seconds is not None else "age=unknown",
                    "installed": installed or "not observed", "active": active or "not verified",
                    "candidate": decision.get("candidate", pin if name == "desktop-commander" else "") or "not observed",
                    "note": "; ".join([str(entry[k]) for k in ("error", "cache_error") if entry.get(k)]
                                      + ([str(hold)] if hold else [])
                                      + (["conflicting observations"] if conflict else [])),
                    "source": entry.get("source", "not observed"), "pr": pr})
    return out
