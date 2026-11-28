#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	POST_COMMIT="$DOTFILES_DIR/scripts/hooks/post-commit-gitnexus.sh"
	INSTALLER="$DOTFILES_DIR/scripts/install-git-hooks.sh"
	setup_temp_dir
}

teardown() {
	teardown_temp_dir
}

init_repo() {
	local repo="$1"
	git init -q "$repo"
	git -C "$repo" config user.email "test@example.com"
	git -C "$repo" config user.name "Test User"
	echo initial >"$repo/file.txt"
	git -C "$repo" add file.txt
	git -c core.hooksPath=/dev/null -C "$repo" commit -q -m initial
}

copy_post_commit() {
	local repo="$1"
	mkdir -p "$repo/scripts/hooks" "$repo/scripts/lib"
	cp "$POST_COMMIT" "$repo/scripts/hooks/post-commit-gitnexus.sh"
	cp "$DOTFILES_DIR/scripts/lib/gitnexus_mcp_diagnostics.sh" "$repo/scripts/lib/"
	chmod +x "$repo/scripts/hooks/post-commit-gitnexus.sh"
}

@test "post-commit honors global hook escape" {
	local repo="$TEST_TEMP_DIR/repo"
	init_repo "$repo"
	copy_post_commit "$repo"
	run env DOTFILES_SKIP_HOOKS=1 bash -c "cd '$repo' && '$repo/scripts/hooks/post-commit-gitnexus.sh'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"DOTFILES_SKIP_HOOKS=1"* ]]
}

@test "post-commit honors GitNexus escape" {
	local repo="$TEST_TEMP_DIR/repo"
	init_repo "$repo"
	copy_post_commit "$repo"
	run env DOTFILES_SKIP_GITNEXUS=1 bash -c "cd '$repo' && '$repo/scripts/hooks/post-commit-gitnexus.sh'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"DOTFILES_SKIP_GITNEXUS=1"* ]]
}

@test "post-commit never kills shared GitNexus processes" {
	run grep -E '(^|[^#].*)\bkill\b' "$POST_COMMIT"
	[[ "$status" -eq 1 ]]
}

@test "post-commit always parks refresh even when index is idle" {
	local repo="$TEST_TEMP_DIR/repo"
	local trace="$TEST_TEMP_DIR/trace"
	init_repo "$repo"
	copy_post_commit "$repo"
	cat >"$repo/scripts/lib/gitnexus_runtime.sh" <<'EOF'
gitnexus_index_in_use() { return 1; }
gitnexus_analyze_here() { printf '%s\n' "$*" >"$GNX_TRACE"; }
EOF
	run env GNX_TRACE="$trace" bash -c "cd '$repo' && '$repo/scripts/hooks/post-commit-gitnexus.sh'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"post-commit deferred"* ]]
	[[ ! -f "$trace" ]]
	[[ -f "$repo/.git/gitnexus-refresh-pending" ]]
	grep -q '^reason=manual-refresh-required$' "$repo/.git/gitnexus-refresh-pending"
	[[ "$(sed -n 's/^commit=//p' "$repo/.git/gitnexus-refresh-pending")" == "$(git -C "$repo" rev-parse --short HEAD)" ]]
}

@test "post-commit parks refresh marker in linked worktree git dir" {
	local main="$TEST_TEMP_DIR/main"
	local worktree="$TEST_TEMP_DIR/worktree"
	local git_dir
	init_repo "$main"
	git -C "$main" worktree add -q "$worktree" HEAD
	copy_post_commit "$worktree"
	cat >"$worktree/scripts/lib/gitnexus_runtime.sh" <<'EOF'
gitnexus_index_in_use() { return 1; }
gitnexus_analyze_here() { return 0; }
EOF
	[[ -f "$worktree/.git" ]]
	git_dir="$(git -C "$worktree" rev-parse --absolute-git-dir)"

	run bash -c "cd '$worktree' && '$worktree/scripts/hooks/post-commit-gitnexus.sh'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"post-commit deferred"* ]]
	[[ "$output" == *"marker written"* ]]
	[[ -f "$git_dir/gitnexus-refresh-pending" ]]
	[[ ! -e "$worktree/.git/gitnexus-refresh-pending" ]]
}

@test "post-commit does not claim pending marker written when write fails" {
	local repo="$TEST_TEMP_DIR/repo-unwritable"
	init_repo "$repo"
	copy_post_commit "$repo"
	cat >"$repo/scripts/lib/gitnexus_runtime.sh" <<'EOF'
gitnexus_index_in_use() { return 1; }
gitnexus_analyze_here() { return 0; }
EOF
	chmod a-w "$repo/.git"
	run bash -c "cd '$repo' && '$repo/scripts/hooks/post-commit-gitnexus.sh'"
	chmod u+w "$repo/.git"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"could not be written"* ]]
	[[ "$output" != *"marker written"* ]]
	[[ ! -f "$repo/.git/gitnexus-refresh-pending" ]]
}

@test "installer configures the post-commit hook path and is idempotent" {
	local repo="$TEST_TEMP_DIR/repo"
	init_repo "$repo"
	mkdir -p "$repo/.githooks"
	cp "$DOTFILES_DIR/.githooks/post-commit" "$repo/.githooks/"
	chmod +x "$repo/.githooks/post-commit"
	run bash -c "cd '$repo' && bash '$INSTALLER'"
	[[ "$status" -eq 0 ]]
	[[ "$(git -C "$repo" config --local --get core.hooksPath)" == ".githooks" ]]
	run bash -c "cd '$repo' && bash '$INSTALLER'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"already .githooks"* ]]
}

@test "versioned post-commit entrypoint delegates to GitNexus hook" {
	[[ -x "$DOTFILES_DIR/.githooks/post-commit" ]]
	[[ ! -e "$DOTFILES_DIR/.githooks/pre-commit" ]]
	grep -q 'scripts/hooks/post-commit-gitnexus.sh' "$DOTFILES_DIR/.githooks/post-commit"
}
