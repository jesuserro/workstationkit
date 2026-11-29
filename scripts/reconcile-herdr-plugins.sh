#!/usr/bin/env bash
# Verify/reconcile pinned Herdr plugins for WorkstationKit (Memex + herdr-reviewr),
# frozen default-off (issue #5, PKC PIN-FROZEN).
# Dotfiles owns pins/policy/verify; Herdr owns plugin config/state dirs.
# Both plugins must already be registered at the pinned SHAs; frozen reconcile
# never installs, fetches, links, updates or re-registers. Missing, off-pin,
# ambiguous or unreadable registry state fails closed before any write.
# Existing enabled entries may be disabled only via the supported Herdr
# server CLI; disabled entries are left alone. Root policy flags stay as
# defense-in-depth. Reactivation is a manual operator decision.
# Does not modify FM_HOME, credentials, sessions, locks, or cockpit hooks.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOTFILES_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PIN_FILE="${DOTFILES_ROOT}/config/herdr-plugins-pin"

MEMEX_REPO=""
MEMEX_SHA=""
MEMEX_VERSION=""
MEMEX_PLUGIN_ID=""
REVIEWR_REPO=""
REVIEWR_SHA=""
REVIEWR_VERSION=""
REVIEWR_PLUGIN_ID=""

# Owned root-level policy keys (never placed under a [section]). Defense-in-depth
# under the frozen default-off policy: they keep hooks flag-gated inert even if
# an operator manually re-enables a plugin.
MEMEX_POLICY_KEY="index_on_startup"
MEMEX_POLICY_VALUE="false"
REVIEWR_POLICY_KEY="auto_open"
REVIEWR_POLICY_VALUE="false"

usage() {
	cat <<'EOF'
Usage: reconcile-herdr-plugins.sh [--check] [--dry-run]

  --check     Verify the frozen default-off state (no writes).
              Requires herdr on PATH. Checks registered + DISABLED +
              github:repo@full-SHA + root-level policy keys in each
              plugin config.toml.
  --dry-run   Print intended freeze/config actions without mutating
              Herdr. Does not require herdr on PATH.

Frozen default-off policy (issue #5):
  Both pinned plugins stay registered for compatibility but DISABLED in the
  Herdr 0.9.5 registry, so their startup/event hooks never execute. Root
  policy keys remain set as defense-in-depth for any manual re-enable:
    nicosuave.memex:     index_on_startup = false
    persiyanov.reviewr:  auto_open = false

  Fail-closed preconditions before any write: both plugins must already be
  registered at the pinned github:repo@full-SHA. A missing entry, a pin
  mismatch, an ambiguous state, or a failed registry read aborts with no
  changes — frozen reconcile never installs, fetches, links or updates.
  Existing enabled entries are frozen via `herdr plugin disable` only
  (Herdr 0.9.5 mediates enable/disable of plugins through the running
  server); already-disabled entries are left alone so a fully frozen
  machine reconciles offline. Re-enable stays a manual operator action
  outside this script.

Real reconcile (neither flag) requires herdr on PATH and, when an entry is
enabled, a running Herdr server for the disable.
EOF
}

MODE="reconcile"
DRY_RUN=0
while [[ $# -gt 0 ]]; do
	case "$1" in
	--check)
		MODE="check"
		shift
		;;
	--dry-run)
		DRY_RUN=1
		shift
		;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		echo "ERROR: unknown argument: $1" >&2
		usage >&2
		exit 2
		;;
	esac
done

if [[ ! -f "$PIN_FILE" ]]; then
	echo "ERROR: missing pin file: ${PIN_FILE}" >&2
	exit 1
fi

while IFS='=' read -r key value || [[ -n "${key:-}" ]]; do
	[[ -z "${key:-}" || "$key" =~ ^# ]] && continue
	case "$key" in
	MEMEX_REPO) MEMEX_REPO="$value" ;;
	MEMEX_SHA) MEMEX_SHA="$value" ;;
	MEMEX_VERSION) MEMEX_VERSION="$value" ;;
	MEMEX_PLUGIN_ID) MEMEX_PLUGIN_ID="$value" ;;
	REVIEWR_REPO) REVIEWR_REPO="$value" ;;
	REVIEWR_SHA) REVIEWR_SHA="$value" ;;
	REVIEWR_VERSION) REVIEWR_VERSION="$value" ;;
	REVIEWR_PLUGIN_ID) REVIEWR_PLUGIN_ID="$value" ;;
	esac
done <"$PIN_FILE"

