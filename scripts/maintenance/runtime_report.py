#!/usr/bin/env python3
"""Actionable Agent Runtime Health section from structured JSON evidence.

Reads the sanitized `agent_runtime_health.py --probe --json` document kept in
the maintenance run directory (plus the optional unprobed `--tooling-before`
baseline) and renders one Markdown section for tooling.md:

- a compact per-runtime table with a Status column that tooling_open renders
  as PASS/HOLD/UNKNOWN badges in the disposable HTML sibling;
- specific actionable causes with suggested next steps for real HOLDs,
  missing or malformed evidence, probe timeouts and required/expired auth;
- explicit "expected, not actionable" notes for UNKNOWN gates, the absence of
  any model test, and LOCAL_READY + TUNNEL_UNVERIFIED Desktop Commander state.

The helper never runs probes, models, logins or renewals. Missing or malformed
evidence stays a warning and is never masked; unknown causes are labelled as
such instead of being silently hidden. A nonzero CLI exit from
agent_runtime_health.py is expected for any non-PASS gate and is not itself an
error: only JSON validity decides whether evidence exists. Raw vendor output
is never echoed; the structured document itself contains no command payloads.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

GATES = ("PASS", "HOLD", "UNKNOWN")
STATUS = {"PASS": "pass", "HOLD": "hold", "UNKNOWN": "unknown"}
DISPLAY = {"codex": "Codex", "claude": "Claude", "opencode": "OpenCode", "go": "OpenCode Go",
           "cursor": "Cursor", "vercel": "Vercel", "neon": "Neon", "dc": "Desktop Commander"}
BAD_PROBE_STATES = {"TIMEOUT", "SPAWN_ERROR", "OUTPUT_LIMIT", "ERROR"}
NOT_ACTIONABLE_AUTH = {"STORED_UNVERIFIED", "PROVIDER_UNVERIFIED", "CREDENTIAL_AVAILABLE",
                       "VERIFIED", "TUNNEL_UNVERIFIED", "DSN_PRESENT_UNVERIFIED", "USABLE",
                       "VALID", "NO_EXPIRY", "API_KEY_ENV", "CLIENT_OAUTH_UNVERIFIED", "NONE"}


def cell(value) -> str:
    """Escape-first Markdown table cell; source text never becomes markup."""
    text = html.escape(str(value)[:300])
    return text.replace("|", "&#124;").replace("\n", " ").replace("\r", " ").replace("\t", " ")


def display_name(name: str) -> str:
    return DISPLAY.get(name, name.replace("_", " ").title() or "unknown")


def gate_value(value) -> str:
    return value if value in GATES else "UNKNOWN"


def row_status(row) -> str:
    if not isinstance(row, dict):
        return "unknown"
    return STATUS[gate_value(row.get("gate"))]


def version_text(row) -> str:
    version = row.get("version")
    state = row.get("version_state", "UNKNOWN")
    if isinstance(version, str) and version and version != "UNKNOWN":
        return f"{version} ({state})"
    return f"unknown ({state})"


def probe_problems(row) -> list[tuple[str, dict]]:
    probes = row.get("probes")
    if not isinstance(probes, dict):
        return []
    return [(name, probe) for name, probe in probes.items()
            if isinstance(probe, dict) and probe.get("state") in BAD_PROBE_STATES]


def _probe_causes(row) -> list[tuple[str, str]]:
    causes = []
    for name, probe in probe_problems(row):
        state = probe.get("state")
        detail = ""
        if state == "ERROR" and probe.get("exit_code") not in (None, 0):
            detail = f", exit={probe.get('exit_code')}"
        if state == "TIMEOUT":
            causes.append((f"probe '{name}' timed out",
                           "rerun the maintenance report; the tool was unresponsive within the bounded timeout"))
        elif state == "SPAWN_ERROR":
            causes.append((f"probe '{name}' could not spawn",
                           "check the installed executable and its runtime; evidence is incomplete"))
        elif state == "OUTPUT_LIMIT":
            causes.append((f"probe '{name}' output exceeded the bounded limit",
                           "treat as incomplete evidence; the raw output is never kept"))
        else:
            causes.append((f"probe '{name}' failed (state={state}{detail})",
                           "incomplete evidence; inspect the sanitized probe summary in the run's runtime-health JSON"))
    return causes


def hold_causes(row) -> list[tuple[str, str]]:
    """Recognized, specific causes for a real HOLD; empty means unrecognized."""
    causes: list[tuple[str, str]] = []
    if row.get("path") == "MISSING" or row.get("installed") == "MISSING":
        causes.append(("executable missing from PATH and ~/.local/bin",
                       "verify the active Home Manager generation and PATH from a fresh login shell"))
    auth = row.get("auth")
    if auth == "AUTH_REQUIRED":
        causes.append(("authentication required",
                       "run the tool's own native login; this report never logs in"))
    elif auth == "AUTH_EXPIRED":
        recovery = row.get("recovery")
        if recovery == "RENEW_AVAILABLE":
            renewal = row.get("renewal")
            hint = ("check connectivity and retry a later manual maintenance"
                    if renewal == "TRANSIENT_FAILURE" else
                    "run make agent-runtime-health RENEW=1 or the next manual maintenance")
            causes.append(("stored session expired (native renewal available)", hint))
        elif recovery == "LOGIN_REQUIRED":
            causes.append(("stored session expired (login required)", "use the native CLI login explicitly"))
        else:
            causes.append(("stored session expired", "inspect the native session; no login requirement inferred"))
    if row.get("renewal") in ("TRANSIENT_FAILURE", "FAILED_UNCLASSIFIED", "LOGIN_REQUIRED"):
        causes.append(("native renewal " + row["renewal"], "inspect recovery state; no unattended login or retry"))
    if row.get("version_state") == "DRIFT":
        causes.append(("observed version drifts from the approved pin",
                       "reconcile through a reviewed pin PR; nothing auto-updates"))
    causes.extend(_probe_causes(row))
    execution = row.get("execution")
    if execution == "SCOPE_PROJECT_REQUIRED":
        causes.append(("Vercel scope/project unset",
                       "export DOTFILES_VERCEL_SCOPE and DOTFILES_VERCEL_PROJECT (hm-session-vars provides them) from a fresh shell"))
    elif execution == "TARGET_UNVERIFIED":
        causes.append(("project ownership could not be verified",
                       "confirm the configured scope/project and rerun the report"))
    elif execution == "INVALID_RESPONSE":
        causes.append(("tool exited 0 without a usable response",
                       "treat as unverified and rerun the report"))
    elif execution == "NOT_READY":
        causes.append(("local readyz is not fully healthy",
                       "check home-mcp-tunnel.service and the pinned runtimes before any client use"))
    elif execution == "UNSAFE_HEALTH_ADDRESS":
        causes.append(("health listen address is not loopback",
                       "fix the config/home-mcp-tunnel pins; local HTTP stays loopback-only"))
    elif execution == "CLI_ERROR":
        causes.append(("bounded CLI probe errored",
                       "use the tool's own diagnostics; raw vendor output is never printed"))
    elif execution == "NETWORK_ERROR":
        causes.append(("network error during the bounded probe",
                       "retry when connectivity returns; offline stays unverified"))
    unit = row.get("unit")
    if isinstance(unit, dict):
        active = unit.get("ActiveState")
        if isinstance(active, str) and active and active != "active":
            causes.append((f"home-mcp-tunnel.service is {active}",
                           "inspect systemctl --user status home-mcp-tunnel and the pinned runtimes"))
        if unit.get("NeedDaemonReload") == "yes":
            causes.append(("unit needs daemon-reload",
                           "run systemctl --user daemon-reload as an explicit human action"))
    if row.get("child_version_state") == "DRIFT":
        causes.append(("running tunnel client drifts from the pinned release",
                       "re-prepare the pinned HOME MCP runtimes before trusting the unit"))
    return causes


def unknown_problems(row) -> list[tuple[str, str]]:
    """Probe failures under an UNKNOWN gate must not be silently hidden."""
    return _probe_causes(row)


def not_actionable_reasons(name: str, row) -> list[str]:
    reasons = []
    execution = row.get("execution")
    if execution == "LOCAL_READY":
        reasons.append("LOCAL_READY only proves the local health endpoints; "
                       "the ChatGPT route and OAuth stay unproven by design")
    elif execution == "NOT_PROBED":
        reasons.append("identity/execution not probed (no model test) under READ_ONLY_NO_MODEL_EXECUTION")
    elif isinstance(execution, str) and execution not in ("", "UNKNOWN"):
        reasons.append(f"execution {execution} is observational, not a verified login")
    if row.get("auth") in NOT_ACTIONABLE_AUTH and execution != "LOCAL_READY":
        reasons.append(f"auth {row.get('auth')} is presence evidence, not a login claim")
    if not reasons:
        reasons.append("UNKNOWN gate: evidence is incomplete by policy, not a failure")
    return reasons


def load_document(path: str | None):
    """Return (document, problem) where problem is None when evidence parses."""
    if path is None:
        return None, "missing runtime evidence file (no structured capture)"
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return None, f"runtime evidence unreadable ({type(exc).__name__})"
    try:
        value = json.loads(text)
    except ValueError:
        return None, "runtime evidence is invalid JSON (capture kept for diagnosis)"
    if not isinstance(value, dict) or not isinstance(value.get("runtimes"), dict) or not value["runtimes"]:
        return None, "runtime evidence lacks a populated runtimes map (capture kept for diagnosis)"
    if value.get("gate") not in GATES or set(value["runtimes"]) != set(DISPLAY):
        return None, "runtime evidence has an invalid gate or missing/unrecognized runtime rows"
    return value, None


def table(rows: list[list[str]], header: list[str]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def build_section(after, before, problem: str | None, probe_exit: int | None = None) -> tuple[str, list[list[str]]]:
    """Return (markdown section, event rows). Event rows never contain tabs."""
    events: list[list[str]] = []
    if problem is not None:
        events.append(["WARN", "Agent Runtime Health", "unknown/not verified", "unknown/not verified",
                       f"{problem}; no recovery attempted; evidence stays visible"])
        section = [
            f"- Evidence: {problem}.",
            "- Aggregate gate: unknown/not verified (no authenticated result claimed).",
            "- This is actionable: missing or malformed evidence is never treated as PASS and never hidden.",
            "",
        ]
        return "\n".join(section), events

    gate = gate_value(after.get("gate"))
    policy = after.get("policy")
    if policy not in ("READ_ONLY_NO_MODEL_EXECUTION", "NATIVE_RENEWAL_NO_MODEL_EXECUTION"):
        policy = "UNKNOWN"
    before_gate = ""
    if isinstance(before, dict) and isinstance(before.get("gate"), str) and before["gate"] in GATES:
        before_gate = before["gate"]
    before_text = before_gate or "not observed (no pre-maintenance runtime capture)"
    runtimes = after.get("runtimes")
    summaries: list[tuple[str, str, str, dict, list[tuple[str, str]]]] = []
    for name in DISPLAY:
        row = runtimes.get(name)
        if not isinstance(row, dict):
            summaries.append((str(name), display_name(str(name)), "unknown", {},
                              [("malformed runtime row", "inspect the structured capture; the row is never dropped")]))
            continue
        label = display_name(str(name))
        status = row_status(row)
        causes = hold_causes(row) if status == "hold" else unknown_problems(row)
        if row.get("gate") not in GATES:
            causes.append(("invalid runtime gate", "inspect structured evidence"))
        if status == "hold" and not causes:
            causes.append(("HOLD without a recognized cause", "inspect structured evidence; do not infer success"))
        if status != "hold" and (row.get("auth") in ("AUTH_EXPIRED", "AUTH_REQUIRED") or row.get("version_state") == "DRIFT"):
            causes.extend(hold_causes(row))
        summaries.append((str(name), label, row_status(row), row, causes))
    actionable = [(name, label, causes) for name, label, _, _, causes in summaries if causes]
    expected_gate = "HOLD" if any(status == "hold" for _, _, status, _, _ in summaries) else "UNKNOWN" if any(status == "unknown" for _, _, status, _, _ in summaries) else "PASS"
    if gate != expected_gate or (probe_exit is not None and probe_exit != int(gate != "PASS")):
        actionable.append(("evidence", "Evidence", [("aggregate gate or process exit inconsistent", "inspect structured capture; no PASS inferred")]))
    if gate == "HOLD" and not actionable:
        actionable.append(("evidence", "Evidence", [("HOLD without details", "inspect capture")]))

    section = [
        f"- Aggregate gate: {gate} (before: {before_text}; baseline is offline).",
        f"- Policy: {cell(policy)}; no model calls or login. Only explicitly authorized manual renewal uses the native store.",
        ("- Status vocabulary: PASS = verified read-only; HOLD = actionable below; "
        "UNKNOWN = expected without evidence (no model test), not a failure."),
        "",
        table(
            [
                [
                    cell(label),
                    cell(version_text(row) if isinstance(row, dict) else "unknown (malformed row)"),
                    cell(row.get("auth", "unknown") if isinstance(row, dict) else "malformed"),
                    cell(row.get("execution", "NOT_PROBED") if isinstance(row, dict) else "malformed"),
                    cell(row.get("renewal", "NOT_APPLICABLE")),
                    cell(gate_value(row.get("gate")) if isinstance(row, dict) else "UNKNOWN"),
                    cell(status),
                ]
                for _, label, status, row, _ in summaries
            ],
            ["Runtime", "Version", "Auth", "Execution", "Renewal", "Gate", "Status"],
        ),
    ]
    if actionable:
        section.extend(["", "### Actionable findings (cause and suggested next step)", "",
                        table(
                            [
                                [cell(label), cell(cause), cell(hint)]
                                for _, label, causes in actionable
                                for cause, hint in causes
                            ],
                            ["Runtime", "Cause", "Suggested next step"],
                        )])
    else:
        section.extend(["", ("No actionable runtime findings: no HOLD, missing evidence, "
                            "timeout or required/expired auth in this capture.")])
    expected = []
    for name, label, status, row, causes in summaries:
        if status == "unknown" and not causes and isinstance(row, dict):
            expected.extend(f"{cell(label)}: {cell(reason)}" for reason in not_actionable_reasons(name, row))
    if expected:
        section.extend(["", "### Expected, not actionable", ""])
        section.extend(f"- {reason}" for reason in expected)

    for name, _label, causes in actionable:
        for cause, hint in causes:
            events.append(["WARN", f"runtime {name}", "observed", gate_value(runtimes.get(name, {}).get("gate")) if isinstance(runtimes.get(name), dict) else "UNKNOWN", f"{cause} - {hint}"])
    for name, label, status, row, _ in summaries:
        if status == "pass" and row.get("renewal") == "RENEWED":
            events.append(["CHECKED", f"runtime {label}", "AUTH_EXPIRED", "RENEWED", "native renewal and identity verified"])
    if actionable:
        summary_state = "WARN"
        count_text = f"{len(actionable)} of {len(summaries)} runtimes actionable"
    elif gate == "UNKNOWN":
        summary_state = "CHECKED"
        count_text = "aggregate UNKNOWN without actionable failures (model execution and remote routes deliberately not proven)"
    else:
        summary_state = "CHECKED"
        count_text = f"aggregate PASS ({len(summaries)} runtimes verified read-only)"
    events.append([summary_state, "Agent Runtime Health", before_text, gate,
                   f"structured --probe --json report; {count_text}; details in tooling.md"])
    return "\n".join(section), events


def write_events(path: Path, events: list[list[str]]) -> None:
    lines = ["state\titem\tbefore\tafter\tmessage"]
    lines.extend("\t".join(str(field).replace("\t", " ").replace("\n", " ").replace("\r", " ") or "-" for field in row) for row in events)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", required=True, help="Structured runtime-health capture (after).")
    parser.add_argument("--before", help="Optional unprobed pre-maintenance runtime capture.")
    parser.add_argument("--probe-exit", type=int)
    parser.add_argument("--events-out", required=True, help="TSV event summary for the terminal emitter.")
    args = parser.parse_args(argv)
    try:
        after, problem = load_document(args.json)
        before = None
        if args.before and problem is None:
            before, before_problem = load_document(args.before)
            if before_problem is not None:
                before = None  # an unreadable baseline is informational, never a gate
        section, events = build_section(after, before, problem, args.probe_exit)
        write_events(Path(args.events_out), events)
    except (OSError, ValueError, TypeError) as exc:
        print(f"runtime report rendering failed: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(section)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
