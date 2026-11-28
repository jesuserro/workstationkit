#!/usr/bin/env bash
# Read-only bootstrap check. User-space tools are intentionally checked through
# the locked Home Manager configuration rather than the ambient PATH.

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
failures=0

check_command() {
	local name="$1"
	if command -v "$name" >/dev/null 2>&1; then
		printf 'OK      %s\n' "$name"
	else
		printf 'MISSING %s\n' "$name"
		failures=$((failures + 1))
	fi
}

printf '==> Host bootstrap\n'
for command in git curl make python3; do
	check_command "$command"
done

if [[ -r /proc/version ]] && grep -qi microsoft /proc/version; then
	command -v wslpath >/dev/null 2>&1 || {
		printf 'MISSING wslpath\n'
		failures=$((failures + 1))
	}
fi

printf '\n==> Declarative workstation\n'
if command -v nix >/dev/null 2>&1; then
	printf 'OK      nix\n'
	if ! nix flake check --no-build --no-update-lock-file "$repo_root"; then
		failures=$((failures + 1))
	fi
else
	printf 'MISSING nix (install Determinate Nix as a human; see docs/INSTALL.md)\n'
	failures=$((failures + 1))
fi

exit "$failures"
