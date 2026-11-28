#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	MANIFEST="$DOTFILES_DIR/ai/assets/mcps/MANIFEST.yaml"
}

@test "manifest fetch entry uses uvx runtime" {
	run python3 - "$MANIFEST" <<'PY'
import sys
import yaml

manifest = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
fetch = next(entry for entry in manifest["mcps"] if entry["id"] == "fetch")
assert fetch["runtime"] == "uvx"
PY
	[[ "$status" -eq 0 ]]
}

@test "manifest reserved profiles remain non-active placeholders" {
	run python3 - "$MANIFEST" <<'PY'
import sys
import yaml

manifest = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
for profile in ("project-local",):
    assert manifest["profiles"][profile]["status"] == "reserved"
PY
	[[ "$status" -eq 0 ]]
}

@test "productive generated clients are static Home Manager sources" {
	[[ -f "$DOTFILES_DIR/config/home/cursor-mcp.json" ]]
	[[ -f "$DOTFILES_DIR/config/home/codex-config.toml" ]]
	[[ -f "$DOTFILES_DIR/config/home/opencode.json" ]]
}
