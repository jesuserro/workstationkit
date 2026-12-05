#!/usr/bin/env bash
set -euo pipefail

DOTFILES_DIR="${DOTFILES_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
SECURITY_ONLINE="${SECURITY_ONLINE:-0}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP_DIR="$(mktemp -d -t agent-validate-changed.XXXXXX)"

cleanup() {
	rm -rf "${TMP_DIR}"
}
trap cleanup EXIT INT TERM

log() {
	printf '==> %s\n' "$*"
}

warn() {
	printf 'WARN: %s\n' "$*" >&2
}

require_cmd() {
	local cmd="$1"
	local install_hint="$2"

	if ! command -v "${cmd}" >/dev/null 2>&1; then
		printf 'Missing validation dependency: %s\n' "${cmd}" >&2
		printf 'Run: %s\n' "${install_hint}" >&2
		return 1
	fi
}

run_yamllint() {
	require_cmd yamllint "nix develop"
	yamllint -s "$@"
}

ensure_actionlint() {
	require_cmd actionlint "nix develop"
}

ensure_osv_scanner() {
	require_cmd osv-scanner "nix develop"
}

# shellcheck source=scripts/lib/osv_scan.sh
source "${SCRIPT_DIR}/lib/osv_scan.sh"
# shellcheck source=scripts/lib/gitleaks_scan.sh
source "${SCRIPT_DIR}/lib/gitleaks_scan.sh"

run_osv_online_scan() {
	if ! has_osv_scan_inputs "${DOTFILES_DIR}"; then
		log "osv-scanner skipped: no supported manifests or lockfiles found"
		return 0
	fi

	ensure_osv_scanner

	log "osv-scanner repository scan (SECURITY_ONLINE=1 strict)"
	if run_osv_repo_scan "${DOTFILES_DIR}" 1; then
		return 0
	fi
	return 1
}

ensure_gitleaks() {
	require_cmd gitleaks "nix develop"
}

run_local_security_scan() {
	ensure_gitleaks

	log "gitleaks working-tree scan (git-visible paths)"
	run_gitleaks_working_tree_scan "${DOTFILES_DIR}" "${TMP_DIR}/gitleaks-git-visible"
}

