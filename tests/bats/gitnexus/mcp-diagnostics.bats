#!/usr/bin/env bats
# GitNexus MCP diagnostics: status, dedupe suggestions, pending refresh recovery.

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	DIAG_LIB="${DOTFILES_DIR}/scripts/lib/gitnexus_mcp_diagnostics.sh"
	STATUS_SCRIPT="${DOTFILES_DIR}/scripts/gnx-mcp-status.sh"
	DEDUPE_SCRIPT="${DOTFILES_DIR}/scripts/gnx-mcp-dedupe.sh"
	REFRESH_SCRIPT="${DOTFILES_DIR}/scripts/gnx-refresh-pending.sh"
	setup_temp_dir
}

teardown() {
	teardown_temp_dir
}

init_git_repo() {
	local repo="$1"
	mkdir -p "$repo"
	git -C "$repo" init -q
	git -C "$repo" config user.email "test@example.com"
	git -C "$repo" config user.name "Test User"
	echo "fixture" >"$repo/README.md"
	git -C "$repo" add README.md
	git -C "$repo" commit -q -m "init"
}

bats_require_minimum_version 1.5.0

# gnx-mcp-status.sh / gnx-mcp-dedupe.sh are thin DevXKit delegators since the
# v1.0.75 cutover: their process-listing behavior is owned and tested upstream
# by DevXKit v0.9.15, and the delegation contract itself is covered by
# tests/python/test_devxkit_delegators.py. Only the script-level invariants that
# stay Dotfiles-owned are asserted here.

@test "gnx-mcp-status script exists and is executable" {
	[[ -f "${STATUS_SCRIPT}" ]]
	[[ -x "${STATUS_SCRIPT}" ]]
}

@test "gnx-mcp-dedupe script does not invoke kill command" {
	run grep -E '(^|[^#].*)\bkill[[:space:]]' "${DEDUPE_SCRIPT}"
	[[ "${status}" -eq 1 ]]
}

@test "gnx-mcp delegator scripts fail closed without a pinned DevXKit CLI" {
	local repo="${TEST_TEMP_DIR}/delegator-repo"
	local fake_home="${TEST_TEMP_DIR}/home-delegator"
	init_git_repo "$repo"
	mkdir -p "${fake_home}"

	for script in "${STATUS_SCRIPT}" "${DEDUPE_SCRIPT}"; do
		run env HOME="${fake_home}" PATH="/usr/bin:/bin" \
			bash -c "cd '${repo}' && bash '${script}'"
		[[ "${status}" -eq 1 ]]
		[[ "${output}" == *"DevXKit CLI not found on PATH"* ]]
		[[ "${output}" == *"; refusing (cutover 0.9.15"* ]]
	done
}

@test "gnx-refresh-pending reports no pending when marker absent" {
	local repo="${TEST_TEMP_DIR}/no-pending"
	init_git_repo "$repo"

	run env DOTFILES_DIR="${DOTFILES_DIR}" bash -c "cd '${repo}' && bash '${REFRESH_SCRIPT}'"
	[[ "${status}" -eq 0 ]]
	[[ "${output}" == *"No pending GitNexus refresh."* ]]
}

@test "gitnexus_write_refresh_pending writes under real git dir for normal checkout" {
	local repo="${TEST_TEMP_DIR}/pending-normal"
	local git_dir marker
	init_git_repo "$repo"
	git_dir="$(git -C "$repo" rev-parse --absolute-git-dir)"
	[[ -d "$git_dir" ]]

	run env DOTFILES_DIR="${DOTFILES_DIR}" bash -c "
		source '${DIAG_LIB}'
		gitnexus_write_refresh_pending 'lock-active' 'abc1234' '${repo}'
	"
	[[ "${status}" -eq 0 ]]
	marker="${git_dir}/gitnexus-refresh-pending"
	[[ -f "$marker" ]]
	grep -q '^reason=lock-active$' "$marker"
	grep -q '^commit=abc1234$' "$marker"
}

