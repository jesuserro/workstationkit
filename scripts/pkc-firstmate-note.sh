#!/usr/bin/env bash
set -euo pipefail

# Director handoff to a visible FirstMate primary (previous review / previous review).
# Ownership: upstream fm-inbox.sh for note/announce/receipts/ready.
# Dotfiles adds bounded delivery classification + optional native re-announce.
# Never starts a watcher, Herdr session, or second primary.

export FM_HOME="${FM_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/firstmate}"
export FIRSTMATE_SRC="${FIRSTMATE_SRC:-${XDG_DATA_HOME:-$HOME/.local/share}/firstmate-src}"
export FM_BACKEND=herdr

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

resolve_delivery_cli() {
	local candidate
	# Prefer an explicit override, then the source-tree sibling (readable .py),
	# then a PATH install. Python modules need not be +x.
	if [[ -n "${PKC_FIRSTMATE_DELIVERY:-}" && -f "${PKC_FIRSTMATE_DELIVERY}" ]]; then
		printf '%s\n' "${PKC_FIRSTMATE_DELIVERY}"
		return 0
	fi
	if [[ -f "${SCRIPT_DIR}/pkc_firstmate_delivery.py" ]]; then
		printf '%s\n' "${SCRIPT_DIR}/pkc_firstmate_delivery.py"
		return 0
	fi
	if candidate="$(command -v pkc-firstmate-delivery 2>/dev/null)" && [[ -f "$candidate" ]]; then
		printf '%s\n' "$candidate"
		return 0
	fi
	return 1
}

inbox="$FIRSTMATE_SRC/bin/fm-inbox.sh"
[[ -x "$inbox" ]] || {
	echo "ERROR: FirstMate inbox missing at $inbox; run make firstmate-reconcile." >&2
	exit 1
}

delivery_cli="$(resolve_delivery_cli)" || {
	echo "ERROR: pkc_firstmate_delivery.py missing beside this script or on PATH." >&2
	exit 1
}

with_receipts=0
wait_reply_seconds=""
repair_announce=0
has_request_id=0
request_id_value=""
note_args=()
while (($#)); do
	case "$1" in
	--with-receipts)
		with_receipts=1
		shift
		;;
	--wait-reply)
		[[ $# -ge 2 ]] || {
			echo "ERROR: --wait-reply requires seconds." >&2
			exit 2
		}
		[[ "$2" =~ ^[0-9]+$ ]] || {
			echo "ERROR: --wait-reply seconds must be a non-negative integer." >&2
			exit 2
		}
		with_receipts=1
		wait_reply_seconds="$2"
		shift 2
		;;
	--repair-announce)
		# Bounded native wake repair: at most one extra fm-inbox.sh announce.
		repair_announce=1
		with_receipts=1
		shift
		;;
	--request-id)
		[[ $# -ge 2 ]] || {
			echo "ERROR: --request-id requires a value." >&2
			exit 2
		}
		has_request_id=1
		request_id_value="$2"
		note_args+=("$1" "$2")
		shift 2
		;;
	--)
		note_args+=("$@")
		break
		;;
	*)
		note_args+=("$1")
		shift
		;;
	esac
done
if [[ "$has_request_id" -ne 1 ]]; then
	echo "ERROR: pkc-firstmate-note requires --request-id <stable-id> for idempotent delivery." >&2
	exit 2
fi

ready_json="$("$inbox" ready)" || {
	echo "ERROR: could not inspect FirstMate readiness for $FM_HOME." >&2
	exit 1
}

can_receive="$(
	python3 - "$ready_json" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
value = data.get("can_receive")
print("true" if value is True else "false" if value is False else "unknown")
PY
)" || {
	echo "ERROR: could not parse FirstMate readiness for $FM_HOME." >&2
	exit 1
}

lock_state="$(
	python3 - "$ready_json" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
print(((data.get("lock") or {}).get("state")) or "")
PY
)"

if [[ "$lock_state" == "stale" ]]; then
	echo "ERROR: FirstMate lock is stale for $FM_HOME; do not delete locks — /quit then pkc-fm-cursor in the visible Herdr pane." >&2
	exit 2
fi

