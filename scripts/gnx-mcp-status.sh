#!/usr/bin/env bash
# Read-only GitNexus MCP process status (PID, CWD, parent, duplicates).
# Thin DevXKit delegator (v0.9.15 preparation): exec `devxkit gitnexus mcp-status`
# with argv untouched; fail closed (exit 1) when the pinned DevXKit CLI is
# missing or older than the minimum stable release 0.9.15. No legacy fallback.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/devxkit_delegator.sh
source "${SCRIPT_DIR}/lib/devxkit_delegator.sh"

devxkit_delegator_run gnx-mcp-status 1 gitnexus mcp-status "$@"
