#!/usr/bin/env bash
set -euo pipefail

usage() {
	cat >&2 <<'EOF'
Usage: pkc-cursor-worktree [--verify-only] [--wait-seconds N] [--branch NAME] [--head SHA] [--] <worktree>

Open Cursor on an exact WSL git worktree and verify Cursor reports that same
folder. This is a bounded launcher/check for launch-at-dispatch visibility
(WorkstationKit compatibility review), not a worker supervisor and not a polling daemon.

Run once after FirstMate/Treehouse assignment records the writer worktree;
use --verify-only before substantive edits. Prefer a single launch — do not
fire concurrent WSL remote-server installers when a window is already open.
EOF
}

die() {
	echo "ERROR: $*" >&2
	exit 2
}

cursor_bin="${PKC_CURSOR_BIN:-cursor}"
remote_authority="${PKC_CURSOR_REMOTE_AUTHORITY:-wsl+${WSL_DISTRO_NAME:-Ubuntu}}"
wait_seconds=15
verify_only=0
expected_branch=""
expected_head=""

while (($#)); do
	case "$1" in
	--verify-only)
		verify_only=1
		shift
		;;
	--wait-seconds)
		[[ $# -ge 2 ]] || die "--wait-seconds requires a value"
		wait_seconds="$2"
		shift 2
		;;
	--branch)
		[[ $# -ge 2 ]] || die "--branch requires a value"
		expected_branch="$2"
		shift 2
		;;
	--head)
		[[ $# -ge 2 ]] || die "--head requires a value"
		expected_head="$2"
		shift 2
		;;
	-h | --help)
		usage
		exit 0
		;;
	--)
		shift
		break
		;;
	-*)
		die "unknown option: $1"
		;;
	*)
		break
		;;
	esac
done

[[ "$wait_seconds" =~ ^[0-9]+$ ]] || die "--wait-seconds must be a non-negative integer"
[[ $# -eq 1 ]] || {
	usage
	exit 2
}

input_path="$1"
[[ -d "$input_path" ]] || die "worktree path does not exist: $input_path"
worktree="$(cd "$input_path" && pwd -P)"
top="$(git -C "$worktree" rev-parse --show-toplevel 2>/dev/null)" || die "not a git worktree: $worktree"
top="$(cd "$top" && pwd -P)"
[[ "$top" == "$worktree" ]] || die "path is not the git worktree root: path=$worktree root=$top"

branch="$(git -C "$worktree" branch --show-current)"
if [[ -n "$expected_branch" && "$branch" != "$expected_branch" ]]; then
	die "branch mismatch for $worktree: expected $expected_branch, got ${branch:-detached}"
fi

head="$(git -C "$worktree" rev-parse HEAD 2>/dev/null || true)"
if [[ -n "$expected_head" && "$head" != "$expected_head" ]]; then
	die "HEAD mismatch for $worktree: expected $expected_head, got ${head:-unknown}"
fi

folder_uri="vscode-remote://${remote_authority}${worktree}"
last_status=""

cursor_reports_worktree() {
	last_status="$("$cursor_bin" --status 2>&1)" || return 1
	grep -F -- "--folder-uri=${folder_uri}" <<<"$last_status" >/dev/null && return 0
	grep -F -- "cd '${worktree}' && /bin/sh" <<<"$last_status" >/dev/null && return 0
	return 1
}

if [[ "$verify_only" -ne 1 ]]; then
	"$cursor_bin" --new-window "$worktree" >/dev/null 2>&1 || {
		echo "ERROR: failed to launch Cursor for $worktree" >&2
		exit 1
	}
fi

deadline=$((SECONDS + wait_seconds))
while true; do
	if cursor_reports_worktree; then
		printf 'cursor_worktree_verified path=%s branch=%s head=%s folder_uri=%s\n' \
			"$worktree" "${branch:-detached}" "${head:-unknown}" "$folder_uri"
		exit 0
	fi
	((SECONDS >= deadline)) && break
	sleep 1
done

{
	echo "ERROR: Cursor did not report the expected worktree."
	echo "Expected folder URI: $folder_uri"
	echo "Expected path: $worktree"
	echo "Recent cursor --status excerpt:"
	printf '%s\n' "$last_status" | sed -n '1,40p'
} >&2
exit 3
