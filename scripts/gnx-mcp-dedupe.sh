#!/usr/bin/env bash
# Suggest safe dedupe for duplicate GitNexus MCP processes (read-only;
# suggestion only). Thin DevXKit delegator (v0.9.15 preparation): exec
# `devxkit gitnexus mcp-dedupe` with argv untouched; fail closed (exit 1) when
# the pinned DevXKit CLI is missing or older than the minimum stable release 0.9.15.
# No legacy fallback, and this script never terminates a process.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/devxkit_delegator.sh
source "${SCRIPT_DIR}/lib/devxkit_delegator.sh"

devxkit_delegator_run gnx-mcp-dedupe 1 gitnexus mcp-dedupe "$@"
