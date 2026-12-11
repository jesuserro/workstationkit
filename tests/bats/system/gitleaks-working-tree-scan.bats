#!/usr/bin/env bats
# Git-visible gitleaks working-tree scan: ignore caches, keep coverage.

load '../helpers/common'

setup() {
	setup_temp_dir
	DOTFILES_DIR="$(get_dotfiles_dir)"
	# shellcheck source=scripts/lib/gitleaks_scan.sh
	source "${DOTFILES_DIR}/scripts/lib/gitleaks_scan.sh"
	FAKE_REPO="${TEST_TEMP_DIR}/repo"
	SCAN_ROOT="${TEST_TEMP_DIR}/scan-root"
	mkdir -p "${FAKE_REPO}"

	git init -q "${FAKE_REPO}"
	git -C "${FAKE_REPO}" config user.email "test@example.com"
	git -C "${FAKE_REPO}" config user.name "Test User"

	printf '.gitnexus\n' >"${FAKE_REPO}/.gitignore"
	printf 'ok\n' >"${FAKE_REPO}/README.md"
	# Config must extend defaults or gitleaks loads zero rules.
	cat >"${FAKE_REPO}/.gitleaks.toml" <<'EOF'
[extend]
useDefault = true

[allowlist]
description = "Generated local GitNexus index cache"
paths = [
  '''(^|/)\.gitnexus/''',
]
EOF
	git -C "${FAKE_REPO}" add .gitignore README.md .gitleaks.toml
	git -C "${FAKE_REPO}" commit -q -m "initial"
}

teardown() {
	teardown_temp_dir
}

require_gitleaks() {
	if ! command -v gitleaks >/dev/null 2>&1; then
		skip "gitleaks not installed"
	fi
}

make_github_pat() {
	# High-entropy GitHub PAT shape that default gitleaks rules detect.
	python3 - <<'PY'
import secrets
import string

alphabet = string.ascii_letters + string.digits
print("ghp_" + "".join(secrets.choice(alphabet) for _ in range(36)))
PY
}

@test "list_git_visible_files excludes ignored .gitnexus cache" {
	mkdir -p "${FAKE_REPO}/.gitnexus/branches"
	printf 'ignored-cache\n' >"${FAKE_REPO}/.gitnexus/branches/blob.txt"
	printf 'fresh\n' >"${FAKE_REPO}/untracked-ok.txt"

	run list_git_visible_files "${FAKE_REPO}"
	[[ "${status}" -eq 0 ]]
	[[ "${output}" == *'README.md'* ]]
	[[ "${output}" == *'untracked-ok.txt'* ]]
	[[ "${output}" != *'.gitnexus/'* ]]
}

@test "stage_git_visible_tree does not materialize ignored cache paths" {
	mkdir -p "${FAKE_REPO}/.gitnexus/branches"
	printf 'ignored-cache\n' >"${FAKE_REPO}/.gitnexus/branches/blob.txt"
	printf 'fresh\n' >"${FAKE_REPO}/untracked-ok.txt"

	stage_git_visible_tree "${FAKE_REPO}" "${SCAN_ROOT}"
	[[ -f "${SCAN_ROOT}/README.md" ]]
	[[ -f "${SCAN_ROOT}/untracked-ok.txt" ]]
	[[ ! -e "${SCAN_ROOT}/.gitnexus" ]]
}

@test "stage_git_visible_tree skips tracked paths deleted from the working tree" {
	printf 'tracked-then-deleted\n' >"${FAKE_REPO}/soon-gone.txt"
	git -C "${FAKE_REPO}" add soon-gone.txt
	git -C "${FAKE_REPO}" commit -q -m "add soon-gone"
	rm -f "${FAKE_REPO}/soon-gone.txt"
	# Index still lists the path; working tree does not.
	git -C "${FAKE_REPO}" ls-files --cached --error-unmatch soon-gone.txt >/dev/null
	[[ ! -e "${FAKE_REPO}/soon-gone.txt" ]]
	printf 'still-here\n' >"${FAKE_REPO}/untracked-keep.txt"

	run stage_git_visible_tree "${FAKE_REPO}" "${SCAN_ROOT}"
	[[ "${status}" -eq 0 ]]
	[[ -f "${SCAN_ROOT}/README.md" ]]
	[[ -f "${SCAN_ROOT}/untracked-keep.txt" ]]
	[[ ! -e "${SCAN_ROOT}/soon-gone.txt" ]]
	[[ ! -e "${SCAN_ROOT}/.gitnexus" ]]
}

