#!/usr/bin/env bats
set -euo pipefail

# Resolve the checkout under test from this file, never from a fixed home path.
REPO_ROOT="$(cd "$(dirname "${BATS_TEST_FILENAME}")/../.." && pwd)"
CLI_SCRIPT="${REPO_ROOT}/scripts/git-set-ai-author.sh"
WRAPPER_SOURCE="${REPO_ROOT}/local/bin/git-ai-wrapper"

GIT_REAL="${GIT_REAL:-/usr/bin/git}"
HUMAN_NAME="Example Contributor"
HUMAN_EMAIL="contributor@example.com"

setup() {
	TEST_DIR=$(mktemp -d)
	export HOME="$TEST_DIR/home"
	export XDG_CONFIG_HOME="$HOME/.config"
	export GIT_CONFIG_NOSYSTEM=1
	export GIT_CONFIG_GLOBAL="$HOME/.gitconfig"
	unset GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL
	mkdir -p "$HOME"
	cd "$TEST_DIR"
	"$GIT_REAL" init
	"$GIT_REAL" config user.name "$HUMAN_NAME"
	"$GIT_REAL" config user.email "$HUMAN_EMAIL"
}

teardown() {
	cd /
	rm -rf "$TEST_DIR"
}

export GIT_REAL

get_author_file() {
	echo ".git/ai-author/current"
}

@test "passthrough: non-commit commands work" {
	export PATH="${REPO_ROOT}/local/bin:$PATH"
	export GIT_REAL=/usr/bin/git

	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	run "$wrapper" status
	[ "$status" -eq 0 ]
}

@test "commit without ai-author file uses configured identity" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit"

	run "$GIT_REAL" log --format="%an|%ae|%cn|%ce" -1
	[ "$status" -eq 0 ]
	[[ "$output" == "${HUMAN_NAME}|${HUMAN_EMAIL}|${HUMAN_NAME}|${HUMAN_EMAIL}" ]]
}

@test "commit with valid ai-author file sets author" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	local author_file
	author_file=$(get_author_file)
	mkdir -p "$(dirname "$author_file")"
	echo "Cursor Agent <cursor-agent@dotfiles.local>" >"$author_file"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit"

	run "$GIT_REAL" log --format="%an|%ae" -1
	[[ "$output" == "Cursor Agent|cursor-agent@dotfiles.local" ]]
}

@test "commit with invalid ai-author file falls back to human identity" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	local author_file
	author_file=$(get_author_file)
	mkdir -p "$(dirname "$author_file")"
	echo "invalid-format-without-email" >"$author_file"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit"

	run "$GIT_REAL" log --format="%an|%ae" -1
	[[ "$output" == "$HUMAN_NAME|$HUMAN_EMAIL" ]]
}

@test "commit with --author=value preserves author" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit" --author="Custom Author <custom@example.com>"

	run "$GIT_REAL" log --format="%an|%ae" -1
	[[ "$output" == "Custom Author|custom@example.com" ]]
}

@test "commit with --author value (space) preserves author" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit" --author "Space Author <space@example.com>"

	run "$GIT_REAL" log --format="%an|%ae" -1
	[[ "$output" == "Space Author|space@example.com" ]]
}

@test "git-set-ai-author works when invoked via symlink (materialized path)" {
	ln -sf "$CLI_SCRIPT" "$TEST_DIR/bin-git-set-ai-author"
	run "$TEST_DIR/bin-git-set-ai-author" cursor
	[ "$status" -eq 0 ]
	local author_file
	author_file=$(get_author_file)
	run cat "$author_file"
	[[ "$output" == "Cursor Agent <cursor-agent@dotfiles.local>" ]]
}

@test "git-set-ai-author cursor sets correct identity" {
	run "$CLI_SCRIPT" cursor
	[ "$status" -eq 0 ]

	local author_file
	author_file=$(get_author_file)
	run cat "$author_file"
	[[ "$output" == "Cursor Agent <cursor-agent@dotfiles.local>" ]]
}

@test "git-set-ai-author human clears identity" {
	"$CLI_SCRIPT" cursor

	run "$CLI_SCRIPT" human
	[ "$status" -eq 0 ]

	local author_file
	author_file=$(get_author_file)
	[ ! -f "$author_file" ]
}

@test "git-set-ai-author status shows current state" {
	run "$CLI_SCRIPT" status
	[ "$status" -eq 0 ]
	[[ "$output" == *"No AI author set"* ]]

	"$CLI_SCRIPT" cursor

	run "$CLI_SCRIPT" status
	[ "$status" -eq 0 ]
	[[ "$output" == *"Cursor Agent"* ]]
}

@test "git-set-ai-author unknown agent fails" {
	run "$CLI_SCRIPT" not-an-agent
	[ "$status" -ne 0 ]
	[[ "$output" == *"Unknown agent"* ]]
}

@test "git-set-ai-author list shows all agents" {
	run "$CLI_SCRIPT" list
	[ "$status" -eq 0 ]
	[[ "$output" == *"cursor"* ]]
	[[ "$output" == *"codex"* ]]
	[[ "$output" == *"opencode"* ]]
	[[ "$output" == *"cursor-agent@dotfiles.local"* ]]
	[[ "$output" == *"codex-agent@dotfiles.local"* ]]
	[[ "$output" == *"opencode-agent@dotfiles.local"* ]]
}