@test "gitnexus_write_refresh_pending writes under worktree git dir when .git is a pointer file" {
	local main="${TEST_TEMP_DIR}/pending-main"
	local worktree="${TEST_TEMP_DIR}/pending-worktree"
	local git_dir marker
	init_git_repo "$main"
	git -C "$main" worktree add -q "$worktree" HEAD
	[[ -f "$worktree/.git" ]]
	git_dir="$(git -C "$worktree" rev-parse --absolute-git-dir)"
	[[ -d "$git_dir" ]]

	run env DOTFILES_DIR="${DOTFILES_DIR}" bash -c "
		source '${DIAG_LIB}'
		gitnexus_write_refresh_pending 'timeout' 'def5678' '${worktree}'
	"
	[[ "${status}" -eq 0 ]]
	marker="${git_dir}/gitnexus-refresh-pending"
	[[ -f "$marker" ]]
	grep -q '^reason=timeout$' "$marker"
	# Pointer-file .git must not be treated as a directory for the marker path.
	[[ ! -e "${worktree}/.git/gitnexus-refresh-pending" ]]
}

@test "gnx-refresh-pending clears marker when analyze mock succeeds" {
	local repo="${TEST_TEMP_DIR}/refresh-ok"
	local runtime_stub="${TEST_TEMP_DIR}/runtime-ok.sh"
	init_git_repo "$repo"
	mkdir -p "$repo/scripts/lib"
	cp "${DIAG_LIB}" "$repo/scripts/lib/"
	cat >"$runtime_stub" <<EOF
# shellcheck shell=bash
source "${repo}/scripts/lib/gitnexus_mcp_diagnostics.sh"
gitnexus_mcp_processes_active() { return 1; }
gitnexus_analyze_here() { return 0; }
EOF
	cat >"$repo/scripts/gnx-refresh-pending.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
source "${runtime_stub}"
gitnexus_refresh_pending_run "\$(git rev-parse --show-toplevel)" gitnexus_analyze_here
EOF
	chmod +x "$repo/scripts/gnx-refresh-pending.sh"
	cat >"$repo/.git/gitnexus-refresh-pending" <<EOF
timestamp=2026-01-01T00:00:00Z
reason=lock-active
command=gnx-analyze-here --skip-agents-md
commit=deadbeef
EOF

	run bash -c "cd '${repo}' && bash '${repo}/scripts/gnx-refresh-pending.sh'"
	[[ "${status}" -eq 0 ]]
	[[ "${output}" == *"No GitNexus MCP processes found."* ]]
	[[ "${output}" == *"Trying pending refresh"* ]]
	[[ "${output}" == *"Pending marker cleared."* ]]
	[[ ! -f "$repo/.git/gitnexus-refresh-pending" ]]
}

@test "gnx-refresh-pending tries analyze when index_in_use but no MCP processes" {
	local repo="${TEST_TEMP_DIR}/refresh-stale-lock"
	local runtime_stub="${TEST_TEMP_DIR}/runtime-stale.sh"
	init_git_repo "$repo"
	mkdir -p "$repo/.gitnexus"
	echo "stale-lock" >"$repo/.gitnexus/lbug"
	mkdir -p "$repo/scripts/lib"
	cp "${DIAG_LIB}" "$repo/scripts/lib/"
	cat >"$runtime_stub" <<EOF
# shellcheck shell=bash
source "${repo}/scripts/lib/gitnexus_mcp_diagnostics.sh"
gitnexus_index_in_use() { return 0; }
gitnexus_mcp_processes_active() { return 1; }
gitnexus_analyze_here() { return 0; }
EOF
	cat >"$repo/scripts/gnx-refresh-pending.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
source "${runtime_stub}"
gitnexus_refresh_pending_run "\$(git rev-parse --show-toplevel)" gitnexus_analyze_here
EOF
	chmod +x "$repo/scripts/gnx-refresh-pending.sh"
	cat >"$repo/.git/gitnexus-refresh-pending" <<EOF
timestamp=2026-01-01T00:00:00Z
reason=lock-active
command=gnx-analyze-here --skip-agents-md
commit=deadbeef
EOF

	run bash -c "cd '${repo}' && bash '${repo}/scripts/gnx-refresh-pending.sh'"
	[[ "${status}" -eq 0 ]]
	[[ "${output}" == *"Trying pending refresh"* ]]
	[[ "${output}" == *"Pending marker cleared."* ]]
	[[ -f "$repo/.gitnexus/lbug" ]]
}

