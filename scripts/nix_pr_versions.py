#!/usr/bin/env python3
"""Forecast Home Manager closure changes from real Nix data; never infer installed versions."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

PROFILES = ("jesus@home-wsl", "jesus@office-wsl")
UNKNOWN = "NO_VERIFICADO"
STORE = "/nix/store/"
# GitHub rejects PR bodies above 65536 characters; keep headroom.
BODY_LIMIT = 60000
ARTIFACT = "nix-closure-forecast"
# Developer-facing tools listed in previous review; any closure entry may still appear below.
PRIORITY = (
    "codex",
    "opencode",
    "claude-code",
    "git",
    "gh",
    "python3",
    "uv",
    "ruff",
    "ty",
    "zsh",
    "starship",
)
STATUSES = ("UPDATED", "DERIVATION_CHANGED", "ADDED", "REMOVED", "UNCHANGED")
PACKAGE_EXPR = """ps: builtins.map (p: {
  name = p.pname or p.name;
  version = p.version or null;
  drvPath = p.drvPath;
}) ps"""


def parse_packages(payload: object) -> dict[str, dict]:
    """Reject ambiguous identities rather than silently overwrite packages."""
    if not isinstance(payload, list):
        raise TypeError("expected a package list")
    packages = {}
    for package in payload:
        if not isinstance(package, dict):
            raise TypeError("invalid package record")
        name, version, drv = (package.get(k) for k in ("name", "version", "drvPath"))
        if not isinstance(name, str) or not name:
            raise ValueError("missing package name")
        if version is not None and not isinstance(version, str):
            raise ValueError(f"invalid version for {name}")
        if (
            not isinstance(drv, str)
            or not drv.startswith("/nix/store/")
            or not drv.endswith(".drv")
        ):
            raise ValueError(f"missing derivation for {name}")
        if name in packages and packages[name] != package:
            raise ValueError(f"ambiguous package name: {name}")
        packages[name] = package
    return packages


def store_path(path: object) -> str:
    if not isinstance(path, str) or not path:
        raise ValueError("invalid store path")
    return path if path.startswith("/") else STORE + path


def parse_closure(payload: object) -> dict[str, dict]:
    """Compact `nix derivation show --recursive` output (old and v4 JSON formats).

    Package metadata is read only from explicit `pname`/`version` attributes
    (plain env or structured attrs). The top-level `version` key of the v4
    format is the derivation format version and is never used. Fixed-output
    derivations (sources, patches) are flagged rather than treated as packages.
    """
    if not isinstance(payload, dict):
        raise TypeError("expected derivation JSON")
    derivations = payload.get("derivations", payload)
    if not isinstance(derivations, dict) or not derivations:
        raise ValueError("empty derivation closure")
    closure = {}
    for drv, data in derivations.items():
        drv = store_path(drv)
        if not drv.endswith(".drv") or not isinstance(data, dict):
            raise ValueError("invalid derivation record")
        env = data.get("env") or {}
        attrs = data.get("structuredAttrs")
        if not isinstance(attrs, dict):
            attrs = json.loads(env["__json"]) if "__json" in env else {}
        meta = {**env, **attrs}
        outputs = data.get("outputs")
        if not isinstance(outputs, dict) or not outputs:
            raise ValueError("derivation without outputs")
        name = data.get("name") or meta.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("derivation without name")
        pname, version = meta.get("pname"), meta.get("version")
        versioned = isinstance(pname, str) and bool(pname) and isinstance(version, str)
        closure[drv] = {
            "name": name,
            "pname": pname if versioned else None,
            "version": version if versioned and version else None,
            "fixed": any(isinstance(o, dict) and "hash" in o for o in outputs.values()),
            "outputs": sorted(
                store_path(o["path"])
                for o in outputs.values()
                if isinstance(o, dict) and o.get("path")
            ),
        }
    return closure


def nix(args: list[str], timeout: int = 300) -> str:
    return subprocess.run(
        ["nix", *args], check=True, capture_output=True, text=True, timeout=timeout
    ).stdout


def failure(stage: str, exc: Exception) -> str:
    # Do not copy arbitrary Nix stderr (which may contain local data) into a PR.
    return f"{stage} failed ({type(exc).__name__})"


ERRORS = (OSError, subprocess.SubprocessError, TypeError, ValueError, KeyError)


def snapshot(repo: Path, closure: bool = True) -> dict:
    lock_bytes = (repo / "flake.lock").read_bytes()
    lock = json.loads(lock_bytes)
    data = {
        "lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
        "inputs": {k: v.get("locked", {}) for k, v in lock["nodes"].items()},
        "profiles": {},
    }
    for profile in PROFILES:
        attr = f'{repo}#homeConfigurations."{profile}"'
        try:
            payload = nix(
                [
                    "eval",
                    "--json",
                    "--no-update-lock-file",
                    f"{attr}.config.home.packages",
                    "--apply",
                    PACKAGE_EXPR,
                ]
            )
            data["profiles"][profile] = {
                "packages": parse_packages(json.loads(payload)),
                "error": "",
            }
        except ERRORS as exc:
            data["profiles"][profile] = {
                "packages": {},
                "error": failure("profile evaluation/parsing", exc),
            }
        if not closure:
            continue
        # Instantiation only: writes .drv files, never builds or substitutes outputs.
        try:
            top = nix(
                [
                    "eval",
                    "--raw",
                    "--no-update-lock-file",
                    f"{attr}.activationPackage.drvPath",
                ]
            ).strip()
            shown = nix(["derivation", "show", "--recursive", top], timeout=600)
            data["profiles"][profile]["closure"] = {
                "drv": store_path(top),
                "derivations": parse_closure(json.loads(shown)),
                "error": "",
            }
        except ERRORS as exc:
            data["profiles"][profile]["closure"] = {
                "drv": "",
                "derivations": {},
                "error": failure("derivation closure", exc),
            }
    return data


def runtime(repo: Path) -> dict:
    """Runtime closures of already-built candidates; querying never builds or substitutes."""
    data = {"profiles": {}}
    for profile in PROFILES:
        try:
            out = nix(
                [
                    "eval",
                    "--raw",
                    "--no-update-lock-file",
                    f'{repo}#homeConfigurations."{profile}".activationPackage.outPath',
                ]
            ).strip()
            result = subprocess.run(
                ["nix-store", "--query", "--requisites", out],
                check=True,
                capture_output=True,
                text=True,
                timeout=300,
            )
            paths = sorted({store_path(p) for p in result.stdout.split()})
            if store_path(out) not in paths:
                raise ValueError("runtime closure misses its generation")
            data["profiles"][profile] = {"top": out, "paths": paths, "error": ""}
        except ERRORS as exc:
            data["profiles"][profile] = {
                "top": "",
                "paths": [],
                "error": failure("runtime closure query (candidate not built?)", exc),
            }
    return data


def compare(before: dict | None, after: dict | None) -> list[tuple[str, str, str, str]]:
    if not before or not after or before.get("error") or after.get("error"):
        reason = "; ".join(
            f"{side}: {(data or {}).get('error') or 'missing profile data'}"
            for side, data in (("BEFORE", before), ("AFTER", after))
            if not data or data.get("error")
        )
        return [
            (
                "profile comparison",
                UNKNOWN,
                UNKNOWN,
                f"{UNKNOWN}: {reason or 'missing profile data'}",
            )
        ]
    try:
        old = parse_packages(list(before["packages"].values()))
        new = parse_packages(list(after["packages"].values()))
    except (KeyError, AttributeError, TypeError, ValueError):
        return [
            ("profile comparison", UNKNOWN, UNKNOWN, f"{UNKNOWN}: invalid snapshot")
        ]
    rows = []
    for name in sorted(old.keys() | new.keys()):
        a, b = old.get(name), new.get(name)
        av = (a["version"] or UNKNOWN) if a else "—"
        bv = (b["version"] or UNKNOWN) if b else "—"
        if a is None:
            status = "ADDED"
        elif b is None:
            status = "REMOVED"
        elif UNKNOWN not in (av, bv) and av != bv:
            status = "UPDATED"
        elif a["drvPath"] != b["drvPath"]:
            status = "DERIVATION_CHANGED"
        elif UNKNOWN in (av, bv):
            status = UNKNOWN
        else:
            status = "UNCHANGED"
        if UNKNOWN in (av, bv):
            status += (
                ": version metadata missing"
                if status == UNKNOWN
                else f" · {UNKNOWN}: version metadata missing"
            )
        rows.append((name, av, bv, status))
    return rows


def version_key(version: str) -> list:
    return [
        (0, int(p), "") if p.isdigit() else (1, 0, p)
        for p in re.split(r"(\d+)", version)
        if p
    ]


def group_closure(closure: dict) -> tuple[dict[str, dict], set[str]]:
    """Group non-fixed derivations by explicit pname, otherwise by full name."""
    groups: dict[str, dict] = {}
    fixed = set()
    for drv, record in closure["derivations"].items():
        if record["fixed"]:
            fixed.add(drv)
            continue
        key = record["pname"] or record["name"]
        group = groups.setdefault(
            key,
            {
                "versions": set(),
                "drvs": set(),
                "outputs": set(),
                "by_output": {},
                "versioned": bool(record["pname"]),
            },
        )
        group["versions"].add(record["version"])
        group["drvs"].add(drv)
        group["outputs"].update(record["outputs"])
        group["by_output"].update(dict.fromkeys(record["outputs"], record["version"]))
    return groups, fixed


def versions(group: dict | None) -> str:
    if group is None:
        return "—"
    known = sorted((v for v in group["versions"] if v), key=version_key)
    if None in group["versions"]:
        known.append(UNKNOWN)
    return ", ".join(known)


def compare_closure(
    before: dict | None, after: dict | None, live: dict | None = None
) -> tuple[list[dict], dict]:
    """Rows per closure identity plus derivation-level stats for one profile."""
    sides = (
        ("BEFORE", (before or {}).get("closure")),
        ("AFTER", (after or {}).get("closure")),
    )
    reason = "; ".join(
        f"{side}: {(data or {}).get('error') or 'missing closure data'}"
        for side, data in sides
        if not data or data.get("error") or not data.get("derivations")
    )
    if reason:
        row = {
            "name": "closure comparison",
            "before": UNKNOWN,
            "after": UNKNOWN,
            "status": f"{UNKNOWN}: {reason}",
            "runtime": UNKNOWN,
            "versioned": True,
        }
        return [row], {}
    old, old_fixed = group_closure(sides[0][1])
    new, new_fixed = group_closure(sides[1][1])
    paths = set(live["paths"]) if live and not live.get("error") else None
    rows = []
    for name in sorted(old.keys() | new.keys()):
        a, b = old.get(name), new.get(name)
        if a is None:
            status = "ADDED"
        elif b is None:
            status = "REMOVED"
        else:
            ak = {v for v in a["versions"] if v}
            bk = {v for v in b["versions"] if v}
            if ak and bk and ak != bk:
                status = "UPDATED"
            elif a["drvs"] != b["drvs"]:
                status = "DERIVATION_CHANGED"
            else:
                status = "UNCHANGED"
        if (
            status != "UNCHANGED"
            and None in (a or b)["versions"] | (b or a)["versions"]
        ):
            status += f" · {UNKNOWN}: version metadata missing"
        if b is None:
            membership = "—"
        elif paths is None:
            membership = UNKNOWN
        else:
            live_versions = {b["by_output"][o] for o in b["outputs"] & paths}
            membership = (
                f"runtime: {versions({'versions': live_versions})}"
                if live_versions
                else "build-only"
            )
        rows.append(
            {
                "name": name,
                "before": versions(a),
                "after": versions(b),
                "status": status,
                "runtime": membership,
                "versioned": (a or b)["versioned"],
            }
        )
    stats = {
        "derivations": (
            len(sides[0][1]["derivations"]),
            len(sides[1][1]["derivations"]),
        ),
        "fixed_added": len(new_fixed - old_fixed),
        "fixed_removed": len(old_fixed - new_fixed),
        "runtime_paths": len(paths) if paths is not None else None,
    }
    return rows, stats


def base_status(status: str) -> str:
    return status.split(":")[0].split(" · ")[0]


def merge_profiles(per_profile: dict[str, list[dict]]) -> list[dict]:
    """Collapse rows identical across profiles; keep profile differences visible."""
    merged: dict[tuple, list[str]] = {}
    for profile in PROFILES:
        for row in per_profile.get(profile, []):
            key = tuple(
                row[k]
                for k in ("name", "before", "after", "status", "runtime", "versioned")
            )
            merged.setdefault(key, []).append(profile.split("@")[1])
    return [
        {
            **dict(
                zip(("name", "before", "after", "status", "runtime", "versioned"), key)
            ),
            "profile": ", ".join(profiles),
        }
        for key, profiles in merged.items()
    ]


def cell(value: object) -> str:
    return (
        html.escape(str(value))
        .replace("|", "&#124;")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def table(rows: list[dict], cap: int | None, runtime_col: bool) -> list[str]:
    header = "| Package | BEFORE | AFTER | Change | Profile |"
    sep = "| --- | --- | --- | --- | --- |"
    if runtime_col:
        header += " AFTER runtime |"
        sep += " --- |"
    lines = [header, sep]
    shown = rows if cap is None else rows[:cap]
    for row in shown:
        values = [
            row["name"],
            row["before"],
            row["after"],
            row["status"],
            row["profile"],
        ]
        if runtime_col:
            values.append(row["runtime"])
        lines.append("| " + " | ".join(cell(v) for v in values) + " |")
    if len(shown) < len(rows):
        lines += [
            "",
            (
                f"… {len(rows) - len(shown)} more rows omitted to fit the PR body; "
                f"see the `{ARTIFACT}` workflow artifact for the full report."
            ),
        ]
    return lines


def section(
    title: str, rows: list[dict], cap: int | None, runtime_col: bool
) -> list[str]:
    if not rows:
        return [f"{title}: none.", ""]
    return [
        f"<details><summary>{title} ({len(rows)})</summary>",
        "",
        *table(rows, cap, runtime_col),
        "",
        "</details>",
        "",
    ]


def closure_lines(
    before: dict, after: dict, live: dict | None, cap: int | None
) -> list[str]:
    per_profile, stats = {}, {}
    for profile in PROFILES:
        per_profile[profile], stats[profile] = compare_closure(
            before.get("profiles", {}).get(profile),
            after.get("profiles", {}).get(profile),
            (live or {}).get("profiles", {}).get(profile),
        )
    runtime_col = live is not None
    lines = [
        "### Closure forecast (real Nix derivation closures)",
        "",
        (
            "Source: `nix derivation show --recursive` of each profile's `activationPackage`, "
            "instantiated for BEFORE and AFTER without building. Includes transitive and "
            "derivation-only changes. The derivation closure also contains build-only inputs "
            "(compilers, bootstrap, hooks), so it is a **superset** of what activation installs. "
            "Fixed-output derivations (sources, patches) are counted, not listed. Identities use "
            "explicit `pname`; versions come only from explicit `version` metadata."
        ),
        "",
    ]
    if live is None:
        lines += [
            (
                f"**Runtime membership: {UNKNOWN} in this body** (the candidate is built only in "
                "the dispatched `test.yml` run; its job summary and "
                f"`{ARTIFACT}` artifact add an AFTER runtime/build-only column). "
                f"The base runtime closure is never built: {UNKNOWN} by design to avoid a "
                "second expensive build."
            ),
            "",
        ]
    else:
        lines += [
            (
                "AFTER runtime column: the candidate generation built in this run, queried with "
                "`nix-store --query --requisites` (no build/substitution). BEFORE runtime "
                f"membership: {UNKNOWN} (base not built, by design)."
            ),
            "",
        ]
    lines += [
        "| Profile | Derivations BEFORE → AFTER | "
        + " | ".join(STATUSES)
        + f" | {UNKNOWN} | Sources ± | Runtime paths (AFTER) |",
        "| --- | --- |" + " --- |" * (len(STATUSES) + 3),
    ]
    for profile in PROFILES:
        rows, st = per_profile[profile], stats[profile]
        if not st:
            lines.append(
                f"| {profile} | {UNKNOWN} | "
                + " | ".join(UNKNOWN for _ in STATUSES)
                + f" | {cell(rows[0]['status'])} | {UNKNOWN} | {UNKNOWN} |"
            )
            continue
        counts = Counter(base_status(r["status"]) for r in rows)
        unknown = sum(UNKNOWN in r["status"] for r in rows)
        error = (live or {}).get("profiles", {}).get(profile, {}).get("error")
        runtime_paths = (
            st["runtime_paths"]
            if st["runtime_paths"] is not None
            else (f"{UNKNOWN}: {error}" if error else UNKNOWN)
        )
        lines.append(
            f"| {profile} | {st['derivations'][0]} → {st['derivations'][1]} | "
            + " | ".join(str(counts[s]) for s in STATUSES)
            + f" | {unknown} | +{st['fixed_added']} / -{st['fixed_removed']} | "
            + f"{cell(runtime_paths)} |"
        )
    lines.append("")
    merged = merge_profiles(per_profile)
    failed = [r for r in merged if r["name"] == "closure comparison"]
    rows = [r for r in merged if r["name"] != "closure comparison"]

    def order(row: dict) -> tuple:
        rank = (
            0
            if row["runtime"].startswith("runtime")
            else {UNKNOWN: 1, "build-only": 2}.get(row["runtime"], 3)
        )
        return (rank, row["name"], row["profile"])

    priority = sorted(
        (r for r in rows if r["name"] in PRIORITY),
        key=lambda r: (PRIORITY.index(r["name"]), r["profile"]),
    )
    missing = [p for p in PRIORITY if not any(r["name"] == p for r in priority)]
    lines += [
        "Priority developer tools (all statuses):",
        "",
        *table(priority + failed, None, runtime_col),
        "",
    ]
    if missing and not failed:
        lines += [
            "Not found under an explicit `pname` in either closure: "
            + ", ".join(f"`{m}`" for m in missing)
            + f" ({UNKNOWN}; may be wrapped or unversioned).",
            "",
        ]
    changed = [r for r in rows if base_status(r["status"]) != "UNCHANGED"]
    versioned = sorted((r for r in changed if r["versioned"]), key=order)
    moved = [
        r
        for r in versioned
        if base_status(r["status"]) in ("UPDATED", "ADDED", "REMOVED")
    ]
    drv_only = [
        r for r in versioned if base_status(r["status"]) == "DERIVATION_CHANGED"
    ]
    unversioned = sorted((r for r in changed if not r["versioned"]), key=order)
    if not changed and not failed:
        lines += ["No closure changes.", ""]
    lines += section(
        "UPDATED / ADDED / REMOVED closure packages", moved, cap, runtime_col
    )
    lines += section(
        "DERIVATION_CHANGED with unchanged version (rebuild/patch/dependency change)",
        drv_only,
        cap,
        runtime_col,
    )
    lines += section(
        f"Derivations without explicit pname/version ({UNKNOWN} versions; renames appear as ADDED/REMOVED)",
        unversioned,
        cap,
        runtime_col,
    )
    return lines


def render(
    before: dict,
    after: dict,
    flake_check: str = UNKNOWN,
    live: dict | None = None,
    limit: int | None = BODY_LIMIT,
) -> str:
    cap = None
    while True:
        text = _render(before, after, flake_check, live, cap)
        if limit is None or len(text) <= limit or cap == 0:
            return text
        cap = 400 if cap is None else cap // 2


def _render(
    before: dict, after: dict, flake_check: str, live: dict | None, cap: int | None
) -> str:
    rows = [
        (profile, row)
        for profile in PROFILES
        for row in compare(
            before.get("profiles", {}).get(profile),
            after.get("profiles", {}).get(profile),
        )
    ]
    counts = Counter({status: 0 for status in STATUSES})
    counts.update(row[3].split(":")[0].split(" · ")[0] for _, row in rows)
    # Unknown version metadata can coexist with known added/removed membership.
    counts[UNKNOWN] = sum(UNKNOWN in row[1:3] for _, row in rows)
    built = (
        "both candidate profiles built in this run (`make home-build-all`)"
        if live is not None
        else "both profile builds and independent flake check: **pending dispatched test.yml CI**; "
        "consult that run for final status. Evaluation does not prove a successful build"
    )
    lines = [
        "Automated selected `flake.lock` refresh. No auto-merge.",
        "",
        (
            "**Home Manager activation forecast, not installed.** Computed from base (BEFORE) and "
            "candidate (AFTER) locked Nix evaluations; partial wherever a value is "
            f"`{UNKNOWN}`. Package origin: {UNKNOWN} (not inferred from input SHAs)."
        ),
        "Review this forecast with successful independent CI before merging.",
        "",
        f"Validation: updater `make nix-check`: {flake_check}; {built}.",
        "",
        "Profiles: " + ", ".join(f"`{p}`" for p in PROFILES) + ".",
        "",
        "Lock SHA-256 BEFORE → AFTER: "
        + " → ".join(cell(data.get("lock_sha256", UNKNOWN)) for data in (before, after))
        + ".",
        "",
        (
            "APT, WinGet and WSL updates are outside this forecast. Merge and later human "
            "Home Manager activation remain separate steps."
        ),
        "",
        "Flake inputs (locked revisions only; never used as package versions):",
        "",
        "| Input | BEFORE | AFTER |",
        "| --- | --- | --- |",
    ]
    for name in sorted(
        before.get("inputs", {}).keys() | after.get("inputs", {}).keys()
    ):
        a, b = (data.get("inputs", {}).get(name, {}) for data in (before, after))
        if a or b:
            lines.append(
                "| "
                + " | ".join(
                    cell(v)
                    for v in (name, a.get("rev", UNKNOWN), b.get("rev", UNKNOWN))
                )
                + " |"
            )
    lines += ["", *closure_lines(before, after, live, cap)]
    changed = any(row[3] != "UNCHANGED" for _, row in rows)
    lines += [
        "### Declared `config.home.packages`",
        "",
        "Counts (package/profile pairs): "
        + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        + ".",
        "",
        "No declared package changes."
        if not changed
        else "Declared package comparison:",
        "",
        "| Name | BEFORE | AFTER | Status | Profile |",
        "| --- | --- | --- | --- | --- |",
    ]
    # Keep a long change list compact; unchanged entries have their own details.
    changed_rows = [(profile, row) for profile, row in rows if row[3] != "UNCHANGED"]
    expanded = len(changed_rows) > 30
    if expanded:
        lines[-2:-2] = ["<details><summary>Changed declared packages</summary>", ""]
    for profile, row in rows:
        if row[3] != "UNCHANGED":
            lines.append("| " + " | ".join(cell(v) for v in (*row, profile)) + " |")
    if expanded:
        lines += ["", "</details>"]
    lines += [
        "",
        "<details><summary>Unchanged declared packages</summary>",
        "",
        "| Name | BEFORE | AFTER | Status | Profile |",
        "| --- | --- | --- | --- | --- |",
    ]
    for profile, row in rows:
        if row[3] == "UNCHANGED":
            lines.append("| " + " | ".join(cell(v) for v in (*row, profile)) + " |")
    lines += ["", "</details>", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("snapshot")
    collect.add_argument("--repo", type=Path, default=Path.cwd())
    collect.add_argument("--output", type=Path, required=True)
    collect.add_argument("--no-closure", action="store_true")
    live = sub.add_parser("runtime")
    live.add_argument("--repo", type=Path, default=Path.cwd())
    live.add_argument("--output", type=Path, required=True)
    report = sub.add_parser("report")
    report.add_argument("--before", type=Path, required=True)
    report.add_argument("--after", type=Path, required=True)
    report.add_argument("--runtime", type=Path)
    report.add_argument("--output", type=Path, required=True)
    report.add_argument("--full-output", type=Path)
    report.add_argument("--flake-check", choices=("passed", UNKNOWN), default=UNKNOWN)
    args = parser.parse_args()
    if args.command == "snapshot":
        data = snapshot(args.repo.resolve(), closure=not args.no_closure)
        args.output.write_text(json.dumps(data, indent=2) + "\n")
    elif args.command == "runtime":
        args.output.write_text(
            json.dumps(runtime(args.repo.resolve()), indent=2) + "\n"
        )
    else:
        before, after = (json.loads(p.read_text()) for p in (args.before, args.after))
        live_data = json.loads(args.runtime.read_text()) if args.runtime else None
        args.output.write_text(render(before, after, args.flake_check, live_data))
        if args.full_output:
            args.full_output.write_text(
                render(before, after, args.flake_check, live_data, limit=None)
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