@test "committer is always set to human identity" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	local author_file
	author_file=$(get_author_file)
	mkdir -p "$(dirname "$author_file")"
	echo "Cursor Agent <cursor-agent@dotfiles.local>" >"$author_file"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit"

	run "$GIT_REAL" log --format="%cn|%ce" -1
	[[ "$output" == "$HUMAN_NAME|$HUMAN_EMAIL" ]]
}

@test "commit strips human --author so AI file still applies (Cursor Source Control)" {
	local wrapper="$TEST_DIR/git-wrapper"
	cp "$WRAPPER_SOURCE" "$wrapper"
	chmod +x "$wrapper"

	local author_file
	author_file=$(get_author_file)
	mkdir -p "$(dirname "$author_file")"
	echo "OpenCode Agent <opencode-agent@dotfiles.local>" >"$author_file"

	echo "test content" >file.txt
	"$GIT_REAL" add file.txt

	GIT_AUTHOR_NAME="" GIT_AUTHOR_EMAIL="" \
		GIT_COMMITTER_NAME="" GIT_COMMITTER_EMAIL="" \
		"$wrapper" commit -m "Test commit" --author "${HUMAN_NAME} <${HUMAN_EMAIL}>"

	run "$GIT_REAL" log --format="%an|%ae|%cn|%ce" -1
	[[ "$output" == "OpenCode Agent|opencode-agent@dotfiles.local|${HUMAN_NAME}|${HUMAN_EMAIL}" ]]
}

@test "local include supplies human identity and repository config wins" {
	"$GIT_REAL" config --local --unset user.name
	"$GIT_REAL" config --local --unset user.email
	cp "$REPO_ROOT/config/home/gitconfig" "$HOME/.gitconfig"
	"$GIT_REAL" config --file "$HOME/.gitconfig.local" user.name "$HUMAN_NAME"
	"$GIT_REAL" config --file "$HOME/.gitconfig.local" user.email "$HUMAN_EMAIL"
	"$WRAPPER_SOURCE" -c commit.gpgsign=false commit --allow-empty -m included
	run "$GIT_REAL" log -1 --format="%an|%ae|%cn|%ce"
	[ "$output" = "$HUMAN_NAME|$HUMAN_EMAIL|$HUMAN_NAME|$HUMAN_EMAIL" ]

	"$GIT_REAL" config --local user.name "Repository Contributor"
	"$GIT_REAL" config --local user.email "repository@example.org"
	"$WRAPPER_SOURCE" -c commit.gpgsign=false commit --allow-empty -m local
	run "$GIT_REAL" log -1 --format="%an|%ae|%cn|%ce"
	[ "$output" = "Repository Contributor|repository@example.org|Repository Contributor|repository@example.org" ]
}

@test "Git command context controls human identity and AI state" {
	"$CLI_SCRIPT" codex
	cd "$HOME"
	"$WRAPPER_SOURCE" -C "$TEST_DIR" -c user.name="Command Contributor" -c user.email="command@example.org" commit --allow-empty -m context
	run "$GIT_REAL" -C "$TEST_DIR" log -1 --format="%an|%ae|%cn|%ce"
	[ "$output" = "Codex Agent|codex-agent@dotfiles.local|Command Contributor|command@example.org" ]
}

@test "missing or blank human config fails closed even with AI or explicit author" {
	local key value mode
	for key in user.name user.email; do
		for value in missing blank; do
			"$GIT_REAL" config --local user.name "$HUMAN_NAME"
			"$GIT_REAL" config --local user.email "$HUMAN_EMAIL"
			if [[ "$value" == missing ]]; then
				"$GIT_REAL" config --local --unset "$key"
			else
				"$GIT_REAL" config --local "$key" "   "
			fi
			for mode in human ai explicit; do
				"$CLI_SCRIPT" "$([[ "$mode" == ai ]] && echo cursor || echo human)"
				local -a args=(commit --allow-empty -m absent)
				if [[ "$mode" == explicit ]]; then
					args+=(--author="Custom Author <custom@example.com>")
				fi
				run env GIT_AUTHOR_NAME="Environment User" GIT_AUTHOR_EMAIL="env@example.com" GIT_COMMITTER_NAME="Environment User" GIT_COMMITTER_EMAIL="env@example.com" "$WRAPPER_SOURCE" "${args[@]}"
				[ "$status" -ne 0 ]
				[[ "$output" == *"configure user.name and user.email"* ]]
			done
		done
	done
	run "$GIT_REAL" rev-parse --verify HEAD
	[ "$status" -ne 0 ]
}

@test "equals human author applies AI and explicit author overrides AI" {
	"$CLI_SCRIPT" cursor
	"$WRAPPER_SOURCE" commit --allow-empty -m duplicate --author="${HUMAN_NAME} <${HUMAN_EMAIL}>"
	run "$GIT_REAL" log -1 --format="%an|%ae|%cn|%ce"
	[ "$output" = "Cursor Agent|cursor-agent@dotfiles.local|$HUMAN_NAME|$HUMAN_EMAIL" ]
	"$WRAPPER_SOURCE" commit --allow-empty -m explicit --author="Custom Author <custom@example.com>"
	run "$GIT_REAL" log -1 --format="%an|%ae|%cn|%ce"
	[ "$output" = "Custom Author|custom@example.com|$HUMAN_NAME|$HUMAN_EMAIL" ]
}
