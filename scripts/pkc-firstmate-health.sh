#!/usr/bin/env bash
# Source-tree convenience launcher for pkc_firstmate_health.py (previous review).
# Home Manager publishes the .py itself as ~/.local/bin/pkc-firstmate-health
# (this wrapper is NOT installed — siblings are not available under ~/.local/bin).
# Read-only; never kills PIDs, never teardown/wake-drain, never starts a primary.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "${SCRIPT_DIR}/pkc_firstmate_health.py" "$@"
