#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	run make -C "$DOTFILES_DIR" help
	[[ "$status" -eq 0 ]]
}

@test "help identifies the single declarative workstation" {
	[[ "$output" == *"one locked Nix/Home Manager workstation"* ]]
	[[ "$output" == *"OPERATIONS_CHEATSHEET"* ]]
}

@test "help exposes canonical validation" {
	for target in \
		"make workstation-check" \
		"make test-pkc" \
		"make test-bats-ci" \
		"make agent-validate-changed" \
		"make gitnexus-status" \
		"make ai-mcp-governance" \
		"make secrets-check-ci"; do
		[[ "$output" == *"$target"* ]]
	done
}

@test "help exposes version inventory without making it a mutation gate" {
	for target in "make versions" "make versions-outdated" "make versions-diff"; do
		[[ "$output" == *"$target"* ]]
	done
	[[ "$output" != *"make versions-snapshot"* ]]
}

@test "help separates human mutation gates" {
	[[ "$output" == *"Human mutation gates"* ]]
	[[ "$output" == *"make home-build"* ]]
	[[ "$output" == *"./result/activate"* ]]
	[[ "$output" == *"make bootstrap-os"* ]]
	[[ "$output" == *"make update-windows"* ]]
}

@test "help does not advertise retired public surfaces" {
	for retired in "  make update  " "dotfiles-update" "install-mise" "install-chezmoi" "test-commands" "treegen"; do
		[[ "$output" != *"$retired"* ]]
	done
}
