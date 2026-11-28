#!/usr/bin/env bash
# Repository gitleaks gate for make security-gitleaks / security-check.
# Scans Git-visible working-tree content only (tracked + non-ignored untracked).
set -euo pipefail

DOTFILES_DIR="${DOTFILES_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=scripts/lib/gitleaks_scan.sh
source "${SCRIPT_DIR}/lib/gitleaks_scan.sh"

if ! command -v gitleaks >/dev/null 2>&1; then
	printf 'Missing security dependency: gitleaks\n' >&2
	printf 'Run: nix develop\n' >&2
	exit 1
fi

printf '==> gitleaks working-tree scan (git-visible paths)\n'
if [[ "${GITLEAKS_SCOPE_STATS:-0}" == "1" ]]; then
	printf '==> scope %s\n' "$(git_visible_scope_stats "${DOTFILES_DIR}")"
fi

run_gitleaks_working_tree_scan "${DOTFILES_DIR}"
printf '==> gitleaks passed\n'
