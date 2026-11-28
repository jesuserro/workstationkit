#!/usr/bin/env bash
# Launch a visible FirstMate primary in the Herdr pane the Captain is watching.
# Default: Pi. Recovery alternates: --cursor-auto or --codex (interactive).
set -euo pipefail

usage() {
	cat >&2 <<'EOF'
Usage: pkc-firstmate-visible [--project <id>] [--cursor-auto|--codex]
                             [--model <id>] [--effort <level>] [--] [pi-args...]

Must run inside a visible Herdr pane (HERDR_ENV=1).

  (default)           exec Pi from verified FIRSTMATE_SRC
  --cursor-auto       exec cursor-agent --yolo --sandbox disabled --approve-mcps --trust --model auto
  --codex             exec Codex with explicit trusted-project full-access permissions;
                      requires --project and never falls back to Cursor or Pi
  --model <id>        Codex model (default: gpt-5.6-luna)
  --effort <level>    Codex reasoning effort (default: medium)
  --project <id>      set FM_HOME to ${XDG_STATE_HOME:-$HOME/.local/state}/firstmate/<id>
                      (required for --cursor-auto unless FM_HOME is already set)

Project ids: non-empty single segment [A-Za-z0-9._-], start/end alphanumeric.
Rejects empty, slash, '..', and missing scoped homes. Never falls back to the
unscoped generic FM_HOME when --project is requested or for --cursor-auto
without an explicit FM_HOME.

One-command recovery (after sourcing aliases):
  pkc-fm-cursor dotfiles
EOF
}

