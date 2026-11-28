#!/usr/bin/env python3
"""Director-side FirstMate delivery classification (Dotfiles PKC, previous review).

Bounded, idempotent verification over native ``fm-inbox.sh`` receipts only.
Never starts a watcher, Herdr session, or second primary. Never claims
ChatGPT push publication or automatic quota handoff.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCHEMA = "pkc-firstmate-delivery.v1"
NOTE_RESULT_SCHEMA = "pkc-firstmate-note-result.v1"

# Delivery ladder (monotonic for a single note/request):
#   submitted → announced → consumed → replied → completed
# "completed" here means a matching native reply exists — not forge publish.
PHASES = (
    "not_submitted",
    "submitted",
    "announced",
    "consumed",
    "replied",
    "completed",
)

ROW_KEYS = (
    "id",
    "note_id",
    "noteId",
    "request_id",
    "requestId",
    "acknowledged",
    "acknowledged_at",
    "acknowledgedAt",
    "handled_at",
    "handledAt",
    "consumed_at",
    "consumedAt",
    "announced",
    "announce_state",
    "announceState",
    "status",
    "state",
    "result",
    "reply",
    "replies",
    "outcome",
)

CLAIMS_FORBIDDEN = (
    "chatgpt_push",
    "spontaneous_callback",
    "automatic_quota_handoff",
    "forge_merged",
    "release_published",
)


def matches_row(row: Any, *, note_id: str, request_id: str) -> bool:
    if not isinstance(row, dict):
        return False
    note_values = (row.get("id"), row.get("note_id"), row.get("noteId"))
    request_values = (row.get("request_id"), row.get("requestId"))
    if note_id and note_id in note_values:
        return True
    return bool(request_id and request_id in request_values)


def scrub_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in ROW_KEYS if key in row}


def has_reply_value(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (dict, list, str)):
        return bool(value)
    return True


def extract_matched(
    receipts: dict[str, Any], *, note_id: str, request_id: str
) -> dict[str, Any]:
    matched: dict[str, list[dict[str, Any]]] = {"pending": [], "handled": []}
    reply_candidates: list[Any] = []
    reply_keys: set[str] = set()

    def append_reply(value: Any) -> None:
        if not has_reply_value(value):
            return
        key = json.dumps(value, sort_keys=True, separators=(",", ":"))
        if key in reply_keys:
            return
        reply_keys.add(key)
        reply_candidates.append(value)

    for section in ("pending", "handled"):
        for row in receipts.get(section) or []:
            if not matches_row(row, note_id=note_id, request_id=request_id):
                continue
            matched[section].append(scrub_row(row))
            append_reply(row.get("reply"))
            for reply in row.get("replies") or []:
                append_reply(reply)

    for reply in receipts.get("replies") or []:
        if matches_row(reply, note_id=note_id, request_id=request_id):
            append_reply(reply)

    return {
        "schema": receipts.get("schema"),
        "id": note_id,
        "request_id": request_id,
        "pending": matched["pending"],
        "handled": matched["handled"],
        "replies": reply_candidates,
    }


def _row_announced(row: dict[str, Any]) -> bool | None:
    if "announced" in row:
        value = row.get("announced")
        if value is True:
            return True
        if value is False:
            return False
    for key in ("announce_state", "announceState", "status", "state"):
        raw = row.get(key)
        if isinstance(raw, str):
            lowered = raw.lower()
            if lowered in ("announced", "queued", "pending"):
                return True
            if lowered in ("unannounced", "not_announced"):
                return False
    return None


def classify_delivery(
    *,
    note_id: str,
    request_id: str,
    note: dict[str, Any] | None = None,
    announce: dict[str, Any] | None = None,
    receipts: dict[str, Any] | None = None,
    ready: dict[str, Any] | None = None,
    wait_reply_seconds: int | None = None,
    wait_reply_timed_out: bool = False,
    wake_repair: dict[str, Any] | None = None,
    fm_home: str | None = None,
) -> dict[str, Any]:
    """Classify submitted/announced/consumed/replied without false publication claims."""
    note = note or {}
    announce = announce or {}
    receipts = receipts or {}
    ready = ready or {}

    matched = extract_matched(receipts, note_id=note_id, request_id=request_id)
    pending_rows = matched["pending"]
    handled_rows = matched["handled"]
    reply_candidates = matched["replies"]

    submitted = bool(note_id) and (
        bool(note.get("id"))
        or bool(note.get("saved"))
        or bool(pending_rows)
        or bool(handled_rows)
    )
    announced_flag = note.get("announced")
    if announced_flag is None:
        announced_flag = announce.get("announced")
    if announced_flag is None:
        for row in pending_rows + handled_rows:
            inferred = _row_announced(row)
            if inferred is not None:
                announced_flag = inferred
                break
    announced = announced_flag is True or (
        bool(announce.get("id")) and announce.get("announced") is not False
    )

    acknowledged = any(
        bool(row.get("acknowledged")) for row in pending_rows + handled_rows
    ) or bool(handled_rows)
    consumed = acknowledged or bool(handled_rows)
    has_reply = any(has_reply_value(reply) for reply in reply_candidates)
    # Native reply is the terminal Director-visible success. Do not rename to
    # "published" — forge merge/release stays outside this ladder.
    completed = has_reply

    if completed:
        phase = "completed"
    elif has_reply:
        phase = "replied"
    elif consumed:
        phase = "consumed"
    elif announced and submitted:
        phase = "announced"
    elif submitted:
        phase = "submitted"
    else:
        phase = "not_submitted"

    can_receive = ready.get("can_receive")
    wake = ready.get("wake_consumer") or {}
    wake_healthy = (wake.get("state") == "healthy") or can_receive is True
    lock = ready.get("lock") or {}
    lock_state = lock.get("state")

    verdict = "ok"
    blocked_reason = None
    if lock_state == "stale":
        verdict = "blocked_stale_lock"
        blocked_reason = (
            "Native ready reports stale lock for note delivery. Launchers may "
            "allow start only after verifying the recorded pid is dead so "
            "upstream fm-lock.sh can reclaim; never delete locks from Dotfiles."
        )
    elif can_receive is False:
        verdict = "blocked_not_ready"
        blocked_reason = "Primary can_receive=false; recover visible primary before noting."
    elif wait_reply_timed_out and not has_reply and consumed:
        verdict = "ack_without_reply"
        blocked_reason = "Note was consumed/ACK'd but no matching reply arrived before timeout."
    elif wait_reply_timed_out and not has_reply and not consumed and announced and wake_healthy:
        verdict = "queued_not_consumed"
        blocked_reason = (
            "Note announced and readiness healthy, but not consumed before timeout "
            "(upstream FirstMate wake limitation at the pinned revision)."
        )
    elif wait_reply_timed_out and not has_reply:
        verdict = "timeout_no_reply"
        blocked_reason = "Timed out waiting for a matching native reply."
    elif note.get("outcome") in ("existing", "replay") or announce.get("outcome") == "replay":
        if has_reply:
            verdict = "duplicate_replay_completed"
        elif consumed:
            verdict = "duplicate_replay_consumed"
        else:
            verdict = "duplicate_replay"
    elif has_reply:
        verdict = "replied"
    elif consumed:
        verdict = "consumed"
    elif announced:
        verdict = "announced_only"
    elif submitted:
        verdict = "submitted_only"

    claims = {
        "submitted": submitted,
        "announced": bool(announced),
        "consumed": consumed,
        "acknowledged": acknowledged,
        "replied": has_reply,
        "completed": completed,
        # Explicit non-claims so Directors cannot treat announce as publication.
        "chatgpt_push": False,
        "spontaneous_callback": False,
        "automatic_quota_handoff": False,
        "forge_merged": False,
        "release_published": False,
    }

    acknowledgement = {
        "pending": bool(pending_rows),
        "handled": bool(handled_rows),
        "acknowledged": acknowledged,
        "reply_received": has_reply,
    }

    infrastructure_ready = can_receive is True and wake_healthy and lock_state != "stale"
    functional_e2e = bool(has_reply)
    blocked_upstream = bool(
        wait_reply_timed_out
        and announced
        and not consumed
        and infrastructure_ready
    )

    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "id": note_id,
        "request_id": request_id,
        "fm_home": fm_home,
        "phase": phase,
        "verdict": verdict,
        "claims": claims,
        "claims_forbidden_always_false": list(CLAIMS_FORBIDDEN),
        "acknowledgement": acknowledgement,
        "receipts": matched,
        "ready": {
            "can_receive": can_receive,
            "wake_consumer": wake,
            "lock": {"state": lock_state, "pid": lock.get("pid")},
        },
        "acceptance": {
            "infrastructure_ready": infrastructure_ready,
            "functional_e2e": functional_e2e,
            "blocked_upstream": blocked_upstream,
            # Never equate infra readiness with autonomous ChatGPT→FM delivery.
            "chatgpt_to_fm_autonomous": False,
        },
        "correlation": {
            "note_id": note_id,
            "request_id": request_id,
            "exact_ack_reply": has_reply and (acknowledged or bool(handled_rows)),
            "unrelated_ids_omitted": True,
        },
        "side_effects": "none-classify-only",
        "upstream_limitations": [
            (
                "Mid-cycle inbox wake for handling successors remains upstream "
                "(firstmate#5967 / PR #5981) until merged and pinned."
            ),
            "Healthy watcher + can_receive alone is not PASS for delivery.",
            "Pull-based receipts/replies only; no ChatGPT push claim.",
        ],
    }
    if blocked_reason:
        payload["blocked_reason"] = blocked_reason
    if wait_reply_seconds is not None:
        payload["wait_reply_seconds"] = wait_reply_seconds
        payload["wait_reply_timed_out"] = wait_reply_timed_out
    if wake_repair is not None:
        payload["wake_repair"] = wake_repair
    return payload


def build_note_result(
    *,
    note: dict[str, Any],
    announce: dict[str, Any],
    delivery: dict[str, Any],
    wait_reply_seconds: int | None = None,
    wait_reply_timed_out: bool | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema": NOTE_RESULT_SCHEMA,
        "id": delivery.get("id"),
        "request_id": delivery.get("request_id"),
        "reply_received": bool((delivery.get("acknowledgement") or {}).get("reply_received")),
        "phase": delivery.get("phase"),
        "verdict": delivery.get("verdict"),
        "claims": delivery.get("claims"),
        "acceptance": delivery.get("acceptance"),
        "delivery": delivery,
        "note": note,
        "announce": announce,
        "acknowledgement": delivery.get("acknowledgement"),
        "receipts": delivery.get("receipts"),
    }
    if wait_reply_seconds is not None:
        payload["wait_reply_seconds"] = wait_reply_seconds
    if wait_reply_timed_out is not None:
        payload["wait_reply_timed_out"] = wait_reply_timed_out
    if delivery.get("wake_repair") is not None:
        payload["wake_repair"] = delivery["wake_repair"]
    if delivery.get("blocked_reason"):
        payload["blocked_reason"] = delivery["blocked_reason"]
    return payload


def queued_not_consumed_despite_ready(
    *, pending_count: int, can_receive: Any, wake_state: str | None
) -> bool:
    """Health/diagnostic helper: announced queue sitting while readiness looks fine."""
    return pending_count > 0 and can_receive is True and (
        wake_state in (None, "healthy", "supervised") or wake_state == "healthy"
    )


def delivery_progress(
    before: dict[str, Any] | None, after: dict[str, Any] | None
) -> dict[str, Any]:
    """Compare two classify payloads: announce success ≠ consumption progress."""
    before = before or {}
    after = after or {}
    before_ack = before.get("acknowledgement") or {}
    after_ack = after.get("acknowledgement") or {}
    before_claims = before.get("claims") or {}
    after_claims = after.get("claims") or {}
    before_phase = before.get("phase") or "not_submitted"
    after_phase = after.get("phase") or "not_submitted"
    phase_rank = {name: idx for idx, name in enumerate(PHASES)}
    advanced = phase_rank.get(after_phase, -1) > phase_rank.get(before_phase, -1)
    consumed_now = (not before_claims.get("consumed")) and bool(after_claims.get("consumed"))
    replied_now = (not before_claims.get("replied")) and bool(after_claims.get("replied"))
    progress = bool(advanced or consumed_now or replied_now)
    kind = "none"
    if replied_now:
        kind = "replied"
    elif consumed_now:
        kind = "consumed"
    elif advanced:
        kind = "phase_advanced"
    return {
        "progress": progress,
        "kind": kind,
        "before_phase": before_phase,
        "after_phase": after_phase,
        "before_ack": {
            "acknowledged": bool(before_ack.get("acknowledged")),
            "handled": bool(before_ack.get("handled")),
            "reply_received": bool(before_ack.get("reply_received")),
        },
        "after_ack": {
            "acknowledged": bool(after_ack.get("acknowledged")),
            "handled": bool(after_ack.get("handled")),
            "reply_received": bool(after_ack.get("reply_received")),
        },
        # Explicit: a successful second announce is not progress by itself.
        "announce_success_is_not_progress": True,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pkc-firstmate-delivery",
        description="Classify FirstMate note delivery phases (Director-side).",
    )
    sub = p.add_subparsers(dest="command", required=True)

    classify = sub.add_parser("classify", help="Classify from JSON stdin or --*-json args")
    classify.add_argument("--note-id", required=True)
    classify.add_argument("--request-id", required=True)
    classify.add_argument("--note-json", default="")
    classify.add_argument("--announce-json", default="")
    classify.add_argument(
        "--receipts-json",
        default="",
        help="Inline receipts JSON (small fixtures only; prefer --receipts-file)",
    )
    classify.add_argument(
        "--receipts-file",
        default="",
        help="Path to receipts JSON (avoids E2BIG; preferred for native snapshots)",
    )
    classify.add_argument("--ready-json", default="")
    classify.add_argument("--fm-home", default="")
    classify.add_argument("--wait-reply-seconds", type=int, default=None)
    classify.add_argument("--wait-reply-timed-out", action="store_true")
    classify.add_argument("--wake-repair-json", default="")
    classify.add_argument(
        "--note-result",
        action="store_true",
        help="Emit pkc-firstmate-note-result.v1 wrapping the delivery block",
    )
    return p


def _loads(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    if raw == "-":
        raw = sys.stdin.read()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise SystemExit("ERROR: expected a JSON object")
    return data


def _loads_receipts(*, raw: str, path: str) -> dict[str, Any]:
    """Load receipts from a private file (preferred) or inline/stdin JSON."""
    if path:
        text = Path(path).read_text(encoding="utf-8")
        data = json.loads(text) if text else {}
        if not isinstance(data, dict):
            raise SystemExit("ERROR: expected a JSON object in --receipts-file")
        return data
    return _loads(raw)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != "classify":
        return 2
    note = _loads(args.note_json)
    announce = _loads(args.announce_json)
    receipts = _loads_receipts(raw=args.receipts_json, path=args.receipts_file)
    ready = _loads(args.ready_json)
    wake_repair = _loads(args.wake_repair_json) or None
    delivery = classify_delivery(
        note_id=args.note_id,
        request_id=args.request_id,
        note=note,
        announce=announce,
        receipts=receipts,
        ready=ready,
        wait_reply_seconds=args.wait_reply_seconds,
        wait_reply_timed_out=args.wait_reply_timed_out,
        wake_repair=wake_repair,
        fm_home=args.fm_home or None,
    )
    if args.note_result:
        timed_out_arg = (
            args.wait_reply_timed_out if args.wait_reply_seconds is not None else None
        )
        payload = build_note_result(
            note=note,
            announce=announce,
            delivery=delivery,
            wait_reply_seconds=args.wait_reply_seconds,
            wait_reply_timed_out=timed_out_arg,
        )
    else:
        payload = delivery
    print(json.dumps(payload, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
