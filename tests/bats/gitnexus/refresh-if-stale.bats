#!/usr/bin/env bats

setup() {
	repo="$BATS_TEST_TMPDIR/repo"
	mkdir -p "$repo/scripts/lib"
	cp "$BATS_TEST_DIRNAME/../../../scripts/gnx-refresh-if-stale.sh" "$repo/scripts/"
	cat >"$repo/scripts/lib/gitnexus_runtime.sh" <<'SH'
_gnx_with_managed_node() {
	[[ "${1:-}" == status ]] || return 1
	[[ "${GNX_STATUS:-fresh}" != error ]] || return 1
	printf 'Status: %s\n' "${GNX_STATUS:-up-to-date}"
}
gitnexus_index_in_use() { [[ "${GNX_BUSY:-0}" == 1 ]]; }
gitnexus_analyze_here() {
	printf '%s\n' "$*" >>"$GNX_TRACE"
	[[ "${GNX_FAIL:-0}" != 1 ]] || return 1
	[[ "${GNX_BAD_META:-0}" != 1 ]] || return 0
	python3 - "$PWD" "$(git rev-parse HEAD)" <<'PY'
import json
import sys
from pathlib import Path
p = Path(".gitnexus/meta.json")
p.parent.mkdir(exist_ok=True)
p.write_text(json.dumps({"repoPath": sys.argv[1], "lastCommit": sys.argv[2], "branch": "main"}))
PY
}
SH
	printf '.gitnexus/\n' >"$repo/.gitignore"
	git -C "$repo" init -q -b main
	git -C "$repo" config user.email test@example.com
	git -C "$repo" config user.name test
	git -C "$repo" add .
	git -C "$repo" commit -qm init
	git -C "$repo" update-ref refs/remotes/origin/main HEAD
	export GNX_TRACE="$BATS_TEST_TMPDIR/trace"
}

seed() {
	python3 - "$repo" "$1" "${2:-main}" "${3:-$repo}" <<'PY'
import json
import sys
from pathlib import Path
p = Path(sys.argv[1]) / ".gitnexus/meta.json"
p.parent.mkdir(exist_ok=True)
p.write_text(json.dumps({"repoPath": sys.argv[4], "lastCommit": sys.argv[2], "branch": sys.argv[3]}))
PY
}

@test "fresh commit and native analyzer skips refresh" {
	seed "$(git -C "$repo" rev-parse HEAD)"
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -eq 0 ]
	[[ "$output" == *FRESH* ]]
	[ ! -e "$GNX_TRACE" ]
}

@test "stale index refreshes once with both no-generation flags" {
	seed 0000000000000000000000000000000000000000
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -eq 0 ]
	[[ "$output" == *REFRESHED* ]]
	[ "$(cat "$GNX_TRACE")" = "--force --skip-agents-md --skip-skills" ]
}

@test "native analyzer drift refreshes even on matching commit" {
	seed "$(git -C "$repo" rev-parse HEAD)"
	export GNX_STATUS=stale
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -eq 0 ]
	[[ "$output" == *RUNNER_DRIFT* ]]
}

@test "missing index refreshes but active lock is refused" {
	export GNX_BUSY=1
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *BUSY* ]]
	[ ! -e "$GNX_TRACE" ]
	unset GNX_BUSY
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -eq 0 ]
	[[ "$output" == *REFRESHED* ]]
}

@test "dirty checkout and branch divergence do not mutate" {
	touch "$repo/untracked"
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *dirty* ]]
	rm "$repo/untracked"
	git -C "$repo" checkout -qb feature
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *main* ]]
	[ ! -e "$GNX_TRACE" ]
}

@test "wrong metadata path and inconclusive native status fail closed" {
	seed "$(git -C "$repo" rev-parse HEAD)" main "$BATS_TEST_TMPDIR/wrong"
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *WRONG_PATH* ]]
	seed "$(git -C "$repo" rev-parse HEAD)"
	export GNX_STATUS=error
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *UNKNOWN* ]]
	[ ! -e "$GNX_TRACE" ]
}

@test "refresh failure and unverified metadata are not success" {
	seed 0000000000000000000000000000000000000000
	export GNX_FAIL=1
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *REFRESH_FAILED* ]]
	unset GNX_FAIL
	export GNX_BAD_META=1
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *REFRESH_UNVERIFIED* ]]
}

@test "sidecar recovery is refused even when no current holder is detected" {
	seed 0000000000000000000000000000000000000000
	touch "$repo/.gitnexus/lbug.wal"
	run bash "$repo/scripts/gnx-refresh-if-stale.sh"
	[ "$status" -ne 0 ]
	[[ "$output" == *"sidecar present"* ]]
	[ ! -e "$GNX_TRACE" ]
}