@test "gitleaks working-tree scan ignores secrets under ignored .gitnexus" {
	require_gitleaks
	local pat
	pat="$(make_github_pat)"
	mkdir -p "${FAKE_REPO}/.gitnexus/branches"
	printf '%s\n' "${pat}" >"${FAKE_REPO}/.gitnexus/branches/leak.pat"

	run run_gitleaks_working_tree_scan "${FAKE_REPO}" "${SCAN_ROOT}"
	[[ "${status}" -eq 0 ]]
	[[ ! -e "${SCAN_ROOT}/.gitnexus" ]]
}

@test "gitleaks working-tree scan still detects secrets in relevant untracked files" {
	require_gitleaks
	local pat
	pat="$(make_github_pat)"
	printf '%s\n' "${pat}" >"${FAKE_REPO}/new-secret.pat"

	run run_gitleaks_working_tree_scan "${FAKE_REPO}" "${SCAN_ROOT}"
	[[ "${status}" -ne 0 ]]
	[[ -f "${SCAN_ROOT}/new-secret.pat" ]]
}

@test "gitleaks working-tree scan still detects secrets in tracked files" {
	require_gitleaks
	local pat
	pat="$(make_github_pat)"
	printf '%s\n' "${pat}" >"${FAKE_REPO}/tracked-secret.pat"
	git -C "${FAKE_REPO}" add tracked-secret.pat
	git -C "${FAKE_REPO}" commit -q -m "add tracked secret fixture"

	run run_gitleaks_working_tree_scan "${FAKE_REPO}" "${SCAN_ROOT}"
	[[ "${status}" -ne 0 ]]
	[[ -f "${SCAN_ROOT}/tracked-secret.pat" ]]
}

@test "git-visible scope excludes ignored cache bytes from work count" {
	mkdir -p "${FAKE_REPO}/.gitnexus/branches"
	# ~1 MiB ignored payload must not enter the git-visible byte count.
	python3 - <<PY
from pathlib import Path
Path("${FAKE_REPO}/.gitnexus/branches/blob.bin").write_bytes(b"x" * 1_000_000)
Path("${FAKE_REPO}/small.txt").write_text("hello\n", encoding="utf-8")
PY

	local visible_stats full_bytes
	visible_stats="$(git_visible_scope_stats "${FAKE_REPO}")"
	full_bytes="$(find "${FAKE_REPO}" -path "${FAKE_REPO}/.git" -prune -o -type f -print0 | xargs -0 wc -c | awk 'END{print $1}')"

	[[ "${visible_stats}" == files=* ]]
	[[ "${visible_stats}" == *bytes=* ]]
	# Visible bytes stay far below the ignored megabyte payload.
	local visible_bytes
	visible_bytes="${visible_stats##*bytes=}"
	[[ "${visible_bytes}" -lt 100000 ]]
	[[ "${full_bytes}" -gt 900000 ]]
}

@test "repo .gitleaks.toml extends default rules" {
	run grep -E '^useDefault = true$' "${DOTFILES_DIR}/.gitleaks.toml"
	[[ "${status}" -eq 0 ]]
	run grep -F '(^|/)\.gitnexus/' "${DOTFILES_DIR}/.gitleaks.toml"
	[[ "${status}" -eq 0 ]]
}

@test "repository gitleaks config detects complete stateless GitHub App tokens" {
	require_gitleaks
	local token
	token="ghs_$(printf 'Ab._-%.0s' {1..103})Z"
	printf 'Authorization: Bearer %s\n' "${token}" >"${FAKE_REPO}/installation.txt"
	cp "${DOTFILES_DIR}/.gitleaks.toml" "${FAKE_REPO}/.gitleaks.toml"

	run gitleaks dir --no-banner --config "${FAKE_REPO}/.gitleaks.toml" \
		--report-format json --report-path "${TEST_TEMP_DIR}/report.json" \
		"${FAKE_REPO}/installation.txt"
	[[ "${status}" -eq 1 ]]
	# Inspect only the synthetic report, without echoing the matched value.
	jq -e --arg token "${token}" \
		'any(.[]; .RuleID == "wsk-github-app-installation-token" and .Secret == $token)' \
		"${TEST_TEMP_DIR}/report.json"
}
