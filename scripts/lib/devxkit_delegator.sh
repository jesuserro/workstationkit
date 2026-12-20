#!/usr/bin/env bash
# Shared fail-closed DevXKit delegator gate (DevXKit v1.1.0 consumer baseline).
#
# Contract: docs/runbooks/devxkit-consumer.md
# - exec the pinned DevXKit CLI with the caller's argv untouched; output and exit
#   codes belong to DevXKit (agent status/tail: 0/2/3/4/130 as documented).
# - FAIL CLOSED when `devxkit` is missing, its version is unreadable, or it is
#   older than the minimum stable release 1.1.0. No legacy fallback exists.
# - The only install owner is the user-level `uv tool` pin; the remediation
#   command below is run by the human with existing git credentials.
# - Read-only gate: it never refreshes an index, initializes anything, sends
#   signals or writes files.
#
# Usage (sourced): devxkit_delegator_run LABEL FAIL_EXIT DEVXKIT_ARGS...
#   LABEL     diagnostics prefix, e.g. agent-status or gnx-mcp-status
#   FAIL_EXIT exit code used when the gate refuses (3 for the observability
#             contract, 1 for the gnx diagnostics scripts)
#   DEVXKIT_ARGS passed verbatim to `exec devxkit`

# Minimum accepted version: legacy compatibility floor for these basic wrappers.
# Unchanged by pin updates; other machines are not forced above it.
DEVXKIT_CUTOVER_VERSION="1.1.0"
# Recommended install pin for the single uv tool owner: the reviewed DevXKit main
# commit of the operative CLI (package 1.21.0). Not a tag; tag v1.21.0 points to
# an older commit. Printed in remediation messages only; never enforced.
DEVXKIT_CUTOVER_COMMIT="ac07b9be01333647f05b0051a31304aa8b487c98"

devxkit_delegator_run() {
	if [[ $# -lt 3 ]]; then
		echo "[devxkit-delegator] internal error: expected LABEL FAIL_EXIT DEVXKIT_ARGS..." >&2
		return 2
	fi
	local label="$1" fail_exit="$2"
	shift 2
	local raw ver lowest
	if ! command -v devxkit >/dev/null 2>&1; then
		echo "[${label}] DevXKit CLI not found on PATH; refusing (minimum ${DEVXKIT_CUTOVER_VERSION}; recommended pin ${DEVXKIT_CUTOVER_COMMIT})." >&2
		echo "[${label}] Install the recommended pin in the single uv tool owner (human, existing git credentials):" >&2
		echo "[${label}]   uv tool install --force \"devxkit @ git+https://github.com/jesuserro/devxkit.git@${DEVXKIT_CUTOVER_COMMIT}\"" >&2
		return "${fail_exit}"
	fi
	raw="$(devxkit --version 2>/dev/null)" || raw=""
	ver=""
	if [[ "${raw}" =~ ^devxkit[[:space:]]([0-9]+\.[0-9]+\.[0-9]+)$ ]]; then
		ver="${BASH_REMATCH[1]}"
	fi
	if [[ -z "${ver}" ]]; then
		echo "[${label}] DevXKit version unreadable; refusing (cutover ${DEVXKIT_CUTOVER_VERSION}). Expected a readable version." >&2
		return "${fail_exit}"
	fi
	lowest="$(printf '%s\n%s\n' "${DEVXKIT_CUTOVER_VERSION}" "${ver}" | sort -V | head -n 1)"
	if [[ "${lowest}" != "${DEVXKIT_CUTOVER_VERSION}" ]]; then
		echo "[${label}] DevXKit ${DEVXKIT_CUTOVER_VERSION}+ required (recommended pin ${DEVXKIT_CUTOVER_COMMIT}); found: ${ver}. Refusing; no legacy fallback." >&2
		echo "[${label}] Install the recommended pin in the single uv tool owner (human, existing git credentials):" >&2
		echo "[${label}]   uv tool install --force \"devxkit @ git+https://github.com/jesuserro/devxkit.git@${DEVXKIT_CUTOVER_COMMIT}\"" >&2
		return "${fail_exit}"
	fi
	# Always use the packaged implementation: an inherited compatibility
	# override can point DevXKit back at these same delegators.
	unset DEVXKIT_DOTFILES_ROOT DEVX_DOTFILES_ROOT
	exec devxkit "$@"
}
