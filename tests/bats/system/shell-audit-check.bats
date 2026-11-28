#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	SCRIPT="$DOTFILES_DIR/scripts/shell-audit-check.sh"
	setup_temp_dir
}

teardown() {
	teardown_temp_dir
}

@test "shell audit is executable and syntactically valid" {
	[[ -x "$SCRIPT" ]]
	run bash -n "$SCRIPT"
	[[ "$status" -eq 0 ]]
}

@test "shell audit passes on a clean tracked shell fixture" {
	command -v shellcheck >/dev/null 2>&1 || skip "shellcheck unavailable"
	command -v shfmt >/dev/null 2>&1 || skip "shfmt unavailable"
	command -v zsh >/dev/null 2>&1 || skip "zsh unavailable"

	local fixture
	fixture="${TEST_TEMP_DIR}/shell-audit-fixture"
	mkdir -p "$fixture/bin" "$fixture/scripts" "$fixture/zsh" "$fixture/tests/bats"
	cp "$SCRIPT" "$fixture/scripts/shell-audit-check.sh"
	cat >"$fixture/bin/hello" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'ok\n'
EOF
	chmod +x "$fixture/bin/hello"
	cat >"$fixture/scripts/hello.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'ok\n'
EOF
	cat >"$fixture/zsh/10-hello.zsh" <<'EOF'
#!/usr/bin/env zsh
:
EOF
	git -C "$fixture" init -q
	git -C "$fixture" config user.email "test@example.com"
	git -C "$fixture" config user.name "Test"
	git -C "$fixture" add bin/hello scripts/hello.sh scripts/shell-audit-check.sh zsh/10-hello.zsh
	git -C "$fixture" commit -qm "fixture"

	run env DOTFILES_DIR="$fixture" bash "$fixture/scripts/shell-audit-check.sh"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"Shell audit completed"* ]]
}

@test "shell audit remains callable from Make" {
	run make -C "$DOTFILES_DIR" -n shell-audit-check
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"shell-audit-check.sh"* ]]
}