for name in MEMEX_REPO MEMEX_SHA MEMEX_VERSION MEMEX_PLUGIN_ID REVIEWR_REPO REVIEWR_SHA REVIEWR_VERSION REVIEWR_PLUGIN_ID; do
	if [[ -z "${!name}" ]]; then
		echo "ERROR: ${name} missing from ${PIN_FILE}" >&2
		exit 1
	fi
done

for sha_var in MEMEX_SHA REVIEWR_SHA; do
	if [[ ! "${!sha_var}" =~ ^[0-9a-f]{40}$ ]]; then
		echo "ERROR: ${sha_var} must be a full 40-char commit: ${!sha_var}" >&2
		exit 1
	fi
done

# Conventional Herdr plugin config path (used by dry-run; herdr config-dir is
# authoritative when herdr is available).
default_plugin_config_file() {
	local plugin_id="$1"
	local xdg_config="${XDG_CONFIG_HOME:-${HOME}/.config}"
	printf '%s\n' "${xdg_config}/herdr/plugins/config/${plugin_id}/config.toml"
}

require_herdr() {
	if ! command -v herdr >/dev/null 2>&1; then
		echo "ERROR: herdr not on PATH (activate Home Manager / use HM herdr first)" >&2
		exit 1
	fi
	herdr_bin="$(command -v herdr)"
}

# Strip owned policy keys from the whole file (cleans prior wrong-section appends),
# then upsert key=value into the root table (before the first [header]).
# Preserves unrelated root keys and every [section] block verbatim aside from
# removing owned key lines that wrongly lived there.
upsert_root_toml_key() {
	local config_file="$1"
	local key="$2"
	local value="$3"
	local content="" filtered root rest line in_root
	if [[ -f "$config_file" ]]; then
		content="$(cat "$config_file")"
	fi

	filtered="$(
		printf '%s\n' "$content" | awk -v key="$key" '
			BEGIN { pat = "^[[:space:]]*" key "[[:space:]]*=" }
			$0 ~ pat { next }
			{ print }
		'
	)"

	root=""
	rest=""
	in_root=1
	while IFS= read -r line || [[ -n "${line:-}" ]]; do
		if [[ "$in_root" -eq 1 && "$line" =~ ^\[ ]]; then
			in_root=0
		fi
		if [[ "$in_root" -eq 1 ]]; then
			root+="${line}"$'\n'
		else
			rest+="${line}"$'\n'
		fi
	done <<<"$filtered"

	# Trim trailing blank lines from root before appending the owned key.
	root="$(printf '%s' "$root" | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}')"
	if [[ -n "$root" ]]; then
		printf '%s\n%s = %s\n' "$root" "$key" "$value" >"$config_file"
	else
		printf '%s = %s\n' "$key" "$value" >"$config_file"
	fi
	if [[ -n "$rest" ]]; then
		# Ensure a blank line between root policy and the first [section].
		printf '\n%s' "$rest" >>"$config_file"
	fi
}

write_policy_config() {
	local plugin_id="$1"
	local key="$2"
	local value="$3"
	local config_dir config_file
	if [[ "$DRY_RUN" -eq 1 ]]; then
		config_file="$(default_plugin_config_file "$plugin_id")"
		echo "[dry-run] would upsert root policy in: ${config_file}"
		echo "[dry-run]   ${key} = ${value}"
		return 0
	fi
	config_dir="$("$herdr_bin" plugin config-dir "$plugin_id")"
	config_file="${config_dir}/config.toml"
	mkdir -p "$config_dir"
	upsert_root_toml_key "$config_file" "$key" "$value"
	echo "OK: upserted root policy ${key}=${value} in ${config_file}"
}

# Return 0 if root-level key equals expected value (keys under [sections] ignored).
root_toml_key_equals() {
	local config_file="$1"
	local key="$2"
	local expected="$3"
	local line got
	[[ -f "$config_file" ]] || return 1
	while IFS= read -r line || [[ -n "${line:-}" ]]; do
		[[ "$line" =~ ^\[ ]] && break
		if [[ "$line" =~ ^[[:space:]]*${key}[[:space:]]*=[[:space:]]*([^[:space:]#]+) ]]; then
			got="${BASH_REMATCH[1]}"
			got="${got%\"}"
			got="${got#\"}"
			got="${got%\'}"
			got="${got#\'}"
			[[ "$got" == "$expected" ]] && return 0
			return 1
		fi
	done <"$config_file"
	return 1
}

# Parse `herdr plugin list` for one plugin: require registered + DISABLED +
# github:repo@full-sha (frozen default-off). Expected line shape:
#   - id (name) disabled [github:owner/repo@<40-char-sha>]
plugin_list_entry_ok() {
	local list_out="$1" plugin_id="$2" repo="$3" sha="$4" state
	state="$(plugin_entry_state "$list_out" "$plugin_id" "$repo" "$sha")"
	case "$state" in
	disabled) return 0 ;;
	enabled)
		echo "BAD: ${plugin_id} is enabled; frozen default-off requires disabled" >&2
		echo "HINT: with Herdr running, freeze it: herdr plugin disable ${plugin_id}" >&2
		;;
	pin-mismatch) echo "BAD: ${plugin_id} pin mismatch (want github:${repo}@${sha})" >&2 ;;
	missing) echo "BAD: ${plugin_id} missing from herdr plugin list" >&2 ;;
	*) echo "BAD: ${plugin_id} has ambiguous registry state" >&2 ;;
	esac
	return 1
}

