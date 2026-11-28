#!/usr/bin/env python3
"""Read-only Windows GitHub CLI shadow diagnostic and classification (previous review)."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parents[1]
DIAGNOSE_PS1 = REPO_ROOT / "config" / "windows" / "Diagnose-GitHubCliShadow.ps1"
VERSION_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?")

KNOWN_GOOD_ROLLBACK = (
    "Host left unchanged by this Dotfiles diagnostic. Session PATH prepend rolls back "
    "by opening a new PowerShell process. Profile-common session prefer rolls back by "
    "restoring the previous profile-common.ps1 on the Windows host copy. Do not retry "
    "winget uninstall of GitHub.cli 2.81.0 after MSI 1603; do not delete Program Files; "
    "do not edit Machine PATH from Dotfiles automation."
)

MSI_UNINSTALL_HOLD = (
    "HOLD: MSI/winget uninstall of shadowed GitHub CLI 2.81.0 is unsafe/ambiguous "
    "(prior winget uninstall MSI 1603; LocalPackage empty). Independent remediation "
    "required; do not treat host as PASS."
)

POWERSHELL_STALE_HOLD = (
    "HOLD: PowerShell 7.5.3 remains as an Uninstall/Package Cache record without an "
    "active pwsh.exe tree. Do not auto-remove; verify no consumer needs the burn "
    "cache uninstall stub before any cleanup."
)


def parse_version_key(text: str | None) -> tuple[int, int, int, int]:
    if not text:
        return (0, 0, 0, 0)
    match = VERSION_RE.search(text)
    if not match:
        return (0, 0, 0, 0)
    parts = []
    for index in range(1, 5):
        parts.append(int(match.group(index) or 0))
    return (parts[0], parts[1], parts[2], parts[3])


def _meta_version(meta: dict[str, Any] | None) -> str:
    if not meta:
        return ""
    return str(meta.get("product_version") or meta.get("file_version") or "")


def classify_shadow(payload: dict[str, Any]) -> dict[str, Any]:
    """Classify a Diagnose-GitHubCliShadow.ps1 JSON payload."""
    commands = list(payload.get("commands") or [])
    metas: list[dict[str, Any]] = []
    for command in commands:
        meta = command.get("meta") if isinstance(command, dict) else None
        if isinstance(meta, dict) and meta.get("path"):
            metas.append(meta)

    resolved = payload.get("resolved") if isinstance(payload.get("resolved"), dict) else {}
    resolved_source = str(resolved.get("source") or "")
    resolved_version = str(resolved.get("version") or "")

    preferred = payload.get("preferred_by_file_version")
    if not isinstance(preferred, dict) or not preferred.get("path"):
        preferred = None
        for meta in metas:
            if preferred is None or parse_version_key(_meta_version(meta)) > parse_version_key(
                _meta_version(preferred)
            ):
                preferred = meta

    holds: list[dict[str, str]] = []
    registry = list(payload.get("registry") or [])
    for row in registry:
        if not isinstance(row, dict):
            continue
        version = str(row.get("display_version") or "")
        local_package = str(row.get("local_package") or "").strip()
        if parse_version_key(version) == (2, 81, 0, 0) or version.startswith("2.81.0"):
            holds.append(
                {
                    "id": "msi-uninstall-github-cli-2.81.0",
                    "severity": "fail-closed",
                    "reason": MSI_UNINSTALL_HOLD,
                    "product_code": str(row.get("product_code") or ""),
                    "local_package": local_package or "(empty)",
                }
            )

    powershell = payload.get("powershell") if isinstance(payload.get("powershell"), dict) else {}
    ps_records = list(powershell.get("uninstall_records") or [])
    active = powershell.get("active") if isinstance(powershell.get("active"), dict) else {}
    active_version = _meta_version(active)
    stale_753 = False
    for row in ps_records:
        if not isinstance(row, dict):
            continue
        display = str(row.get("display_name") or "")
        version = str(row.get("display_version") or "")
        if "7.5.3" in display or version.startswith("7.5.3"):
            stale_753 = True
            break
    if stale_753:
        holds.append(
            {
                "id": "powershell-7.5.3-stale-record",
                "severity": "fail-closed",
                "reason": POWERSHELL_STALE_HOLD,
                "active_pwsh": active_version or "(unknown)",
            }
        )

    path_scope = payload.get("path_scope") if isinstance(payload.get("path_scope"), dict) else {}
    machine_paths = [str(item) for item in (path_scope.get("machine") or [])]
    user_paths = [str(item) for item in (path_scope.get("user") or [])]

    status = "missing"
    verdict = "No Windows gh.exe candidates found."
    if preferred and resolved_source:
        preferred_path = str(preferred.get("path") or "")
        same = Path(preferred_path).name.lower() == "gh.exe" and (
            Path(resolved_source).resolve() == Path(preferred_path).resolve()
            if Path(preferred_path).exists() and Path(resolved_source).exists()
            else resolved_source.replace("\\", "/").lower() == preferred_path.replace("\\", "/").lower()
        )
        # Existence may fail under Linux fixtures; compare normalized strings.
        if not same:
            same = resolved_source.replace("\\", "/").lower() == preferred_path.replace("\\", "/").lower()
        newer_than_resolved = parse_version_key(_meta_version(preferred)) > parse_version_key(resolved_version)
        if len(metas) > 1 and (not same or newer_than_resolved):
            status = "shadowed"
            verdict = (
                f"Older or non-preferred gh wins PATH resolution ({resolved_source} / {resolved_version}); "
                f"newer file is {preferred_path} ({_meta_version(preferred)})."
            )
        elif same:
            status = "ok"
            verdict = f"Resolved gh matches newest file version at {resolved_source}."
        else:
            status = "ambiguous"
            verdict = "Could not compare resolved gh with preferred candidate."
    elif preferred:
        status = "ambiguous"
        verdict = "Preferred gh candidate found but resolution probe missing."

    if any(item.get("id") == "msi-uninstall-github-cli-2.81.0" for item in holds) and status == "shadowed":
        host_action = "hold"
    elif status == "shadowed":
        host_action = "session-path-prefer"
    elif status == "ok":
        host_action = "none"
    else:
        host_action = "hold"

    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "host_action": host_action,
        "verdict": verdict,
        "resolved": {"source": resolved_source, "version": resolved_version},
        "preferred": preferred,
        "candidates": metas,
        "path_scope": {"user": user_paths, "machine": machine_paths},
        "holds": holds,
        "rollback": KNOWN_GOOD_ROLLBACK,
        "nix_wsl_boundary": (
            "WSL gh owned by Nix/Home Manager (and optional APT fallback) is distinct from "
            "Windows gh.exe. Legitimate Nix+APT PATH parallels must keep reporting as distinct "
            "targets; do not suppress real Windows version shadowing."
        ),
        "remedy": {
            "preferred": (
                "Session PATH prepend / profile-common prefer of the newer GitHub CLI directory; "
                "preserve both installs as fallback."
            ),
            "refused": (
                "Blind winget uninstall retry, Program Files deletion, Machine PATH edits, "
                "UAC bypass, reboot."
            ),
        },
    }


def classify_linux_path_parallels(duplicates: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate Linux PATH duplicates that are legitimate Nix/APT parallels."""
    rows = []
    for row in duplicates:
        name = str(row.get("name") or "")
        owners = {str(row.get("priority_owner") or "")}
        for alt in row.get("alternatives") or []:
            if isinstance(alt, dict):
                owners.add(str(alt.get("owner") or ""))
        owners.discard("")
        note = str(row.get("note") or "")
        parallel = owners == {"Nix/Home Manager", "APT/Ubuntu"} or (
            "Nix/Home Manager" in owners and "APT/Ubuntu" in owners
        )
        annotation = {
            "name": name,
            "owners": sorted(owners),
            "legitimate_parallel": parallel,
            "suppress_warning": False,
            "note": (
                "Legitimate Nix + APT parallel; keep reporting distinct targets without "
                "treating them as Windows-style version shadowing."
                if parallel
                else note or "Distinct PATH targets; report-only."
            ),
        }
        rows.append(annotation)
    return rows


