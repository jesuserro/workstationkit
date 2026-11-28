#!/usr/bin/env bash
# Verify the sops-nix contract without decrypting or printing secret values.
#
#   secrets-check.sh [--ci]                    repository contract (default)
#   secrets-check.sh --input FILE [--age-key KEY] [--require NAME]...
#                                              structure of a local encrypted input
#   secrets-check.sh --candidate [--root DIR]  public-candidate rules (no real payload)
#
# Structure only: it never decrypts, never authenticates ciphertext, never prints a value.

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"
mode="repo"
ci=0
input=""
age_key=""
required=()

usage() {
	printf 'Usage: %s [--ci] | --input FILE [--age-key KEY] [--require NAME]... | --candidate [--root DIR]\n' "$0" >&2
	exit 2
}

while [[ $# -gt 0 ]]; do
	case "$1" in
	--ci) ci=1 ;;
	--input)
		[[ $# -ge 2 ]] || usage
		mode="input"
		input="$2"
		shift
		;;
	--age-key)
		[[ $# -ge 2 ]] || usage
		age_key="$2"
		shift
		;;
	--require)
		[[ $# -ge 2 ]] || usage
		required+=("$2")
		shift
		;;
	--candidate) mode="candidate" ;;
	--root)
		[[ $# -ge 2 ]] || usage
		repo_root="$(cd "$2" && pwd)"
		shift
		;;
	*) usage ;;
	esac
	shift
done

fail() {
	printf 'FAIL: %s\n' "$*" >&2
	exit 1
}

# The names the profiles declare; nix/modules/secrets.nix is the single source.
declared_names() {
	sed -n '/secretNames = \[/,/\];/p' "${repo_root}/nix/modules/secrets.nix" |
		sed -e '1d' -e '/\];/d' -e 's/[" ]//g' -e '/^$/d'
}

# Structural validation lives in scripts/secrets_input_check.py (PyYAML safe parsing). It is
# structure only: no decryption and no cryptographic authentication. Home Manager activation
# calls it with an exact Nix-pinned interpreter; here SECRETS_CHECK_PYTHON may select one.
check_input() {
	local file="$1" py="${SECRETS_CHECK_PYTHON:-python3}" args=()
	command -v "$py" >/dev/null 2>&1 || fail "no Python interpreter (set SECRETS_CHECK_PYTHON)"
	"$py" -s -c 'import yaml' 2>/dev/null || fail "PyYAML is not importable by ${py} (use the dev shell: nix develop)"
	args=(--input "$file")
	[[ -z "$age_key" ]] || args+=(--age-key "$age_key")
	for name in "${required[@]}"; do args+=(--require "$name"); done
	"$py" -s "${script_dir}/secrets_input_check.py" "${args[@]}" || exit 1
}

case "$mode" in
input)
	check_input "$input"
	;;
candidate)
	# The public candidate carries no real encrypted payload and no real recipients.
	[[ ! -e "${repo_root}/secrets.sops.yaml" ]] || fail "secrets.sops.yaml must not ship in the public candidate"
	if [[ -e "${repo_root}/.sops.yaml" ]] && grep -Eq 'age1[0-9a-z]{50,}' "${repo_root}/.sops.yaml"; then
		fail ".sops.yaml carries a real-looking Age recipient"
	fi
	[[ -n "$(declared_names)" ]] || fail "no declared secret names in nix/modules/secrets.nix"
	printf 'OK public-candidate secret rules hold (no encrypted payload, no real recipient).\n'
	;;
*)
	test -f "${repo_root}/.sops.yaml.example" || fail ".sops.yaml.example is missing"
	grep -q 'sops-nix.homeManagerModules.sops' "${repo_root}/flake.nix"
	grep -q 'age.keyFile' "${repo_root}/nix/modules/secrets.nix"
	[[ -n "$(declared_names)" ]] || fail "no declared secret names in nix/modules/secrets.nix"
	if [[ -f "${repo_root}/secrets.sops.yaml" ]]; then
		check_input "${repo_root}/secrets.sops.yaml"
	else
		printf 'INFO no in-tree encrypted file (credential-free source); profiles read the local input.\n'
	fi
	if [[ "$ci" -eq 0 ]]; then
		key_file="${XDG_CONFIG_HOME:-$HOME/.config}/sops/age/keys.txt"
		if [[ ! -r "$key_file" ]]; then
			printf 'MISSING Age identity: %s\n' "$key_file" >&2
			exit 1
		fi
		printf 'OK Age identity is readable; values were not decrypted or printed.\n'
	else
		printf 'OK sops-nix declarations are present.\n'
	fi
	;;
esac
