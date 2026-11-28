#!/usr/bin/env bats
# v1.0.73: per-index safety and Node origin classification (synthetic /proc and lsof).

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	LIB="${DOTFILES_DIR}/scripts/lib/gitnexus_runtime.sh"
	NODE_LIB="${DOTFILES_DIR}/scripts/update/lib/node_runtime.sh"
	setup_temp_dir
	REPO="${TEST_TEMP_DIR}/repo"
	OTHER="${TEST_TEMP_DIR}/other"
	mkdir -p "$REPO/.gitnexus" "$OTHER" "${TEST_TEMP_DIR}/proc"
	: >"$REPO/.gitnexus/lbug"
	export GNX_PROC_ROOT="${TEST_TEMP_DIR}/proc"
	export GNX_LSOF_BIN="${TEST_TEMP_DIR}/lsof"
	set_lsof 1 ""
}

teardown() { teardown_temp_dir; }

set_lsof() { # exit code, output
	printf '#!/usr/bin/env bash\nprintf "%%s" "%s"\nexit %s\n' "$2" "$1" >"$GNX_LSOF_BIN"
	chmod +x "$GNX_LSOF_BIN"
}

fake_proc() { # pid name ppid cwd argv...
	local pid="$1" name="$2" ppid="$3" cwd="$4"
	shift 4
	mkdir -p "${GNX_PROC_ROOT}/${pid}"
	printf 'Name:\t%s\nPPid:\t%s\n' "$name" "$ppid" >"${GNX_PROC_ROOT}/${pid}/status"
	printf '%s\0' "$@" >"${GNX_PROC_ROOT}/${pid}/cmdline"
	ln -s "$cwd" "${GNX_PROC_ROOT}/${pid}/cwd"
}

run_inspect() {
	run bash -c "source '$LIB'; gitnexus_index_inspect '$REPO'; echo STATE=\$GNX_INDEX_STATE; printf '%s\n' \"\${GNX_INDEX_REASONS[@]}\"; gitnexus_index_in_use '$REPO'; echo RC=\$?"
}

@test "unrelated idle MCP in other cwd does not block" {
	fake_proc 900 node 1 "$OTHER" node /x/gitnexus mcp
	fake_proc 901 node 1 "$REPO" node /x/gitnexus mcp --secret=TOPSECRET
	run_inspect
	[ "$status" -eq 0 ]
	[[ "$output" == *"STATE=free"* ]]
	[[ "$output" == *"RC=1"* ]]
	[[ "$output" != *TOPSECRET* ]]
}

@test "exact lsof holder blocks and infers agent parent without argv" {
	fake_proc 50 codex 1 "$OTHER" codex
	fake_proc 900 node 50 "$OTHER" node /x/gitnexus mcp --token=TOPSECRET
	set_lsof 0 "p900"
	run_inspect
	[[ "$output" == *"STATE=busy"* ]]
	[[ "$output" == *"index holder pid=900"* ]]
	[[ "$output" == *"agent-parent=codex (inferred)"* ]]
	[[ "$output" == *"RC=0"* ]]
	[[ "$output" != *TOPSECRET* ]]
}

@test "analyze for this repo blocks, analyze for another repo does not" {
	fake_proc 910 node 1 "$OTHER" node /x/gitnexus analyze "$REPO"
	run_inspect
	[[ "$output" == *"STATE=busy"* ]]
	rm -rf "${GNX_PROC_ROOT:?}"/*
	fake_proc 911 node 1 "$OTHER" node /x/gitnexus analyze .
	run_inspect
	[[ "$output" == *"STATE=free"* ]]
}

@test "analyze with unreadable cwd is unknown and fails closed" {
	mkdir -p "${GNX_PROC_ROOT}/920"
	printf 'Name:\tnode\nPPid:\t1\n' >"${GNX_PROC_ROOT}/920/status"
	printf '%s\0' node /x/gitnexus analyze >"${GNX_PROC_ROOT}/920/cmdline"
	run_inspect
	[[ "$output" == *"STATE=unknown"* ]]
	[[ "$output" == *"RC=0"* ]]
}

@test "lsof unavailable or failing fails closed" {
	GNX_LSOF_BIN="${TEST_TEMP_DIR}/missing" run_inspect
	[[ "$output" == *"STATE=unknown"* ]]
	set_lsof 2 ""
	run_inspect
	[[ "$output" == *"STATE=unknown"* ]]
	[[ "$output" == *"RC=0"* ]]
}

@test "sidecar holder is passed to lsof" {
	: >"$REPO/.gitnexus/lbug.wal"
	printf '#!/usr/bin/env bash\ncase "$*" in *lbug.wal*) printf "p77"; exit 0;; esac\nexit 1\n' >"$GNX_LSOF_BIN"
	run_inspect
	[[ "$output" == *"STATE=busy"* ]]
}

@test "no index file and no writers is free without lsof" {
	rm "$REPO/.gitnexus/lbug"
	GNX_LSOF_BIN="${TEST_TEMP_DIR}/missing" run_inspect
	[[ "$output" == *"STATE=free"* ]]
}

@test "node origin: managed nix store, other nix store, IDE path" {
	local store="${TEST_TEMP_DIR}/nix/store"
	mkdir -p "$store"
	run bash -c "source '$NODE_LIB'
		mkdir -p /tmp/gnxn.\$\$/bin && ln -sf /bin/true /tmp/gnxn.\$\$/bin/x
		node_runtime_origin_label /home/u/.cursor-server/bin/node /nonexistent
		echo
		node_runtime_origin_label /usr/local/bin/node /nonexistent
		rm -rf /tmp/gnxn.\$\$"
	[[ "$output" == *cursor-server* ]]
	[[ "$output" == *unknown-shadowing* ]]
}

@test "node origin classifies real /nix/store executables" {
	[[ -x "$(readlink -f "$(command -v node 2>/dev/null)" 2>/dev/null)" && "$(readlink -f "$(command -v node)")" == /nix/store/* ]] || skip "no nix node"
	local real
	real="$(readlink -f "$(command -v node)")"
	run bash -c "source '$NODE_LIB'; node_runtime_origin_label '$real' '$real'; echo; node_runtime_origin_label '$real' /usr/bin/true"
	[[ "${lines[0]}" == nix-managed ]]
	[[ "${lines[1]}" == nix-store ]]
}

@test "node pinned major is distinct from minimum" {
	run bash -c "source '$NODE_LIB'; node_runtime_min_major; node_runtime_pinned_major"
	[[ "${lines[0]}" == 22 && "${lines[1]}" == 24 ]]
}

@test "lsof diagnostic on exit 1 is unknown rather than no holder" {
	printf '#!/usr/bin/env bash\nprintf "permission denied\\n" >&2\nexit 1\n' >"$GNX_LSOF_BIN"
	run_inspect
	[[ "$output" == *"STATE=unknown"* ]]
}
@test "unknown writer option cannot be interpreted as a repository" {
	fake_proc 910 node 1 "$OTHER" node /x/gitnexus analyze --branch feature "$REPO"
	run_inspect
	[[ "$output" == *"STATE=unknown"* ]]
}
