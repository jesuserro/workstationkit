#!/usr/bin/env bash
set -u

if [[ "${DOTFILES_SKIP_HOOKS:-}" == "1" ]]; then
	echo "INFO: dotfiles hooks skipped (DOTFILES_SKIP_HOOKS=1)."
	exit 0
fi

if [[ "${DOTFILES_SKIP_GITNEXUS:-}" == "1" ]]; then
	echo "INFO: GitNexus post-commit skipped (DOTFILES_SKIP_GITNEXUS=1)."
	exit 0
fi

repo_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
	echo "WARN: GitNexus post-commit could not resolve repository root." >&2
	exit 0
}
cd "$repo_root" || {
	echo "WARN: GitNexus post-commit could not enter repository root." >&2
	exit 0
}

export DOTFILES_DIR="$repo_root"
diag_lib="$repo_root/scripts/lib/gitnexus_mcp_diagnostics.sh"
if [[ ! -r "$diag_lib" ]]; then
	echo "WARN: GitNexus post-commit skipped: pending helper not found; refresh manually." >&2
	exit 0
fi
# shellcheck source=scripts/lib/gitnexus_mcp_diagnostics.sh
source "$diag_lib"

_write_gitnexus_refresh_pending() {
	local reason="$1"
	if declare -f gitnexus_write_refresh_pending >/dev/null 2>&1; then
		local short_sha="" marker_path=""
		short_sha="$(git rev-parse --short HEAD 2>/dev/null || true)"
		if gitnexus_write_refresh_pending "$reason" "$short_sha" "$repo_root"; then
			marker_path="$(gitnexus_refresh_pending_path "$repo_root" 2>/dev/null || true)"
			echo "INFO: GitNexus refresh pending marker written (${marker_path:-gitnexus-refresh-pending})."
			echo "INFO: Human review required; when lock is free, run: gnx-refresh-pending"
		else
			echo "WARN: GitNexus refresh pending marker could not be written; run gnx-analyze-here --skip-agents-md manually." >&2
		fi
	fi
}

# Installing hooks authorizes a local reminder, never index mutation.
echo "INFO: GitNexus post-commit deferred: explicit human refresh required."
_write_gitnexus_refresh_pending "manual-refresh-required"

exit 0
