#!/usr/bin/env bats

setup() {
  launcher="$BATS_TEST_DIRNAME/../../../bin/wsk-cursor-agent"
  export HOME="$BATS_TEST_TMPDIR/home"
  unset CURSOR_CONFIG_DIR XDG_CONFIG_HOME
  export RECORD="$BATS_TEST_TMPDIR/argv"
  release="$HOME/.local/share/cursor-agent/versions/fake-release/cursor-agent"
  alias_path="$HOME/.local/bin/cursor-agent"
  grok="$HOME/.grok/bin/agent-host"
  mkdir -p "$(dirname "$release")" "$(dirname "$alias_path")" "$(dirname "$grok")" "$HOME/.cursor"
  cat > "$release" <<'SCRIPT'
#!/bin/sh
printf '%s\n' "$@" > "$RECORD"
SCRIPT
  chmod +x "$release"
  cat > "$grok" <<'SCRIPT'
#!/bin/sh
printf 'Grok executed\n' > "$RECORD"
SCRIPT
  chmod +x "$grok"
  ln -s "$release" "$alias_path"
  ln -s "$grok" "$HOME/.local/bin/agent"
}

@test "check validates dedicated alias without executing either provider" {
  run "$launcher" --check
  [ "$status" -eq 0 ]
  [[ "$output" == *"foreground identity still unverified"* ]]
  [ ! -e "$RECORD" ]
}

@test "launch forwards arguments verbatim to dedicated release" {
  export CURSOR_AGENT_BIN="$grok"
  run "$launcher" --print 'hello world' '' '--literal=$HOME'
  [ "$status" -eq 0 ]
  [ "$(cat "$RECORD")" = $'--print\nhello world\n\n--literal=$HOME' ]
}

@test "wrong target and missing dedicated alias hold without fallback" {
  ln -sfn "$grok" "$alias_path"
  run "$launcher" --print prompt
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
  rm "$alias_path"
  run "$launcher" --check
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
}

@test "active and broken switch records hold before execution" {
  printf '%s\n' '{"state":"active"}' > "$HOME/.cursor/grok-switch.json"
  run "$launcher" --print prompt
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
  rm "$HOME/.cursor/grok-switch.json"
  ln -s missing "$HOME/.cursor/grok-switch.json"
  run "$launcher" --check
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
}

@test "switch lookup follows Cursor config override then XDG then home" {
  export XDG_CONFIG_HOME="$BATS_TEST_TMPDIR/xdg"
  export CURSOR_CONFIG_DIR="$BATS_TEST_TMPDIR/override"
  mkdir -p "$XDG_CONFIG_HOME/cursor" "$CURSOR_CONFIG_DIR"
  touch "$XDG_CONFIG_HOME/cursor/grok-switch.json"
  run "$launcher" --check
  [ "$status" -eq 0 ]
  touch "$CURSOR_CONFIG_DIR/grok-switch.json"
  run "$launcher" --print prompt
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  export CURSOR_CONFIG_DIR=$' \t '
  run "$launcher" --print prompt
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
}

@test "non-executable release and release symlink escape hold" {
  chmod -x "$release"
  run "$launcher" --check
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  chmod +x "$release"
  ln -sfn "$grok" "$release"
  run "$launcher" --print prompt
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
}

@test "whitespace XDG override falls back to home and nonblank config is preserved" {
  export CURSOR_CONFIG_DIR=$' \t '
  export XDG_CONFIG_HOME=$' \t '
  touch "$HOME/.cursor/grok-switch.json"
  run "$launcher" --print prompt
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  export CURSOR_CONFIG_DIR="$BATS_TEST_TMPDIR/config with trailing space "
  mkdir -p "$CURSOR_CONFIG_DIR"
  touch "$CURSOR_CONFIG_DIR/grok-switch.json"
  rm "$HOME/.cursor/grok-switch.json"
  run "$launcher" --check
  [ "$status" -ne 0 ]
  [[ "$output" == HOLD:* ]]
  [ ! -e "$RECORD" ]
}
