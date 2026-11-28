#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	HELPER="$DOTFILES_DIR/scripts/lib/system_deps.py"
}

@test "minimal apt inventory contains bootstrap and sandbox prerequisites only" {
	run python3 "$HELPER" packages \
		--manager apt \
		--inventory "$DOTFILES_DIR/system/packages/common.yaml" \
		--inventory "$DOTFILES_DIR/system/packages/ubuntu.yaml"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"git"* ]]
	[[ "$output" == *"curl"* ]]
	[[ "$output" == *"make"* ]]
	[[ "$output" == *"python3"* ]]
	[[ "$output" == *"bubblewrap"* ]]
	[[ "$output" != *"actionlint"* ]]
	[[ "$output" != *"osv-scanner"* ]]
}

@test "external inventory records only explicit host exceptions" {
	run python3 "$HELPER" list \
		--include-optional \
		--inventory "$DOTFILES_DIR/system/packages/tooling.yaml"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *$'gitnexus\tgitnexus'* ]]
	[[ "$output" == *$'docker\tdocker'* ]]
	[[ "$output" == *$'azure-cli\taz'* ]]
	[[ "$output" != *"mise"* ]]
	[[ "$output" != *"chezmoi"* ]]
}

@test "host installer preview never includes Nix-owned validation tools" {
	run bash "$DOTFILES_DIR/scripts/install-system-packages.sh" --dry-run
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"Dry run:"* ]]
	[[ "$output" != *"actionlint"* ]]
	[[ "$output" != *"shellcheck"* ]]
	[[ "$output" != *"gitleaks"* ]]
}

@test "dependency commands expose help without mutation" {
	run bash "$DOTFILES_DIR/scripts/check-system-deps.sh" --help
	[[ "$status" -eq 0 ]]
	run bash "$DOTFILES_DIR/scripts/show-system-deps-actions.sh" --help
	[[ "$status" -eq 0 ]]
	run bash "$DOTFILES_DIR/scripts/install-system-packages.sh" --help
	[[ "$status" -eq 0 ]]
}
