#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	RUNTIME="$DOTFILES_DIR/scripts/update/lib/node_runtime.sh"
	setup_temp_dir
}

write_node() {
	local path="$1" version="$2"
	mkdir -p "$(dirname "$path")"
	printf '#!/usr/bin/env bash\necho %q\n' "$version" >"$path"
	chmod +x "$path"
}

@test "version contract requires Node 22 or newer" {
	run bash -c "source '$RUNTIME'; node_runtime_version_satisfies v22.0.0"
	[[ "$status" -eq 0 ]]
	run bash -c "source '$RUNTIME'; node_runtime_version_satisfies v20.18.2"
	[[ "$status" -ne 0 ]]
}

@test "probe distinguishes shadowed runtime from managed compatible Node" {
	local shadow="$TEST_TEMP_DIR/.cursor-server/bin/node"
	local managed="$TEST_TEMP_DIR/managed/node"
	write_node "$shadow" v20.18.2
	write_node "$managed" v24.0.0
	run env PATH="$(dirname "$shadow"):/usr/bin:/bin" DOTFILES_MANAGED_NODE_BIN="$managed" \
		bash -c "source '$RUNTIME'; node_runtime_probe; printf '%s|%s|%s\n' \"\$NODE_RUNTIME_EFFECTIVE_OK\" \"\$NODE_RUNTIME_MANAGED_OK\" \"\$NODE_RUNTIME_EFFECTIVE_ORIGIN\""
	[[ "$status" -eq 0 ]]
	[[ "$output" == "0|1|cursor-server" ]]
}

@test "default managed candidate prefers Nix profile node over /usr/bin/node" {
	local fake_home="$TEST_TEMP_DIR/home"
	local profile_node="$fake_home/.nix-profile/bin/node"
	local usr_node="$TEST_TEMP_DIR/usr/bin/node"
	write_node "$profile_node" v24.0.0
	write_node "$usr_node" v20.18.2
	run env -u DOTFILES_MANAGED_NODE_BIN HOME="$fake_home" USER="jesus" \
		PATH="/usr/bin:/bin" \
		bash -c "source '$RUNTIME'; node_runtime_resolve_managed_candidate"
	[[ "$status" -eq 0 ]]
	[[ "$output" == "$profile_node" ]]
}

@test "temporary overlay is explicit and cleanable" {
	local managed="$TEST_TEMP_DIR/managed/node"
	write_node "$managed" v24.0.0
	run bash -c "source '$RUNTIME'; overlay=\$(node_runtime_create_overlay '$TEST_TEMP_DIR' '$managed'); test -L \"\$overlay/node\"; node_runtime_cleanup_overlay \"\$overlay\"; test ! -e \"\$overlay\""
	[[ "$status" -eq 0 ]]
}

@test "controlled PATH preserves the caller path after managed entries" {
	run bash -c "source '$RUNTIME'; node_runtime_controlled_path /overlay /prefix /original"
	[[ "$status" -eq 0 ]]
	[[ "$output" == "/overlay:/prefix/bin:/original" ]]
}