main() {
	local full_validation=0
	case "$#:${1:-}" in
	0:) ;;
	1:--full) full_validation=1 ;;
	*)
		printf 'Usage: %s [--full]\n' "$0" >&2
		return 2
		;;
	esac
	local base
	base="$(git -C "${DOTFILES_DIR}" rev-parse --verify --end-of-options "${AGENT_VALIDATE_BASE:-HEAD}^{commit}")"
	local changed_file_list="${TMP_DIR}/changed-files"
	local shellcheck_files="${TMP_DIR}/shellcheck-files"
	local zsh_syntax_files="${TMP_DIR}/zsh-syntax-files"
	local shfmt_files="${TMP_DIR}/shfmt-files"
	local yaml_files="${TMP_DIR}/yaml-files"
	local workflow_files="${TMP_DIR}/workflow-files"

	{
		git -C "${DOTFILES_DIR}" diff --name-only --diff-filter=ACMR "${base}" --
		git -C "${DOTFILES_DIR}" ls-files --others --exclude-standard
	} | sort -u >"${changed_file_list}"

	if [[ ! -s "${changed_file_list}" ]]; then
		log "No files changed since ${AGENT_VALIDATE_BASE:-HEAD}"
	else
		log "Changed files"
		sed 's/^/  - /' "${changed_file_list}"
	fi

	: >"${shellcheck_files}"
	: >"${zsh_syntax_files}"
	: >"${shfmt_files}"
	: >"${yaml_files}"
	: >"${workflow_files}"

	while IFS= read -r file; do
		[[ -n "${file}" && -f "${DOTFILES_DIR}/${file}" ]] || continue
		case "${file}" in
		*.tmpl) ;;
		*.sh | *.bash | *.bats | bin/mcp-*-launcher | bin/playwright-docker | local/bin/ai-prompt | local/bin/prompt-*)
			printf '%s\n' "${DOTFILES_DIR}/${file}" >>"${shellcheck_files}"
			;;
		esac
		case "${file}" in
		*.tmpl | *.bats) ;;
		*.sh | *.bash | bin/mcp-*-launcher | bin/playwright-docker | local/bin/ai-prompt | local/bin/prompt-*)
			printf '%s\n' "${DOTFILES_DIR}/${file}" >>"${shfmt_files}"
			;;
		esac
		case "${file}" in
		*.yaml | *.yml | .yamllint)
			printf '%s\n' "${DOTFILES_DIR}/${file}" >>"${yaml_files}"
			;;
		esac
		case "${file}" in
		.github/workflows/*.yaml | .github/workflows/*.yml)
			printf '%s\n' "${DOTFILES_DIR}/${file}" >>"${workflow_files}"
			;;
		esac
	done <"${changed_file_list}"

	if [[ -s "${shellcheck_files}" ]]; then
		require_cmd shellcheck "nix develop"
		log "shellcheck changed shell files"
		xargs shellcheck -x -S warning <"${shellcheck_files}"
	else
		log "shellcheck skipped: no changed shell files"
	fi

	if [[ -s "${zsh_syntax_files}" ]]; then
		require_cmd zsh "nix develop"
		log "zsh syntax changed scripts"
		xargs zsh -n <"${zsh_syntax_files}"
	else
		log "zsh syntax skipped: no changed zsh scripts"
	fi

	if [[ -s "${shfmt_files}" ]]; then
		require_cmd shfmt "nix develop"
		log "shfmt changed shell scripts"
		local shfmt_diff
		shfmt_diff="$(xargs shfmt -d <"${shfmt_files}")"
		if [[ -n "${shfmt_diff}" ]]; then
			printf '%s\n' "${shfmt_diff}"
			printf 'Changed shell scripts are not shfmt-formatted\n' >&2
			return 1
		fi
	else
		log "shfmt skipped: no changed shell scripts"
	fi

	if [[ -s "${yaml_files}" ]]; then
		log "yamllint changed YAML files"
		while IFS= read -r file; do
			run_yamllint "${file}"
		done <"${yaml_files}"
	else
		log "yamllint skipped: no changed YAML files"
	fi

	if [[ -s "${workflow_files}" ]]; then
		ensure_actionlint
		log "actionlint GitHub workflows"
		actionlint -shellcheck= "${DOTFILES_DIR}"/.github/workflows/*.yml
	else
		log "actionlint skipped: no changed GitHub workflows"
	fi

	if grep -Eq '(^|/)(Makefile|[^/]+\.mk)$|^tests/Makefile\.tests$|^install\.mk$' "${changed_file_list}"; then
		log "make database parse check"
		make -C "${DOTFILES_DIR}" -pn >/dev/null
	fi

	if grep -Eq '^(system/packages/|scripts/lib/system_deps\.py|scripts/install-agent-tools\.sh|scripts/install-external\.sh|install\.mk|tests/Makefile\.tests|tests/bats/system/system-deps\.bats)' "${changed_file_list}"; then
		log "dependency-layer bats"
		bats "${DOTFILES_DIR}/tests/bats/system/system-deps.bats"
	fi

	if [[ "${full_validation}" == "1" ]] || grep -Eq '^(ai/runtime/mcp/|ai/assets/mcps/|bin/mcp-|tests/bats/mcp/|tests/bats/system/mcp-manifest\.bats)' "${changed_file_list}"; then
		log "MCP governance"
		make -C "${DOTFILES_DIR}" ai-mcp-governance
	fi

	if grep -Eq '^(ai/runtime/mcp/|ai/assets/mcps/|bin/mcp-|tests/bats/mcp/|tests/bats/system/mcp-manifest\.bats)' "${changed_file_list}"; then
		log "MCP runtime bats"
		bats "${DOTFILES_DIR}/tests/bats/mcp" \
			"${DOTFILES_DIR}/tests/bats/system/mcp-manifest.bats"
	fi

	if [[ "${full_validation}" == "1" ]] || grep -Eq '^(docs/|ai/assets/handoffs/)' "${changed_file_list}"; then
		log "documentation bats (docs and handoffs)"
		make -C "${DOTFILES_DIR}" bats-docs
	fi

	if grep -Eq '^\.githooks/' "${changed_file_list}"; then
		log "git hook bats"
		bats "${DOTFILES_DIR}/tests/bats/git-hooks/hooks.bats"
	fi

	if grep -Eq '^zsh/' "${changed_file_list}"; then
		log "retained zsh behavior bats"
		make -C "${DOTFILES_DIR}" bats-zsh
	fi

	if grep -Eq '^scripts/update/' "${changed_file_list}"; then
		log "update workflow bats"
		bats "${DOTFILES_DIR}/tests/bats/system/windows-update.bats" \
			"${DOTFILES_DIR}/tests/bats/system/node-runtime.bats"
	fi

	if grep -Eq '^(bin/playwright-docker|tests/bats/system/playwright-docker\.bats)' "${changed_file_list}"; then
		log "playwright-docker bats"
		bats "${DOTFILES_DIR}/tests/bats/system/playwright-docker.bats"
	fi

	if grep -Eq '^(docs/SCRIPT_CONVENTIONS\.md|tests/bats/system/dry-run-guard\.bats)' "${changed_file_list}"; then
		log "dry-run convention bats"
		bats "${DOTFILES_DIR}/tests/bats/system/dry-run-guard.bats"
	fi

	if grep -Eq '^(flake\.nix|flake\.lock|nix/)' "${changed_file_list}"; then
		log "Nix flake evaluation"
		nix flake check --no-build "${DOTFILES_DIR}"
	fi

	run_local_security_scan

	if [[ "${SECURITY_ONLINE}" == "1" ]]; then
		run_osv_online_scan
	else
		log "osv-scanner online scan skipped (set SECURITY_ONLINE=1 to enable strict dependency scan)"
	fi

	log "Changed-file agent validation completed"
}

main "$@"
