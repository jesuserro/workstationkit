#!/usr/bin/env bash
# Explicitly invoked manual Nix maintenance: isolated clone, validation and manual recovery evidence.
set -Eeuo pipefail
export PATH="$HOME/.nix-profile/bin:/nix/var/nix/profiles/default/bin:/usr/bin:/bin:$PATH"
# Canonical WORKSTATIONKIT_ROOT; DOTFILES_SOURCE stays a documented legacy override.
DOTFILES_SOURCE="${WORKSTATIONKIT_ROOT:-${DOTFILES_SOURCE:-$HOME/workstationkit}}"
[[ -d "$DOTFILES_SOURCE" ]] || DOTFILES_SOURCE="$HOME/dotfiles"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/manual-maintenance"
MODE="${1:---status}"
# Optional shared run id from manual-windows.ps1 so the tooling baseline, Nix
# stage and final tooling report land in one run directory.
RUN_ID="${2:-}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_MCP_HOST_SELECTOR="${XDG_CONFIG_HOME:-$HOME/.config}/workstation/home-mcp-tunnel-hostname"
# Allow deterministic read-only inventory fixtures in tests; production defaults to Nix Python.
TOOLING_PYTHON="${DOTFILES_TOOLING_PYTHON:-python3}"
emit_event() {
	local state="$1" item="$2" before="${3:-}" after="${4:-}" message="${5:-}"
	printf '@@MAINT@@\t%s\t%s\t%s\t%s\t%s\n' "$state" "${item//$'\t'/ }" "${before//$'\t'/ }" "${after//$'\t'/ }" "${message//$'\t'/ }"
}
valid_run_id() { [[ "$1" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9]+$ ]]; }
# Windows evidence paths arrive as Windows paths; accept Linux paths in tests.
to_linux_path() {
	local value="${1:-}"
	[[ -n "$value" ]] || return 0
	if [[ "$value" == /* ]]; then printf '%s' "$value"; else wslpath -u "$value" 2>/dev/null || :; fi
}
# Structured runtime evidence (v1.0.68): one --probe --json capture is kept as
# the machine-readable after JSON; the flattened text block is gone. The
# helper renders the actionable section and a terminal event summary. A
# nonzero probe exit is expected for any non-PASS gate; only JSON validity
# decides whether evidence exists, so no failure is masked.
append_runtime_health() {
	local after_json="$RUN/runtime-health-after.json" events="$RUN/runtime-events.tsv"
	local before_args=() probe_args=(--probe --json --timeout 5) runtime_rc=0
	[[ -s "$RUN/runtime-health-before.json" ]] && before_args=(--before "$RUN/runtime-health-before.json")
	if [[ "${RUNTIME_RENEW:-}" == --renew ]]; then
		probe_args+=(--renew)
	fi
	PYTHONDONTWRITEBYTECODE=1 "$TOOLING_PYTHON" "$TOOLS_DIR/agent_runtime_health.py" "${probe_args[@]}" \
		>"$RUN/runtime-health-after.json.tmp" 2>"$RUN/runtime-health-after.err" || runtime_rc=$?
	mv -f "$RUN/runtime-health-after.json.tmp" "$after_json"
	printf '\n## Agent Runtime Health\n\n' >>"$RUN/tooling.md.tmp"
	if "$TOOLING_PYTHON" "$TOOLS_DIR/maintenance/runtime_report.py" --json "$after_json" \
		"${before_args[@]}" --probe-exit "$runtime_rc" --events-out "$events" >>"$RUN/tooling.md.tmp" 2>"$RUN/runtime-report.err" &&
		[[ -s "$events" ]]; then
		local state item before after message
		while IFS=$'\t' read -r state item before after message; do
			[[ -n "$state" && "$state" != state ]] || continue
			emit_event "$state" "$item" "$before" "$after" "$message"
		done <"$events"
	else
		printf 'Runtime health section unavailable; structured capture kept (see runtime-report.err).\n' >>"$RUN/tooling.md.tmp"
		emit_event WARN "Agent Runtime Health" "" "UNKNOWN" "runtime report rendering failed; see runtime-report.err"
	fi
}

case "$MODE" in
--status)
	if [[ -f "$STATE/latest.tsv" ]]; then
		cat "$STATE/latest.tsv"
	else
		# Align with Windows report_disposition vocabulary (previous review); do not invent history.
		echo "status=never-run"
	fi
	if [[ -f "$DOTFILES_SOURCE/config/firstmate-pin" ]]; then sed -n 's/^SHA=/firstmate_pin=/p' "$DOTFILES_SOURCE/config/firstmate-pin"; fi
	[[ ! -d "$HOME/.local/share/firstmate-src/.git" ]] || echo "firstmate_checkout=$(git -C "$HOME/.local/share/firstmate-src" rev-parse HEAD)"
	exit 0
	;;
--preflight)
	exec "$TOOLING_PYTHON" -B "$TOOLS_DIR/maintenance_preflight.py"
	;;
--dry-run)
	echo "DRY_RUN: require the owner-only HOME MCP host selector, clone approved origin/main, keep its exact flake.lock, verify pinned inputs and both Home Manager builds, block downgrades, prepare pinned HOME MCP runtimes, activate home after PASS, stop on activation failure; attempt previous generation recovery and preserve evidence"
	echo "DRY_RUN: make maintenance-preflight compares active CLIs to cached approved main offline (UNKNOWN when unavailable); GitHub approved != installed"
	echo "DRY_RUN: FirstMate/Herdr/Treehouse/nonessential PKC are PIN-FROZEN (no upstream probe or pin promotion)"
	echo "DRY_RUN: one tooling.md per run (Windows + WSL, observed before APT and after all stages); HTML sibling is click-to-open, or run make tooling-open (no auto-open)"
	echo "DRY_RUN: runtime health captures JSON; manual run authorizes bounded native Vercel/Neon renewal, no models or login; deliberate unprobed UNKNOWN is informational"
	exit 0
	;;
--firstmate)
	# PIN-FROZEN: report the exact pin only. Do not ls-remote, refresh, or promote.
	# Actual pin/checkout problems remain WARN; freeze is not a hidden failure.
	[[ -d "$DOTFILES_SOURCE/.git" ]] || {
		emit_event WARN "FirstMate pin" "unknown/not verified" "unknown/not verified" "WorkstationKit source checkout unavailable; inspection only"
		exit 0
	}
	pin="$(sed -n 's/^SHA=//p' "$DOTFILES_SOURCE/config/firstmate-pin" 2>/dev/null | head -n1)"
	if [[ ! "$pin" =~ ^[0-9a-f]{40}$ ]]; then
		emit_event WARN "FirstMate pin" "unknown/not verified" "unknown/not verified" "valid pinned SHA unavailable; no changes made"
		exit 0
	fi
	emit_event FROZEN "FirstMate PIN-FROZEN" "${pin:0:12}" "${pin:0:12}" "PIN-FROZEN policy: no upstream probe, refresh, or cutover; Herdr/Treehouse/nonessential PKC pins likewise frozen"
	exit 0
	;;
--tooling-before)
	# Pre-maintenance observation (before APT/Nix/WinGet/WSL mutate anything).
	# Read-only probes only; reporting never fails the maintenance run.
	valid_run_id "$RUN_ID" || {
		echo "Usage: manual-linux.sh --tooling-before RUN_ID" >&2
		exit 2
	}
	RUN="$STATE/runs/$RUN_ID"
	mkdir -p "$RUN"
	# Shared lightweight preflight before any maintenance mutation. Authenticated
	# reads belong to the final report; missing evidence never triggers login.
	if PYTHONDONTWRITEBYTECODE=1 "$TOOLING_PYTHON" "$TOOLS_DIR/agent_runtime_health.py" --json --timeout 3 >"$RUN/runtime-health-before.json.tmp" 2>/dev/null; then
		mv -f "$RUN/runtime-health-before.json.tmp" "$RUN/runtime-health-before.json"
	else
		rm -f "$RUN/runtime-health-before.json.tmp"
		emit_event WARN "runtime preflight" "" "unknown/not verified" "common preflight unavailable; no recovery attempted"
	fi
	if "$TOOLING_PYTHON" "$TOOLS_DIR/versions_inventory.py" inventory --skip-gh-shadow --json >"$RUN/tooling-before.json.tmp" 2>"$RUN/tooling-before.err"; then
		mv -f "$RUN/tooling-before.json.tmp" "$RUN/tooling-before.json"
		emit_event CHECKED "tooling baseline" "" "observed" "pre-maintenance inventory captured (WSL + Windows when reachable)"
	else
		rm -f "$RUN/tooling-before.json.tmp"
		emit_event WARN "tooling baseline" "" "unknown/not verified" "inventory unavailable; report will mark Before as not observed (see tooling-before.err)"
	fi
	exit 0
	;;
--tooling-report)
	# Post-maintenance observation plus a single tooling.md (and disposable
	# HTML sibling). Never opens a browser and never starts MCP servers.
	valid_run_id "$RUN_ID" || {
		echo "Usage: manual-linux.sh --tooling-report RUN_ID [EVENTS_TSV] [WINGET_DIR] [--renew]" >&2
		exit 2
	}
	RUN="$STATE/runs/$RUN_ID"
	mkdir -p "$RUN"
	events="$(to_linux_path "${3:-}")"
	winget_dir="$(to_linux_path "${4:-}")"
	RUNTIME_RENEW="${5:-}"
	[[ -z "$RUNTIME_RENEW" || "$RUNTIME_RENEW" == --renew ]] || exit 2
	if ! "$TOOLING_PYTHON" "$TOOLS_DIR/versions_inventory.py" inventory --skip-gh-shadow --json >"$RUN/tooling-after.json.tmp" 2>"$RUN/tooling-after.err"; then
		rm -f "$RUN/tooling-after.json.tmp"
		emit_event WARN "tooling report" "" "unknown/not verified" "post-maintenance inventory unavailable; no transition claimed (see tooling-after.err)"
		exit 0
	fi
	mv -f "$RUN/tooling-after.json.tmp" "$RUN/tooling-after.json"
	report_args=(report --after "$RUN/tooling-after.json" --run-id "$RUN_ID")
	[[ ! -f "$RUN/tooling-before.json" ]] || report_args+=(--before "$RUN/tooling-before.json")
	[[ -z "$events" || ! -f "$events" ]] || report_args+=(--events "$events")
	[[ -z "$winget_dir" || ! -d "$winget_dir" ]] || report_args+=(--winget-dir "$winget_dir")
	if "$TOOLING_PYTHON" "$TOOLS_DIR/versions_inventory.py" "${report_args[@]}" >"$RUN/tooling.md.tmp" 2>"$RUN/tooling-report.err" &&
		append_runtime_health &&
		mv -f "$RUN/tooling.md.tmp" "$RUN/tooling.md" &&
		"$TOOLING_PYTHON" "$TOOLS_DIR/maintenance/tooling_open.py" --md "$RUN/tooling.md" --no-open --print-url; then
		printf 'md=%s\nrun=%s\n' "$RUN/tooling.md" "$RUN" >"$STATE/latest-tooling.tsv.tmp.$$"
		mv -f "$STATE/latest-tooling.tsv.tmp.$$" "$STATE/latest-tooling.tsv"
		if command -v wslpath >/dev/null 2>&1; then
			win_html="$(wslpath -w "$RUN/tooling.html" 2>/dev/null || :)"
			[[ -z "$win_html" ]] || echo "TOOLING_HTML_WINDOWS=$win_html"
		fi
		emit_event CHECKED "tooling report" "" "tooling.md" "single Windows + WSL before/after report written"
	else
		rm -f "$RUN/tooling.md.tmp"
		emit_event WARN "tooling report" "" "unknown/not verified" "report rendering failed; inventories kept in run directory (see tooling-report.err)"
	fi
	exit 0
	;;
--run) ;;
*)
	echo "Usage: manual-linux.sh --run [RUN_ID]|--preflight|--dry-run|--status|--firstmate|--tooling-before RUN_ID|--tooling-report RUN_ID [EVENTS_TSV] [WINGET_DIR] [--renew]" >&2
	exit 2
	;;
esac
mkdir -p "$STATE/runs"
exec 9>"$STATE/run.lock"
flock -n 9 || {
	emit_event SKIPPED "Nix/Home Manager stage" "" "" "another manual Nix maintenance run is active"
	exit 75
}
if valid_run_id "$RUN_ID"; then
	RUN="$STATE/runs/$RUN_ID"
else
	RUN="$STATE/runs/$(date -u +%Y%m%dT%H%M%SZ)-$$"
fi
mkdir -p "$RUN"
exec > >(tee -a "$RUN/maintenance.log") 2>&1
status=FAIL phase=init
finish() {
	rc=$?
	if ((rc != 0)); then
		emit_event FAIL "Nix/Home Manager" "" "unknown/not verified" "phase=$phase exit=$rc; inspect maintenance log"
	fi
	printf 'date=%s\nstatus=%s\nphase=%s\nrun=%s\nexit=%s\n' "$(date -Iseconds)" "$status" "$phase" "$RUN" "$rc" >"$STATE/latest.tsv.tmp.$$"
	mv -f "$STATE/latest.tsv.tmp.$$" "$STATE/latest.tsv"
	echo "MAINTENANCE_END status=$status phase=$phase exit=$rc"
}
trap finish EXIT
[[ -d "$DOTFILES_SOURCE/.git" ]] || {
	echo "ERROR: missing source Git checkout"
	exit 1
}
remote="$(git -C "$DOTFILES_SOURCE" remote get-url origin)"
[[ "$remote" == "https://github.com/jesuserro/workstationkit" || "$remote" == "https://github.com/jesuserro/workstationkit.git" || "$remote" == "git@github.com:jesuserro/workstationkit.git" ]] || {
	echo "ERROR: unexpected upstream (expected canonical WorkstationKit)"
	exit 2
}
phase=clone
emit_event RUNNING "origin/main" "" "" "cloning approved branch"
git clone --quiet --single-branch --branch main "$remote" "$RUN/checkout"
cd "$RUN/checkout"
if ! grep -q "nixpkgs-unstable.url" flake.nix; then
	echo "BLOCKED: fast Nix input policy not yet merged to upstream main; skipping activation"
	exit 78
fi
phase=home-host-selector
python3 scripts/home_mcp_host_selector.py --selector "$HOME_MCP_HOST_SELECTOR" --check
with_home_mcp_host() {
	python3 scripts/home_mcp_host_selector.py --selector "$HOME_MCP_HOST_SELECTOR" -- "$@"
}
phase=verify-approved-lock
python3 - <<'PY'
import json

with open("flake.lock", encoding="utf-8") as handle:
    nodes = json.load(handle)["nodes"]
for name in ("nixpkgs", "home-manager", "nixpkgs-unstable"):
    rev = nodes.get(name, {}).get("locked", {}).get("rev", "")
    if len(rev) != 40:
        raise SystemExit(f"BLOCKED: approved origin/main lock has no exact {name} revision")
PY
git diff --exit-code -- flake.lock
approved_revision="$(git rev-parse HEAD)"
emit_event CHECKED "origin/main revision" "" "$approved_revision" "approved Git revision verified"
phase=nix-check
with_home_mcp_host nix flake check --impure --no-build --no-update-lock-file
emit_event VALIDATED "nix flake check" "" "passed" "approved lock; no lock update"
phase=build-home
home_out="$(with_home_mcp_host nix build --impure --no-update-lock-file --no-link --print-out-paths '.#homeConfigurations."jesus@home-wsl".activationPackage')"
emit_event VALIDATED "home-wsl build" "" "passed" "activation package built"
phase=build-office
office_out="$(nix build --no-update-lock-file --no-link --print-out-paths '.#homeConfigurations."jesus@office-wsl".activationPackage')"
emit_event VALIDATED "office-wsl build" "" "passed" "activation package built"
git diff --exit-code -- flake.lock
cp flake.lock "$RUN/approved-flake.lock"
python3 - <<'PY' >"$RUN/revisions.txt"
import json
import subprocess

with open("flake.lock", encoding="utf-8") as handle:
    nodes = json.load(handle)["nodes"]
print(f"git_main={subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()}")
for name in ("nixpkgs", "home-manager", "nixpkgs-unstable"):
    print(f"{name}={nodes[name]['locked']['rev']}")
PY
phase=version-guard
candidate_ty="$home_out/home-path/bin/ty"
current_ty="$(command -v ty 2>/dev/null || :)"
if [[ ! -x "$candidate_ty" ]]; then
	echo "BLOCKED: approved home build does not expose the expected ty executable"
	exit 78
fi
if [[ -n "$current_ty" ]]; then
	candidate_version="$($candidate_ty --version | awk '{print $NF}')"
	current_version="$($current_ty --version | awk '{print $NF}')"
	if [[ "$candidate_version" != "$current_version" && "$(printf '%s\n%s\n' "$candidate_version" "$current_version" | sort -V | head -n1)" == "$candidate_version" ]]; then
		echo "BLOCKED: approved origin/main ty $candidate_version would downgrade active ty $current_version; wait for the reviewed lock PR to merge"
		exit 78
	fi
fi
# Tooling before/after inventories are captured once per run by the
# --tooling-before/--tooling-report stages around the whole maintenance run.
old="$(readlink -f "$HOME/.local/state/nix/profiles/home-manager" 2>/dev/null || :)"
printf 'previous_generation=%s\ncandidate_generation=%s\n' "$old" "$home_out" >"$RUN/generations.tsv"
phase=prepare-home-mcp-tunnel
runtime_preparer="$home_out/prepare-home-mcp-tunnel-runtimes"
# Earlier approved generations do not provide a runtime preparer.
if [[ -e "$runtime_preparer" || -L "$runtime_preparer" ]]; then
	emit_event RUNNING "HOME MCP tunnel runtimes" "" "" "verifying or installing the candidate pins before activation"
	if "$runtime_preparer"; then
		emit_event VALIDATED "HOME MCP tunnel runtimes" "" "ready" "pinned runtimes verified before Home Manager activation"
	else
		prepare_rc=$?
		echo "ERROR: HOME MCP runtime preparation failed (exit=$prepare_rc); Home Manager activation skipped"
		exit "$prepare_rc"
	fi
fi
phase=activate
if "$home_out/activate"; then
	:
else
	activation_rc=$?
	echo "ERROR: Home Manager activation failed (exit=$activation_rc); evaluating previous generation recovery"
	if [[ -n "$old" && -x "$old/activate" ]]; then
		old_tunnel_unit="$old/home-files/.config/systemd/user/home-mcp-tunnel.service"
		if ! python3 scripts/home_mcp_host_selector.py --selector "$HOME_MCP_HOST_SELECTOR" --check-unit "$old_tunnel_unit"; then
			echo "CRITICAL: previous generation recovery refused because its HOME tunnel host condition is not compatible; inspect $RUN/generations.tsv and recover manually"
		elif "$old/activate"; then
			echo "RECOVERY: previous Home Manager generation reactivated; inspect $RUN/generations.tsv and verify active tools"
		else
			echo "CRITICAL: previous Home Manager generation recovery failed; inspect $RUN/generations.tsv and recover manually"
		fi
	else
		echo "CRITICAL: no valid previous generation activator; inspect $RUN/generations.tsv and recover manually"
	fi
	exit "$activation_rc"
fi
emit_event ACTIVATED "home-wsl generation" "previous generation" "active (verified)" "activation completed; previous generation recorded for manual recovery"
phase="package-diff"
diff_count=0
if [[ -n "$old" ]]; then
	if NO_COLOR=1 TERM=dumb nix store diff-closures "$old" "$home_out" >"$RUN/home-manager-diff.txt" 2>&1; then
		while IFS= read -r line; do
			line="$(printf '%s' "$line" | sed $'s/\033\\[[0-9;?]*[ -\/]*[@-~]//g')"
			if [[ "$line" =~ ^([^:]+):[[:space:]]+(.+)[[:space:]]+→[[:space:]]+(.+)$ ]]; then
				package="${BASH_REMATCH[1]}"
				before="${BASH_REMATCH[2]%%,*}"
				after="${BASH_REMATCH[3]%%,*}"
				case "$package" in
				python* | uv | ruff | ty | cloudflared | cloudflare-cli | vercel | neon | ripgrep | git | gh | codex | herdr | memex | pi | treehouse | no-mistakes | opencode | nodejs | npm | pnpm | fd | fzf | ast-grep | age | sops | gitleaks | actionlint | shfmt | shellcheck | jq | zsh)
					if [[ -n "$before" && -n "$after" && "$before" != *"∅"* && "$after" != *"∅"* && "$before" != "$after" ]]; then
						emit_event UPDATED "$package" "$before" "$after" "verified by nix store diff-closures after successful activation"
						diff_count=$((diff_count + 1))
					fi
					;;
				esac
			fi
		done <"$RUN/home-manager-diff.txt"
		if ((diff_count == 0)); then
			emit_event UNCHANGED "relevant Home Manager packages" "" "" "no verified version changes in generation diff"
		fi
	else
		emit_event WARN "Home Manager package diff" "previous generation" "unknown/not verified" "nix store diff-closures failed; activation succeeded"
	fi
else
	emit_event WARN "Home Manager package diff" "unknown/not verified" "unknown/not verified" "previous generation unavailable; no version transition claimed"
fi
status=PASS phase=complete
echo "NIX_OK=$(date -Iseconds) approved_git_main=$(git rev-parse HEAD) home_generation=$home_out office_generation=$office_out"