# Parse only exact plugin entry lines; duplicated IDs are ambiguous even if
# their displayed states agree. Ignore descriptions and config paths.
plugin_entry_state() {
	local list_out="$1" plugin_id="$2" repo="$3" sha="$4" line state="missing" count=0
	local expect="[github:${repo}@${sha}]"
	while IFS= read -r line; do
		[[ "$line" == "- ${plugin_id} ("* ]] || continue
		count=$((count + 1))
		if [[ "$line" != *"$expect" ]]; then
			state="pin-mismatch"
		elif [[ "$line" == *") enabled ${expect}" ]]; then
			state="enabled"
		elif [[ "$line" == *") disabled ${expect}" ]]; then
			state="disabled"
		else
			state="unknown"
		fi
	done <<<"$list_out"
	if ((count > 1)); then
		state="unknown"
	fi
	printf '%s\n' "$state"
}

# Fail closed unless the entry is registered at the pinned SHA (enabled or
# disabled). Frozen reconcile never installs, fetches, links or updates: a
# missing, off-pin or ambiguous entry aborts before any write.
require_registered_state() {
	local plugin_id="$1"
	local state="$2"
	case "$state" in
	enabled | disabled)
		return 0
		;;
	missing)
		echo "ERROR: ${plugin_id} is not registered in the Herdr plugin registry; refusing to reconcile (no fetch, no install)" >&2
		echo "HINT: register the pinned revision deliberately with the Herdr CLI, then re-run" >&2
		;;
	pin-mismatch)
		echo "ERROR: ${plugin_id} is registered but not at the pinned SHA; refusing to reconcile" >&2
		echo "HINT: resolve the pin mismatch deliberately with the Herdr CLI, then re-run" >&2
		;;
	*)
		echo "ERROR: ${plugin_id} has ambiguous registry state '${state}'; refusing to reconcile" >&2
		;;
	esac
	exit 1
}

# Freeze one plugin via `herdr plugin disable`. Herdr 0.9.5 mediates
# enable/disable through the running server, so this fails closed with operator
# guidance when no server is running; the registry is left untouched then
# (verified behavior: no partial write on server_not_running).
freeze_plugin() {
	local plugin_id="$1"
	if [[ "$DRY_RUN" -eq 1 ]]; then
		echo "[dry-run] only if enabled: herdr plugin disable ${plugin_id}"
		echo "[dry-run]   (Herdr 0.9.5 enable/disable need a running server)"
		return 0
	fi
	if ! "$herdr_bin" plugin disable "$plugin_id"; then
		echo "ERROR: herdr plugin disable ${plugin_id} failed" >&2
		echo "HINT: Herdr 0.9.5 mediates enable/disable of plugins through the running server." >&2
		echo "HINT: start Herdr once (pinned hooks are flag-gated inert), then re-run this script," >&2
		echo "HINT: or freeze manually in the running cockpit: herdr plugin disable ${plugin_id}" >&2
		exit 1
	fi
	echo "OK: ${plugin_id} disabled (frozen default-off)"
}

check_one_plugin() {
	local list_out="$1"
	local plugin_id="$2"
	local repo="$3"
	local sha="$4"
	local policy_key="$5"
	local policy_value="$6"
	local config_file
	if ! plugin_list_entry_ok "$list_out" "$plugin_id" "$repo" "$sha"; then
		return 1
	fi
	echo "OK: ${plugin_id} registered and disabled at github:${repo}@${sha} (frozen)"
	config_file="$("$herdr_bin" plugin config-dir "$plugin_id")/config.toml"
	if ! root_toml_key_equals "$config_file" "$policy_key" "$policy_value"; then
		echo "BAD: ${plugin_id} root policy ${policy_key}=${policy_value} missing in ${config_file}" >&2
		return 1
	fi
	echo "OK: ${plugin_id} root ${policy_key}=${policy_value}"
	return 0
}

