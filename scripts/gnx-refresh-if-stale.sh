#!/usr/bin/env bash
# Human-invoked, conditional refresh of the canonical Dotfiles checkout only.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export DOTFILES_DIR="$root"
cd "$root"
# shellcheck source=scripts/lib/gitnexus_runtime.sh
source "$root/scripts/lib/gitnexus_runtime.sh"

fail() {
	printf 'GitNexus: %s\n' "$*" >&2
	exit 1
}
[[ -d .git ]] || fail "REFUSED: use the primary checkout, not a linked worktree"
[[ "$(git branch --show-current)" == main ]] || fail "REFUSED: main is required"
[[ -z "$(git status --porcelain --untracked-files=normal)" ]] || fail "REFUSED: checkout is dirty"
head="$(git rev-parse HEAD)"
[[ "$head" == "$(git rev-parse --verify refs/remotes/origin/main 2>/dev/null)" ]] ||
	fail "REFUSED: synchronize main with origin/main first"

# Compare the actual metadata; never infer freshness from the existence of files.
state="$(
	python3 - "$root" "$head" <<'PY'
import json
import sys
from pathlib import Path

root, head = Path(sys.argv[1]), sys.argv[2]
meta = root / ".gitnexus/meta.json"
try:
    value = json.loads(meta.read_text())
except FileNotFoundError:
    print("NO_INDEX")
except (OSError, ValueError):
    print("UNKNOWN")
else:
    if not isinstance(value, dict) or not isinstance(value.get("repoPath"), str):
        print("UNKNOWN")
    elif Path(value["repoPath"]).resolve() != root.resolve():
        print("WRONG_PATH")
    elif value.get("lastCommit") == head and value.get("branch") == "main":
        print("COMMIT_CURRENT")
    else:
        print("STALE")
PY
)"
case "$state" in
COMMIT_CURRENT)
	# The native status also checks analyzer/dependency identity.
	if ! native="$(_gnx_with_managed_node status 2>/dev/null)"; then
		fail "UNKNOWN: native status unavailable; no refresh attempted"
	fi
	line="$(printf '%s\n' "$native" | grep '^Status:' | tail -n 1 || true)"
	case "$line" in
	*"up-to-date"*)
		printf 'GitNexus: FRESH (no refresh needed)\n'
		exit 0
		;;
	*"stale"*) state="RUNNER_DRIFT" ;;
	*) fail "UNKNOWN: native status inconclusive; no refresh attempted" ;;
	esac
	;;
STALE | NO_INDEX) ;;
*) fail "$state: inspect with make gitnexus-status; no refresh attempted" ;;
esac
if gitnexus_index_in_use "$root"; then
	if [[ "${GNX_INDEX_STATE:-busy}" == unknown ]]; then
		fail "UNKNOWN: index inspection incomplete; see make gitnexus-status"
	fi
	fail "BUSY: index in use; no processes terminated"
fi
# The installed Linux upstream (1.6.12) stages full rebuilds before atomic
# rename; incremental writes are not always staged. Refuse recovery paths
# with sidecars rather than risking a reader that attaches after preflight.
for sidecar in "$root/.gitnexus/lbug.wal" "$root/.gitnexus/lbug.shadow" "$root/.gitnexus/lbug.wal.checkpoint" "$root/.gitnexus/lbug.lock"; do
	[[ ! -e "$sidecar" ]] || fail "UNKNOWN: index sidecar present; quiesced manual recovery required"
done
printf 'GitNexus: %s; refreshing current main only (staged full rebuild)\n' "$state"
start=$SECONDS
# Bound only the process this command starts. On Linux, native full rebuild
# stages then swaps the DB; native index-directory lock serializes writers.
# shellcheck disable=SC2016
if ! timeout --kill-after=5s 180s bash -c 'source "$1"; gitnexus_analyze_here --force --skip-agents-md --skip-skills' bash "$root/scripts/lib/gitnexus_runtime.sh"; then
	fail "REFRESH_FAILED: inspect index status; no deletion or retry"
fi
[[ -z "$(git status --porcelain --untracked-files=normal)" ]] || fail "REFRESH_UNVERIFIED: tracked checkout changed"
[[ "$(git rev-parse HEAD)" == "$head" && "$(git branch --show-current)" == main ]] || fail "REFRESH_UNVERIFIED: HEAD or branch changed"
python3 - "$root" "$head" <<'PY'
import json
import sys
from pathlib import Path

root, head = Path(sys.argv[1]), sys.argv[2]
try:
    value = json.loads((root / ".gitnexus/meta.json").read_text())
    assert value["lastCommit"] == head and value["branch"] == "main"
    assert Path(value["repoPath"]).resolve() == root.resolve()
except (OSError, ValueError, KeyError, TypeError, AssertionError):
    sys.exit("GitNexus: REFRESH_UNVERIFIED (metadata mismatch)")
PY
printf 'GitNexus: REFRESHED (%ss)\n' "$((SECONDS - start))"
