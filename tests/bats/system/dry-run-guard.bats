#!/usr/bin/env bats

setup() {
	DOTFILES_DIR="$(cd "$BATS_TEST_DIRNAME/../../.." && pwd)"
	INSTALL_PKGS="$DOTFILES_DIR/scripts/install-system-packages.sh"
}

@test "unsupported Make dry-run spelling fails before mutation" {
	run env -i HOME="$HOME" PATH="/usr/bin:/bin" make -C "$DOTFILES_DIR" -n install-apt DRY-RUN=1
	[[ "$status" -ne 0 ]]
	[[ "$output" == *"Unsupported variable name"* ]]
	[[ "$output" == *"DRY_RUN=1"* ]]
	[[ "$output" != *"apt-get install"* ]]
}

@test "canonical Make dry run reaches host package preview" {
	run env -i HOME="$HOME" PATH="/usr/bin:/bin" make -C "$DOTFILES_DIR" -n install-apt DRY_RUN=1
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"--dry-run"* ]]
}

@test "system package installer protects unsupported environment spelling" {
	run env "DRY-RUN=1" bash "$INSTALL_PKGS"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"forcing --dry-run"* ]] || [[ "$output" == *"unsupported env variant"* ]]
	[[ "$output" == *"Dry run:"* ]]
}
