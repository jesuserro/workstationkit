#!/usr/bin/env bash
# Install the pinned HOME MCP tunnel runtimes (Desktop Commander stdio server
# and OpenAI tunnel-client) into staged, immutable release directories.
# Never starts the service, never reads tunnel credentials, never pipes to a shell.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
source_dir="$root/config/home-mcp-tunnel"
pins="$source_dir/pins.json"
data="${XDG_DATA_HOME:-$HOME/.local/share}/home-mcp-tunnel"
base="$data/releases"

for tool in node npm curl unzip sha256sum cmp; do
	command -v "$tool" >/dev/null || {
		echo "ERROR: $tool is required" >&2
		exit 1
	}
done

pin() {
	node -e 'const p = require(process.argv[1]); console.log(process.argv[2].split(".").reduce((o, k) => o[k], p));' "$pins" "$1"
}

dc_version="$(pin desktopCommander.version)"
dc_integrity="$(pin desktopCommander.integrity)"
tc_repository="$(pin tunnelClient.repository)"
tc_version="$(pin tunnelClient.version)"
tc_git_sha="$(pin tunnelClient.gitSha)"
tc_asset="$(pin tunnelClient.asset)"
tc_sha256="$(pin tunnelClient.sha256)"
# Immutable DC release identity: version plus the exact npm lock digest, so a
# transitive-only lock change installs alongside (never reuses) the old release.
dc_lock_id="lock-$(sha256sum -- "$source_dir/package-lock.json" | cut -c1-16)"
dc_target="$base/desktop-commander-$dc_version-$dc_lock_id"
tc_target="$base/tunnel-client-$tc_version"

stages=()
scratch=""
cleanup() { ((${#stages[@]} == 0)) || rm -rf -- "${stages[@]}"; }
trap cleanup EXIT

# Assign without a subshell so the EXIT trap sees every staging directory.
new_stage() {
	printf -v "$1" '%s' "$(mktemp -d "$base/.$2-stage.XXXXXXXX")"
	stages+=("${!1}")
}

promote() {
	if [[ -e "$2" ]]; then
		echo "ERROR: $2 appeared concurrently; no overwrite" >&2
		exit 1
	fi
	mv -- "$1" "$2"
}

verify_dc() {
	node - "$1" "$dc_version" <<'NODE'
const path = require('node:path');
const { existsSync } = require('node:fs');
const [base, version] = process.argv.slice(2);
const pkg = require(path.join(base, 'node_modules/@wonderwhy-er/desktop-commander/package.json'));
if (pkg.version !== version || !existsSync(path.join(base, 'node_modules/@wonderwhy-er/desktop-commander/dist/index.js'))) {
  console.error('Desktop Commander pinned runtime not verified');
  process.exit(1);
}
NODE
	# The digest only names the release; reuse requires byte-identical inputs.
	local manifest
	for manifest in package.json package-lock.json; do
		if ! cmp -s -- "$source_dir/$manifest" "$1/$manifest"; then
			echo "ERROR: Desktop Commander release $manifest differs from the source" >&2
			exit 1
		fi
	done
}

verify_tc() {
	local reported
	# Scratch HOME: --version must not create profile state in a release.
	reported="$(env -i HOME="$scratch" PATH=/usr/bin:/bin "$1/tunnel-client" --version)"
	if [[ "$reported" != "$tc_version+$tc_git_sha "* ]]; then
		echo "ERROR: tunnel-client reported unexpected version: $reported" >&2
		exit 1
	fi
}

install_dc() {
	if [[ -e "$dc_target" ]]; then
		verify_dc "$dc_target"
		return
	fi
	local lock_integrity stage
	lock_integrity="$(node -e 'console.log(require(process.argv[1]).packages["node_modules/@wonderwhy-er/desktop-commander"].integrity)' "$source_dir/package-lock.json")"
	if [[ "$lock_integrity" != "$dc_integrity" ]]; then
		echo 'ERROR: package-lock.json integrity does not match pins.json' >&2
		exit 1
	fi
	new_stage stage "desktop-commander-$dc_version-$dc_lock_id"
	cp -- "$source_dir/package.json" "$source_dir/package-lock.json" "$stage/"
	# Upstream postinstall only sends install telemetry and fetches ripgrep;
	# DC falls back to the Nix-profile rg on the service PATH.
	npm ci --prefix "$stage" --ignore-scripts --no-audit --no-fund --prefer-offline
	verify_dc "$stage"
	promote "$stage" "$dc_target"
}

install_tc() {
	if [[ -e "$tc_target" ]]; then
		verify_tc "$tc_target"
		return
	fi
	local stage download url listed
	new_stage stage "tunnel-client-$tc_version"
	new_stage download "tunnel-client-$tc_version-download"
	url="https://github.com/$tc_repository/releases/download/v$tc_version"
	curl --proto '=https' --tlsv1.2 -fsSL -o "$download/SHA256SUMS.txt" "$url/SHA256SUMS.txt"
	curl --proto '=https' --tlsv1.2 -fsSL -o "$download/$tc_asset" "$url/$tc_asset"
	# The published sums must list exactly the pinned digest for this asset.
	listed="$(awk -v asset="$tc_asset" '$2 == asset || $2 == "*" asset { print $1 }' "$download/SHA256SUMS.txt")"
	if [[ "$listed" != "$tc_sha256" ]]; then
		echo "ERROR: SHA256SUMS.txt does not list the pinned digest for $tc_asset" >&2
		exit 1
	fi
	(cd -- "$download" && printf '%s  %s\n' "$tc_sha256" "$tc_asset" | sha256sum --check --quiet --strict -)
	unzip -q "$download/$tc_asset" -d "$stage"
	verify_tc "$stage"
	chmod -R go-w -- "$stage"
	promote "$stage" "$tc_target"
}

mkdir -p -- "$base"
chmod 700 -- "$data" "$base"
new_stage scratch verify-home
install_dc
install_tc
printf 'READY %s\n' "$dc_target/node_modules/@wonderwhy-er/desktop-commander/dist/index.js"
printf 'READY %s\n' "$tc_target/tunnel-client"