def _windows_script_path(script: Path) -> str:
    """Prefer a Windows path so PowerShell -File can load the script under WSL."""
    try:
        translated = subprocess.run(
            ["wslpath", "-w", str(script)],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return str(script)
    if translated.returncode == 0 and translated.stdout.strip():
        return translated.stdout.strip()
    return str(script)


def run_windows_diagnose(
    *,
    powershell: str | None = None,
    script: Path | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    script = script or DIAGNOSE_PS1
    powershell = powershell or shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if not powershell:
        raise FileNotFoundError("powershell.exe/pwsh.exe not found")
    if not script.is_file():
        raise FileNotFoundError(f"diagnostic script missing: {script}")
    proc = subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            _windows_script_path(script),
        ],
        check=False,
        capture_output=True,
        timeout=timeout,
    )
    stdout = (proc.stdout or b"").decode("utf-8", errors="replace")
    stderr = (proc.stderr or b"").decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(stderr.strip() or stdout.strip() or "PowerShell diagnostic failed")
    # PowerShell may emit a UTF-8 BOM or a leading informational line; keep the JSON object.
    start = stdout.find("{")
    end = stdout.rfind("}")
    if start < 0 or end < start:
        raise RuntimeError("diagnostic returned no JSON object")
    payload = json.loads(stdout[start : end + 1])
    if not isinstance(payload, dict):
        raise RuntimeError("diagnostic returned non-object JSON")
    return payload


def build_report(raw: dict[str, Any], *, duplicates: Sequence[dict[str, Any]] | None = None) -> dict[str, Any]:
    classified = classify_shadow(raw)
    report = {
        "schema_version": SCHEMA_VERSION,
        "raw": raw,
        "classification": classified,
        "linux_path_parallels": classify_linux_path_parallels(duplicates or []),
    }
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    parser.add_argument(
        "--fixture",
        type=Path,
        default=None,
        help="Classify a saved Diagnose-GitHubCliShadow JSON fixture (no host probe).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="PowerShell diagnostic timeout in seconds.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.fixture is not None:
        raw = json.loads(args.fixture.read_text(encoding="utf-8"))
    else:
        try:
            raw = run_windows_diagnose(timeout=args.timeout)
        except (FileNotFoundError, RuntimeError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
            print(f"windows-gh-shadow: {exc}", file=sys.stderr)
            return 1
    report = build_report(raw)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    classification = report["classification"]
    print("Windows GitHub CLI shadow diagnostic (read-only)")
    print(f"Status: {classification['status']}")
    print(f"Host action: {classification['host_action']}")
    print(f"Verdict: {classification['verdict']}")
    for hold in classification.get("holds") or []:
        print(f"HOLD [{hold.get('id')}]: {hold.get('reason')}")
    print(f"Rollback: {classification['rollback']}")
    print(f"Nix/WSL boundary: {classification['nix_wsl_boundary']}")
    return 0 if classification["status"] in {"ok", "shadowed", "ambiguous", "missing"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
