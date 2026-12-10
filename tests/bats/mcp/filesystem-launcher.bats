#!/usr/bin/env bats
# Tests for mcp-filesystem-launcher

load '../helpers/common'

setup() {
	setup_temp_dir

	DOTFILES_DIR="$(get_dotfiles_dir)"
	LAUNCHER="$DOTFILES_DIR/bin/mcp-filesystem-launcher"

	# Create mock directories for testing
	MOCK_ROOT="$TEST_TEMP_DIR/mock_root"
	mkdir -p "$MOCK_ROOT/allowed_dir"
	mkdir -p "$MOCK_ROOT/allowed_subdir/deep/nested"

	# Mock npx under a fake HOME profile bin so launcher PATH hardening prefers it.
	FAKE_HOME="$TEST_TEMP_DIR/home"
	MOCK_PROFILE_BIN="$FAKE_HOME/.nix-profile/bin"
	mkdir -p "$MOCK_PROFILE_BIN"
	MOCK_NPX="$MOCK_PROFILE_BIN/npx"
	cat >"$MOCK_NPX" <<'MOCK_EOF'
#!/usr/bin/env bash
if [[ -n "${MOCK_NPX_ARGS_FILE:-}" ]]; then
	printf '%s\n' "$@" >"$MOCK_NPX_ARGS_FILE"
fi
exit 0
MOCK_EOF
	chmod +x "$MOCK_NPX"
}

teardown() {
	teardown_temp_dir
}

# Helper: run launcher with mock npx via Home Manager profile path
run_with_mock_npx() {
	HOME="$FAKE_HOME" PATH="/usr/bin:/bin" bash "$LAUNCHER" "$@" 2>&1
}

bats_require_minimum_version 1.5.0

@test "launcher script exists and is executable" {
	[[ -f "$LAUNCHER" ]]
	[[ -x "$LAUNCHER" ]]
}

@test "help flag -h shows usage" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	run bash "$LAUNCHER" -h
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"MCP Filesystem Launcher"* ]]
	[[ "$output" == *"Allowed roots"* ]]
}

@test "help flag --help shows usage" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	run bash "$LAUNCHER" --help
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"MCP Filesystem Launcher"* ]]
}

@test "default roots use HOME/workstationkit even when published under .local/bin" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	fake_home="$TEST_TEMP_DIR/publish-home"
	publish_dir="$fake_home/.local/bin"
	mkdir -p "$publish_dir"
	cp "$LAUNCHER" "$publish_dir/mcp-filesystem-launcher"
	chmod +x "$publish_dir/mcp-filesystem-launcher"

	run env -u MCP_DOTFILES_ROOT -u MCP_WORKSTATIONKIT_ROOT -u WORKSTATIONKIT_ROOT HOME="$fake_home" bash "$publish_dir/mcp-filesystem-launcher" --help
	[[ "$status" -eq 0 ]]
	printf '%s\n' "$output" | grep -Fxq "  - ${fake_home}/workstationkit"
	if printf '%s\n' "$output" | grep -Fxq "  - ${fake_home}/.local"; then
		return 1
	fi
	printf '%s\n' "$output" | grep -Fxq "  - ${fake_home}/proyectos"
	printf '%s\n' "$output" | grep -Fxq "  - ${fake_home}/.config"
}

@test "legacy ~/dotfiles root is used before the checkout move; canonical wins after" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	fake_home="$TEST_TEMP_DIR/legacy-home"
	mkdir -p "$fake_home/dotfiles"
	run env -u MCP_DOTFILES_ROOT -u MCP_WORKSTATIONKIT_ROOT -u WORKSTATIONKIT_ROOT HOME="$fake_home" bash "$LAUNCHER" --help
	printf '%s\n' "$output" | grep -Fxq "  - ${fake_home}/dotfiles"
	mkdir -p "$fake_home/workstationkit"
	run env -u MCP_DOTFILES_ROOT -u MCP_WORKSTATIONKIT_ROOT -u WORKSTATIONKIT_ROOT HOME="$fake_home" bash "$LAUNCHER" --help
	printf '%s\n' "$output" | grep -Fxq "  - ${fake_home}/workstationkit"
	run env MCP_DOTFILES_ROOT=/legacy/root MCP_WORKSTATIONKIT_ROOT=/canonical/root HOME="$fake_home" bash "$LAUNCHER" --help
	printf '%s\n' "$output" | grep -Fxq "  - /canonical/root"
	printf '%s\n' "$output" | grep -Fxq "  - /legacy/root" && return 1 || true
}

@test "help message lists all allowed roots" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	run env -u MCP_DOTFILES_ROOT -u MCP_WORKSTATIONKIT_ROOT -u WORKSTATIONKIT_ROOT bash "$LAUNCHER" --help
	[[ "$status" -eq 0 ]]
	printf '%s\n' "$output" | grep -Eqx "  - ${HOME}/(workstationkit|dotfiles)"
	printf '%s\n' "$output" | grep -Fxq "  - ${HOME}/proyectos"
	printf '%s\n' "$output" | grep -Fxq "  - ${HOME}/.config"
	printf '%s\n' "$output" | grep -Fxq "  - /mnt/c/Users/jesus/Documents/vault_trabajo"
}

@test "script handles non-resolvable paths with warning" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	# Uses mock npx to avoid blocking
	run run_with_mock_npx /nonexistent/path
	[[ "$output" == *"WARNING"* ]]
}

@test "duplicate allowed path with spaces and regex metacharacters is passed once" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	special_dir="$MOCK_ROOT/allowed dir/[literal].plus+star*"
	mkdir -p "$special_dir"
	args_file="$TEST_TEMP_DIR/npx-args.txt"

	run env \
		HOME="$FAKE_HOME" \
		MCP_DOTFILES_ROOT="$MOCK_ROOT" \
		MOCK_NPX_ARGS_FILE="$args_file" \
		PATH="/usr/bin:/bin" \
		bash "$LAUNCHER" "$special_dir" "$special_dir"

	[[ "$status" -eq 0 ]]
	[[ -f "$args_file" ]]
	[[ "$(grep -Fx -- "$special_dir" "$args_file" | wc -l)" -eq 1 ]]
}

@test "whitelist rejects paths outside allowed roots" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	outside="$TEST_TEMP_DIR/outside-root"
	mkdir -p "$outside"
	args_file="$TEST_TEMP_DIR/npx-args-outside.txt"

	run env \
		HOME="$FAKE_HOME" \
		MCP_DOTFILES_ROOT="$MOCK_ROOT" \
		MOCK_NPX_ARGS_FILE="$args_file" \
		PATH="/usr/bin:/bin" \
		bash "$LAUNCHER" "$outside"

	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WARNING"* ]]
	[[ "$output" == *"not within allowed roots"* ]]
	! grep -Fxq -- "$outside" "$args_file"
}

@test "profile-owned npx is preferred under a minimal client PATH" {
	[[ -x "$LAUNCHER" ]] || skip "Launcher not executable"

	args_file="$TEST_TEMP_DIR/npx-args-profile.txt"
	run env \
		HOME="$FAKE_HOME" \
		MCP_DOTFILES_ROOT="$MOCK_ROOT" \
		MOCK_NPX_ARGS_FILE="$args_file" \
		PATH="/usr/bin:/bin" \
		bash "$LAUNCHER"

	[[ "$status" -eq 0 ]]
	[[ -f "$args_file" ]]
	grep -Fxq -- '@modelcontextprotocol/server-filesystem' "$args_file"
}