if [[ "$can_receive" != "true" ]]; then
	echo "ERROR: visible FirstMate primary is not ready to receive inbox notes for $FM_HOME (can_receive=$can_receive)." >&2
	echo "Start or recover it with pkc-firstmate-visible in the Herdr pane the Captain is watching." >&2
	exit 2
fi

# After native note/announce may have side effects: never dump private bodies,
# and never push Directors toward a different --request-id (previous review).
_pkc_post_native_save_hint() {
	local detail=${1:-}
	if [[ -n "$detail" ]]; then
		echo "ERROR: $detail" >&2
	fi
	echo "ERROR: the note may already be saved/announced (id=${note_id:-unknown} request_id=${request_id_value:-unknown}); inspect native receipts and reuse the same --request-id. Do NOT resubmit with a different request-id." >&2
}

note_json="$("$inbox" note --json "${note_args[@]}")" || note_rc=$?
note_rc=${note_rc:-0}
note_id=""
if ! note_id="$(
	python3 - "$note_json" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
note_id = data.get("id")
if not note_id:
    raise SystemExit(1)
print(note_id)
PY
)"; then
	# Native send already ran; malformed/missing id must not exit 0 or echo bodies.
	_pkc_post_native_save_hint "could not parse native note id after send for $FM_HOME."
	if [[ "$note_rc" -eq 0 ]]; then
		exit 1
	fi
	exit "$note_rc"
fi

announce_json="$("$inbox" announce --json "$note_id")" || announce_rc=$?
announce_rc=${announce_rc:-0}
if [[ "$announce_rc" -ne 0 ]]; then
	# Note id is known; announce failed — do not print raw note/announce bodies.
	_pkc_post_native_save_hint "native announce failed after note save for $FM_HOME (announce_rc=$announce_rc)."
	if [[ "$note_rc" -ne 0 ]]; then
		exit "$note_rc"
	fi
	exit "$announce_rc"
fi

# Large native receipts must not travel on argv (E2BIG / previous review). Stage privately.
_pkc_receipts_files=()
_pkc_cleanup_receipts_files() {
	local f
	for f in "${_pkc_receipts_files[@]:-}"; do
		rm -f -- "$f"
	done
	_pkc_receipts_files=()
}
trap '_pkc_cleanup_receipts_files' EXIT

_pkc_post_save_classify_error() {
	_pkc_post_native_save_hint "delivery classification failed after native note save."
}

classify_delivery() {
	local receipts_json=$1
	local timed_out=$2
	local wake_repair_json=${3:-}
	local receipts_file=""
	local classify_rc=0
	local out=""
	local -a classify_args

	# Private temp file keeps the unbounded snapshot off execve argv.
	receipts_file="$(
		umask 077
		mktemp "${TMPDIR:-/tmp}/pkc-fm-receipts.XXXXXX"
	)" || {
		_pkc_post_save_classify_error
		return 1
	}
	_pkc_receipts_files+=("$receipts_file")
	# Prefer printf over echo; never log the snapshot body. Force owner-only mode.
	if ! printf '%s' "$receipts_json" >"$receipts_file" || ! chmod 600 "$receipts_file"; then
		rm -f -- "$receipts_file"
		_pkc_post_save_classify_error
		return 1
	fi

	classify_args=(
		classify
		--note-id "$note_id"
		--request-id "$request_id_value"
		--note-json "$note_json"
		--announce-json "$announce_json"
		--receipts-file "$receipts_file"
		--ready-json "$ready_json"
		--fm-home "$FM_HOME"
		--note-result
	)
	if [[ -n "$wait_reply_seconds" ]]; then
		classify_args+=(--wait-reply-seconds "$wait_reply_seconds")
	fi
	if [[ "$timed_out" == "1" ]]; then
		classify_args+=(--wait-reply-timed-out)
	fi
	if [[ -n "$wake_repair_json" ]]; then
		classify_args+=(--wake-repair-json "$wake_repair_json")
	fi
	out="$(python3 "$delivery_cli" "${classify_args[@]}")" || classify_rc=$?
	# Immediate unlink; EXIT trap remains a safety net (rm -f is idempotent).
	rm -f -- "$receipts_file"
	if [[ "$classify_rc" -ne 0 ]]; then
		_pkc_post_save_classify_error
		return "$classify_rc"
	fi
	printf '%s\n' "$out"
}

