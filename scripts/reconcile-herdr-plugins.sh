#!/usr/bin/env bash
# Reconcile pinned Herdr plugins for WorkstationKit compatibility review (Memex + herdr-reviewr).
# Dotfiles owns pins/policy/install-verify; Herdr owns plugin config/state dirs.
# Does not modify FM_HOME, credentials, sessions, locks, or cockpit hooks.
# Prefer PATH memex (Nix/HM) so nicosuave/memex install.sh does not download.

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

# Owned root-level policy keys (never placed under a [section]).
MEMEX_POLICY_KEY="index_on_startup"
MEMEX_POLICY_VALUE="false"
REVIEWR_POLICY_KEY="auto_open"
REVIEWR_POLICY_VALUE="false"

usage() {
	cat <<'EOF'
Usage: reconcile-herdr-plugins.sh [--check] [--dry-run]

  --check     Verify installed plugins match config/herdr-plugins-pin (no writes)
              Requires herdr on PATH. Checks enabled + github:repo@full-SHA +
              root-level policy keys in each plugin config.toml.
  --dry-run   Print intended install/config actions without mutating Herdr.
              Does not require herdr or memex on PATH.

Policy applied on reconcile (root-level keys in Herdr plugin config.toml):
  nicosuave.memex:     index_on_startup = false
  persiyanov.reviewr:  auto_open = false

Real reconcile (neither flag) requires: herdr on PATH, and memex on PATH for
Memex plugin PATH-reuse.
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

# Parse `herdr plugin list` for one plugin: require enabled + github:repo@fullsha.
# Expected line shape:
#   - id (name) enabled [github:owner/repo@<40-char-sha>]
plugin_list_entry_ok() {
	local list_out="$1"
	local plugin_id="$2"
	local repo="$3"
	local sha="$4"
	local line
	local expect="[github:${repo}@${sha}]"
	while IFS= read -r line; do
		[[ "$line" == *"$plugin_id"* ]] || continue
		if [[ "$line" == *" disabled "* ]]; then
			echo "BAD: ${plugin_id} is disabled: ${line}" >&2
			return 1
		fi
		if [[ "$line" != *" enabled "* ]]; then
			echo "BAD: ${plugin_id} not enabled in: ${line}" >&2
			return 1
		fi
		if [[ "$line" != *"$expect"* ]]; then
			echo "BAD: ${plugin_id} pin mismatch (want ${expect}) in: ${line}" >&2
			return 1
		fi
		return 0
	done <<<"$list_out"
	echo "BAD: ${plugin_id} missing from herdr plugin list" >&2
	return 1
}

install_plugin() {
	local repo="$1"
	local sha="$2"
	local plugin_id="$3"
	if [[ "$DRY_RUN" -eq 1 ]]; then
		echo "[dry-run] herdr plugin install ${repo} --ref ${sha} --yes"
		return 0
	fi
	echo "Installing ${plugin_id} from ${repo} @ ${sha}"
	"$herdr_bin" plugin install --ref "$sha" --yes "$repo"
}

check_memex_path() {
	if ! command -v memex >/dev/null 2>&1; then
		echo "ERROR: memex not on PATH; install via Home Manager before Memex plugin reconcile" >&2
		echo "HINT: make home-build NIX_HOME_PROFILE=jesus@home-wsl && inspect result/home-path/bin/memex" >&2
		exit 1
	fi
	local memex_bin
	memex_bin="$(command -v memex)"
	if [[ "$memex_bin" != /nix/store/* && "$memex_bin" != */.nix-profile/bin/memex && "$memex_bin" != */result/*/bin/memex && "$memex_bin" != */home-path/bin/memex ]]; then
		echo "WARN: memex at ${memex_bin} is not clearly Nix-owned; plugin install may still PATH-reuse it" >&2
	fi
	if ! memex --version >/dev/null 2>&1; then
		echo "ERROR: memex --version failed at ${memex_bin}" >&2
		exit 1
	fi
	if ! memex sessions --limit 0 >/dev/null 2>&1; then
		echo "ERROR: memex on PATH does not speak the herdr sessions surface; refusing plugin install that would download a second binary" >&2
		exit 1
	fi
	echo "OK: Nix/PATH memex ready ($(memex --version 2>/dev/null | head -n1)) at ${memex_bin}"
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
	echo "OK: ${plugin_id} enabled at github:${repo}@${sha}"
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
	list_out="$("$herdr_bin" plugin list 2>/dev/null || true)"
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
	if command -v memex >/dev/null 2>&1; then
		echo "[dry-run] MEMEX=$(command -v memex)"
	else
		echo "[dry-run] MEMEX=missing (ok for dry-run; real reconcile would require it)"
	fi
else
	require_herdr
	check_memex_path
fi

install_plugin "$MEMEX_REPO" "$MEMEX_SHA" "$MEMEX_PLUGIN_ID"
install_plugin "$REVIEWR_REPO" "$REVIEWR_SHA" "$REVIEWR_PLUGIN_ID"

write_policy_config "$MEMEX_PLUGIN_ID" "$MEMEX_POLICY_KEY" "$MEMEX_POLICY_VALUE"
write_policy_config "$REVIEWR_PLUGIN_ID" "$REVIEWR_POLICY_KEY" "$REVIEWR_POLICY_VALUE"

if [[ "$DRY_RUN" -eq 1 ]]; then
	echo "OK: herdr plugins dry-run"
	exit 0
fi

"$herdr_bin" plugin list
"$herdr_bin" plugin action list --plugin "$MEMEX_PLUGIN_ID" >/dev/null
"$herdr_bin" plugin action list --plugin "$REVIEWR_PLUGIN_ID" >/dev/null
echo "OK: herdr plugins reconciled"