pkc_validate_project_id() {
	local id="$1"
	if [[ -z "$id" ]]; then
		echo "ERROR: --project requires a non-empty project id." >&2
		return 2
	fi
	case "$id" in
	*/* | *\\* | *..*)
		echo "ERROR: invalid project id '$id' (no slashes, backslashes, or '..')." >&2
		return 2
		;;
	esac
	if [[ ! "$id" =~ ^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$ ]]; then
		echo "ERROR: invalid project id '$id' (allowed: [A-Za-z0-9._-], must start/end alphanumeric)." >&2
		return 2
	fi
	return 0
}

mode=pi
project=""
codex_model="gpt-5.6-luna"
codex_effort="medium"
codex_model_set=0
codex_effort_set=0
pi_args=()
while [[ $# -gt 0 ]]; do
	case "$1" in
	-h | --help)
		usage
		exit 0
		;;
	--project)
		if [[ $# -lt 2 ]]; then
			echo "ERROR: --project requires a project id." >&2
			usage
			exit 2
		fi
		project="$2"
		shift 2
		;;
	--cursor-auto)
		mode=cursor-auto
		shift
		;;
	--codex)
		mode=codex
		shift
		;;
	--model)
		[[ $# -ge 2 ]] || {
			echo "ERROR: --model requires a value." >&2
			exit 2
		}
		codex_model="$2"
		codex_model_set=1
		shift 2
		;;
	--effort)
		[[ $# -ge 2 ]] || {
			echo "ERROR: --effort requires a value." >&2
			exit 2
		}
		codex_effort="$2"
		codex_effort_set=1
		shift 2
		;;
	--)
		shift
		pi_args+=("$@")
		break
		;;
	*)
		if [[ "$mode" != pi || -n "$project" ]]; then
			echo "ERROR: unexpected argument: $1" >&2
			usage
			exit 2
		fi
		pi_args+=("$@")
		break
		;;
	esac
done

if [[ "$mode" != codex && ("$codex_model_set" -eq 1 || "$codex_effort_set" -eq 1) ]]; then
	echo "ERROR: --model and --effort are valid only with --codex; refusing a silent mode mismatch." >&2
	exit 2
fi
if [[ "$mode" == codex && ! "$codex_effort" =~ ^(minimal|low|medium|high|xhigh)$ ]]; then
	echo "ERROR: invalid Codex effort '$codex_effort' (expected minimal, low, medium, high, or xhigh)." >&2
	exit 2
fi
if [[ "$mode" == codex && ! "$codex_model" =~ ^[A-Za-z0-9][A-Za-z0-9._:/-]*$ ]]; then
	echo "ERROR: invalid Codex model '$codex_model'; refusing an empty or malformed model id." >&2
	exit 2
fi

if [[ "$mode" == codex && -z "$project" ]]; then
	echo "ERROR: --codex requires --project <id>; refusing an unscoped supervisor home." >&2
	exit 2
fi

if [[ "${HERDR_ENV:-}" != "1" ]]; then
	echo "ERROR: pkc-firstmate-visible must be started from a visible Herdr pane." >&2
	echo "Open/attach Herdr first, then run: pkc-firstmate-visible" >&2
	exit 2
fi

state_root="${XDG_STATE_HOME:-$HOME/.local/state}/firstmate"
if [[ -n "$project" ]]; then
	pkc_validate_project_id "$project" || exit $?
	scoped_home="${state_root}/${project}"
	if [[ ! -d "$scoped_home" ]]; then
		echo "ERROR: project FirstMate home missing at $scoped_home (refusing generic FM_HOME fallback)." >&2
		exit 2
	fi
	export FM_HOME="$scoped_home"
elif [[ -n "${FM_HOME:-}" ]]; then
	export FM_HOME
elif [[ "$mode" == cursor-auto ]]; then
	echo "ERROR: --cursor-auto refuses unscoped generic FM_HOME." >&2
	echo "Use one-command recovery: pkc-fm-cursor <project-id>   # e.g. pkc-fm-cursor dotfiles" >&2
	echo "  or: pkc-firstmate-visible --project <id> --cursor-auto" >&2
	echo "  or: export FM_HOME to the project-scoped home before launching." >&2
	exit 2
else
	export FM_HOME="$state_root"
fi

export FIRSTMATE_SRC="${FIRSTMATE_SRC:-${XDG_DATA_HOME:-$HOME/.local/share}/firstmate-src}"
export FM_BACKEND=herdr

[[ -d "$FIRSTMATE_SRC/.git" ]] || {
	echo "ERROR: FirstMate checkout missing at $FIRSTMATE_SRC; run make firstmate-reconcile." >&2
	exit 1
}

inbox="$FIRSTMATE_SRC/bin/fm-inbox.sh"
[[ -x "$inbox" ]] || {
	echo "ERROR: FirstMate inbox missing at $inbox; run make firstmate-reconcile." >&2
	exit 1
}

ready_json="$("$inbox" ready)" || {
	echo "ERROR: could not inspect FirstMate readiness for $FM_HOME." >&2
	exit 1
}

lock_detail="$(
	python3 - "$ready_json" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
lock = data.get("lock") or {}
print("%s\t%s\t%s" % (
    lock.get("state") or "unknown",
    lock.get("pid") or "",
    "1" if lock.get("live_harness") is True else "0",
))
PY
)" || {
	echo "ERROR: could not parse FirstMate readiness for $FM_HOME." >&2
	exit 1
}
IFS=$'\t' read -r lock_state lock_pid live_harness <<<"$lock_detail"
if [[ "$lock_state" == "held" ]]; then
	echo "ERROR: FirstMate primary already holds the session lock for $FM_HOME." >&2
	[[ -z "$lock_pid" ]] || echo "Lock holder pid: $lock_pid" >&2
	echo "Refusing to open a second primary. Use the already-visible primary or stop it cleanly first (/quit)." >&2
	exit 3
fi
if [[ "$lock_state" == "stale" ]]; then
	# Guarded native reclaim path (previous review): Dotfiles never deletes locks. When
	# ready reports stale AND identity checks prove the recorded pid is dead
	# (and not a live harness), allow launch so upstream fm-lock.sh can
	# atomically reclaim on session start. Live-owner gates stay intact.
	# Fail closed: missing/nonzero/unrecognized fm-lock status never proceeds.
	pid_alive=0
	if [[ -n "$lock_pid" && "$lock_pid" =~ ^[0-9]+$ && -d "/proc/$lock_pid" ]]; then
		pid_alive=1
	fi
	if [[ "$live_harness" == "1" || "$pid_alive" -eq 1 ]]; then
		echo "ERROR: FirstMate reports stale lock but pid $lock_pid still looks live." >&2
		echo "Refusing launch; do not delete locks. Use /quit in the visible pane or wait for native reclaim." >&2
		exit 3
	fi
	fm_lock_bin="$FIRSTMATE_SRC/bin/fm-lock.sh"
	if [[ ! -x "$fm_lock_bin" ]]; then
		echo "ERROR: native fm-lock.sh missing or not executable at $fm_lock_bin." >&2
		echo "Refusing stale-lock reclaim without independently corroborated lock status." >&2
		echo "Do not delete locks; restore FIRSTMATE_SRC or wait for native reclaim." >&2
		exit 3
	fi
	lock_status_rc=0
	lock_status_line=""
	set +e
	lock_status_line="$(FM_HOME="$FM_HOME" "$fm_lock_bin" status 2>/dev/null)"
	lock_status_rc=$?
	set -e
	if [[ "$lock_status_rc" -ne 0 ]]; then
		echo "ERROR: fm-lock.sh status failed (exit $lock_status_rc); refusing stale-lock reclaim." >&2
		echo "Do not delete locks. Restore lock tooling or wait for native reclaim." >&2
		exit 3
	fi
	case "$lock_status_line" in
	'lock: free' | 'lock: stale ('*)
		# Independently corroborated free/stale: proceed; native acquire reclaims.
		echo "stale_lock_reclaim=allow native=fm-lock.sh pid=${lock_pid:-none} status=${lock_status_line}" >&2
		echo "Dotfiles will not delete state/.lock; session start acquires via upstream reclaim." >&2
		;;
	lock:\ held*)
		echo "ERROR: fm-lock.sh status reports a live holder while ready said stale." >&2
		echo "Refusing launch to protect the live owner. fm-lock status: $lock_status_line" >&2
		exit 3
		;;
	*)
		echo "ERROR: unrecognized fm-lock.sh status; refusing stale-lock reclaim." >&2
		echo "Expected exactly 'lock: free' or 'lock: stale (...)'. Got: ${lock_status_line:-<empty>}" >&2
		echo "Do not delete locks." >&2
		exit 3
		;;
	esac
fi

if [[ "$mode" == codex ]]; then
	[[ -d "$FM_HOME/state" && -w "$FM_HOME/state" ]] || {
		echo "ERROR: Codex supervisor cannot write FirstMate state at $FM_HOME/state." >&2
		echo "The current sandbox is incompatible; launch this explicit project mode with --sandbox danger-full-access --ask-for-approval never." >&2
		exit 4
	}
	codex_bin="$(command -v codex || true)"
	[[ -n "$codex_bin" ]] || {
		echo "ERROR: codex not found on PATH; refusing a silent harness fallback." >&2
		exit 1
	}
	if ! "$codex_bin" login status >/dev/null 2>&1; then
		echo "ERROR: Codex login preflight failed; refusing to start the FirstMate supervisor." >&2
		exit 4
	fi
	echo "codex_preflight=pass project=$project fm_home=$FM_HOME sandbox=danger-full-access approvals=never" >&2
fi

cd "$FIRSTMATE_SRC"

if [[ "$mode" == cursor-auto ]]; then
	cursor_bin="$(command -v cursor-agent || true)"
	[[ -n "$cursor_bin" ]] || {
		echo "ERROR: cursor-agent not found on PATH; install Cursor Agent CLI before --cursor-auto recovery." >&2
		exit 1
	}
	# Interactive primary only (not headless -p): --trust loads project hooks.
	exec "$cursor_bin" --yolo --sandbox disabled --approve-mcps --trust --model auto
fi

if [[ "$mode" == codex ]]; then
	# Explicit project launch only; upstream FirstMate still owns crewmate policy.
	exec "$codex_bin" --model "$codex_model" \
		-c "model_reasoning_effort=\"$codex_effort\"" \
		--sandbox danger-full-access --ask-for-approval never
fi

if [[ -n "$project" ]]; then
	exec pi --approve "${pi_args[@]}"
fi
exec pi "${pi_args[@]}"
