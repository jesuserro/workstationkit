#!/usr/bin/env bash
# Explicit per-invocation opt-in. Intended for operator-owned launch commands.
set -euo pipefail

case "${1:-}" in
codex)
	shift
	exec codex --ask-for-approval never --sandbox danger-full-access "$@"
	;;
claude)
	shift
	exec claude --permission-mode bypassPermissions "$@"
	;;
opencode)
	shift
	exec opencode --auto "$@"
	;;
*)
	printf '%s\n' 'Usage: agent-personal-autonomy.sh {codex|claude|opencode} [native arguments...]' >&2
	exit 2
	;;
esac