if [[ "$MODE" == "check" ]]; then
	require_herdr
	echo "PIN_FILE=${PIN_FILE}"
	echo "MEMEX=${MEMEX_REPO}@${MEMEX_SHA} (${MEMEX_VERSION}) id=${MEMEX_PLUGIN_ID}"
	echo "REVIEWR=${REVIEWR_REPO}@${REVIEWR_SHA} (${REVIEWR_VERSION}) id=${REVIEWR_PLUGIN_ID}"
	if ! list_out="$("$herdr_bin" plugin list 2>/dev/null)"; then
		echo "ERROR: herdr plugin list failed; cannot verify the registry (no writes)" >&2
		exit 1
	fi
	failed=0
	check_one_plugin "$list_out" "$MEMEX_PLUGIN_ID" "$MEMEX_REPO" "$MEMEX_SHA" \
		"$MEMEX_POLICY_KEY" "$MEMEX_POLICY_VALUE" || failed=1
	check_one_plugin "$list_out" "$REVIEWR_PLUGIN_ID" "$REVIEWR_REPO" "$REVIEWR_SHA" \
		"$REVIEWR_POLICY_KEY" "$REVIEWR_POLICY_VALUE" || failed=1
	if [[ "$failed" -ne 0 ]]; then
		exit 1
	fi
	echo "OK: herdr plugins check"
	exit 0
fi

echo "PIN_FILE=${PIN_FILE}"
echo "MEMEX_SHA=${MEMEX_SHA}"
echo "REVIEWR_SHA=${REVIEWR_SHA}"

if [[ "$DRY_RUN" -eq 1 ]]; then
	if command -v herdr >/dev/null 2>&1; then
		echo "[dry-run] HERDR=$(command -v herdr)"
	else
		echo "[dry-run] HERDR=missing (ok for dry-run; real reconcile would require it)"
	fi
	echo "[dry-run] herdr plugin list (offline registry read)"
	echo "[dry-run] precondition: both plugins registered at the pinned SHAs; missing/off-pin/ambiguous fail closed (no fetch, no install)"
	freeze_plugin "$MEMEX_PLUGIN_ID"
	freeze_plugin "$REVIEWR_PLUGIN_ID"
else
	require_herdr
	if ! list_out="$("$herdr_bin" plugin list 2>/dev/null)"; then
		echo "ERROR: herdr plugin list failed; refusing to reconcile without a readable registry" >&2
		exit 1
	fi
	memex_state="$(plugin_entry_state "$list_out" "$MEMEX_PLUGIN_ID" "$MEMEX_REPO" "$MEMEX_SHA")"
	reviewr_state="$(plugin_entry_state "$list_out" "$REVIEWR_PLUGIN_ID" "$REVIEWR_REPO" "$REVIEWR_SHA")"
	# Fail-closed preconditions before any write: both registrations must
	# exist at the pinned SHA. Frozen reconcile never installs, fetches,
	# links or updates; a missing, off-pin or ambiguous entry aborts here
	# with zero mutations.
	require_registered_state "$MEMEX_PLUGIN_ID" "$memex_state"
	require_registered_state "$REVIEWR_PLUGIN_ID" "$reviewr_state"
	# Freeze only entries that are not already disabled: this keeps an
	# already-frozen reconcile offline-capable, because 0.9.5 enable/disable
	# are server-mediated and would fail closed with no server running.
	if [[ "$memex_state" == "enabled" ]]; then
		freeze_plugin "$MEMEX_PLUGIN_ID"
	fi
	if [[ "$reviewr_state" == "enabled" ]]; then
		freeze_plugin "$REVIEWR_PLUGIN_ID"
	fi
fi

write_policy_config "$MEMEX_PLUGIN_ID" "$MEMEX_POLICY_KEY" "$MEMEX_POLICY_VALUE"
write_policy_config "$REVIEWR_PLUGIN_ID" "$REVIEWR_POLICY_KEY" "$REVIEWR_POLICY_VALUE"

if [[ "$DRY_RUN" -eq 1 ]]; then
	echo "OK: herdr plugins dry-run (frozen default-off)"
	exit 0
fi

# Offline verification: both entries registered, disabled, at the pinned SHA.
verify_out="$("$herdr_bin" plugin list 2>/dev/null || true)"
failed=0
plugin_list_entry_ok "$verify_out" "$MEMEX_PLUGIN_ID" "$MEMEX_REPO" "$MEMEX_SHA" || failed=1
plugin_list_entry_ok "$verify_out" "$REVIEWR_PLUGIN_ID" "$REVIEWR_REPO" "$REVIEWR_SHA" || failed=1
if [[ "$failed" -ne 0 ]]; then
	echo "ERROR: post-reconcile verification failed (frozen default-off)" >&2
	exit 1
fi
echo "OK: herdr plugins reconciled (frozen default-off: both disabled at pinned SHAs)"