@test "gnx-refresh-pending keeps marker when MCP processes are active" {
	local repo="${TEST_TEMP_DIR}/refresh-lock"
	local runtime_stub="${TEST_TEMP_DIR}/runtime-lock.sh"
	init_git_repo "$repo"
	mkdir -p "$repo/scripts/lib"
	cp "${DIAG_LIB}" "$repo/scripts/lib/"
	cat >"$runtime_stub" <<EOF
# shellcheck shell=bash
source "${repo}/scripts/lib/gitnexus_mcp_diagnostics.sh"
gitnexus_mcp_processes_active() { return 0; }
gitnexus_analyze_here() { return 0; }
EOF
	cat >"$repo/scripts/gnx-refresh-pending.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
source "${runtime_stub}"
gitnexus_refresh_pending_run "\$(git rev-parse --show-toplevel)" gitnexus_analyze_here
EOF
	chmod +x "$repo/scripts/gnx-refresh-pending.sh"
	cat >"$repo/.git/gitnexus-refresh-pending" <<EOF
timestamp=2026-01-01T00:00:00Z
reason=lock-active
command=gnx-analyze-here --skip-agents-md
commit=deadbeef
EOF

	run bash -c "cd '${repo}' && bash '${repo}/scripts/gnx-refresh-pending.sh'"
	[[ "${status}" -eq 1 ]]
	[[ "${output}" == *"keeping pending marker"* ]]
	[[ "${output}" == *"scripts/gnx-mcp-status.sh"* ]]
	[[ "${output}" != *"Trying pending refresh"* ]]
	[[ -f "$repo/.git/gitnexus-refresh-pending" ]]
}

@test "gnx-refresh-pending keeps marker when analyze mock fails" {
	local repo="${TEST_TEMP_DIR}/refresh-fail"
	local runtime_stub="${TEST_TEMP_DIR}/runtime-fail.sh"
	init_git_repo "$repo"
	mkdir -p "$repo/scripts/lib"
	cp "${DIAG_LIB}" "$repo/scripts/lib/"
	cat >"$runtime_stub" <<EOF
# shellcheck shell=bash
source "${repo}/scripts/lib/gitnexus_mcp_diagnostics.sh"
gitnexus_mcp_processes_active() { return 1; }
gitnexus_analyze_here() { return 3; }
EOF
	cat >"$repo/scripts/gnx-refresh-pending.sh" <<EOF
#!/usr/bin/env bash
set -u
source "${runtime_stub}"
gitnexus_refresh_pending_run "\$(git rev-parse --show-toplevel)" gitnexus_analyze_here
EOF
	chmod +x "$repo/scripts/gnx-refresh-pending.sh"
	cat >"$repo/.git/gitnexus-refresh-pending" <<EOF
timestamp=2026-01-01T00:00:00Z
reason=lock-active
command=gnx-analyze-here --skip-agents-md
commit=deadbeef
EOF

	run bash -c "cd '${repo}' && bash '${repo}/scripts/gnx-refresh-pending.sh'"
	[[ "${status}" -eq 3 ]]
	[[ "${output}" == *"pending marker kept"* || "${stderr}" == *"pending marker kept"* ]]
	[[ -f "$repo/.git/gitnexus-refresh-pending" ]]
}

@test "diagnostics lib does not delete lbug lock files" {
	run grep -E 'rm .*\.gitnexus/lbug|rm .*lbug' "${DIAG_LIB}"
	[[ "${status}" -eq 1 ]]
}

@test "post-commit hook does not invoke kill" {
	run grep -E '(^|[^#].*)\bkill\b' "${DOTFILES_DIR}/scripts/hooks/post-commit-gitnexus.sh"
	[[ "${status}" -eq 1 ]]
}