if [[ "$with_receipts" -eq 1 ]]; then
	receipts_json=""
	receipt_state_json=""
	wake_repair_json=""
	repair_attempted=0
	wait_deadline=$((SECONDS + ${wait_reply_seconds:-0}))
	while true; do
		receipts_json="$("$inbox" receipts --all-pending --all-handled --all-replies)" || {
			_pkc_post_native_save_hint "could not read native FirstMate inbox receipts for $FM_HOME."
			exit 1
		}
		receipt_state_json="$(classify_delivery "$receipts_json" 0 "$wake_repair_json")"
		if [[ -z "$wait_reply_seconds" ]]; then
			break
		fi
		if python3 - "$receipt_state_json" <<'PY'; then
import json, sys

state = json.loads(sys.argv[1])
raise SystemExit(0 if state.get("reply_received") else 1)
PY
			break
		fi

		# Mid-wait: one bounded native announce repair when still pending.
		# A successful second announce is NOT progress — re-classify receipts.
		if [[ "$repair_announce" -eq 1 && "$repair_attempted" -eq 0 ]]; then
			if python3 - "$receipt_state_json" <<'PY'; then
import json, sys

state = json.loads(sys.argv[1])
ack = state.get("acknowledgement") or {}
claims = state.get("claims") or {}
# Only repair when announced but not yet consumed/ACK'd.
raise SystemExit(
    0
    if claims.get("announced") and not ack.get("acknowledged") and not ack.get("handled")
    else 1
)
PY
				repair_attempted=1
				before_repair_json="$receipt_state_json"
				repair_out="$("$inbox" announce --json "$note_id")" || repair_rc=$?
				repair_rc=${repair_rc:-0}
				announce_json="$repair_out"
				# Re-read receipts immediately to measure true progress.
				receipts_json="$("$inbox" receipts --all-pending --all-handled --all-replies)" || true
				after_repair_json="$(classify_delivery "$receipts_json" 0 "")"
				progress_mod="${SCRIPT_DIR}/pkc_firstmate_delivery.py"
				[[ -f "$progress_mod" ]] || progress_mod="$delivery_cli"
				wake_repair_json="$(
					python3 - "$repair_out" "$repair_rc" "$before_repair_json" "$after_repair_json" \
						"$progress_mod" <<'PY'
import importlib.util
import json
import sys
from pathlib import Path

raw, rc = sys.argv[1], int(sys.argv[2])
before = json.loads(sys.argv[3])
after = json.loads(sys.argv[4])
mod_path = Path(sys.argv[5])
spec = importlib.util.spec_from_file_location("pkc_firstmate_delivery", mod_path)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)
try:
    body = json.loads(raw) if raw else {}
except json.JSONDecodeError:
    body = {"raw": raw}
progress = mod.delivery_progress(
    before.get("delivery") or before, after.get("delivery") or after
)
announce_ok = rc == 0 and bool(body)
print(
    json.dumps(
        {
            "attempted": True,
            "native": "fm-inbox.sh announce",
            "exit_code": rc,
            "announce": body,
            "announce_ok": announce_ok,
            "progress": progress.get("progress"),
            "progress_kind": progress.get("kind"),
            "progress_detail": progress,
            "second_plane": False,
            "hidden_session": False,
        },
        separators=(",", ":"),
    )
)
PY
				)"
				receipt_state_json="$(classify_delivery "$receipts_json" 0 "$wake_repair_json")"
			fi
		fi

		((SECONDS >= wait_deadline)) && {
			# One readiness refresh only on the timeout path for verdict accuracy.
			ready_json="$("$inbox" ready)" || true
			receipt_state_json="$(classify_delivery "$receipts_json" 1 "$wake_repair_json")"
			printf '%s\n' "$receipt_state_json"
			verdict="$(
				python3 - "$receipt_state_json" <<'PY'
import json, sys
print(json.loads(sys.argv[1]).get("verdict") or "timeout_no_reply")
PY
			)"
			echo "ERROR: timed out waiting for native FirstMate inbox reply for $note_id after ${wait_reply_seconds}s (verdict=$verdict)." >&2
			exit 4
		}
		sleep 1
	done
	printf '%s\n' "$receipt_state_json"
elif [[ "$note_rc" -ne 0 ]]; then
	printf '%s\n' "$announce_json"
else
	printf '%s\n' "$note_json"
fi
