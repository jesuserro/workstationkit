#!/usr/bin/env bats
# Release CHANGELOG retention: new section plus at most four prior releases.

load '../helpers/common'

setup() {
	setup_temp_dir
	DOTFILES_DIR="$(get_dotfiles_dir)"
	SCRIPT="${DOTFILES_DIR}/scripts/release-update-changelog.sh"
	CHANGELOG_FILE="${TEST_TEMP_DIR}/CHANGELOG.md"
	NEW_RELEASE_FILE="${TEST_TEMP_DIR}/new-release.md"
}

teardown() {
	teardown_temp_dir
}

write_changelog() {
	{
		printf '# Changelog\n\nRecent releases.\n'
		for tag in "$@"; do
			printf '\n## [%s] - 2026-01-01\n\ncontent for %s\n' "$tag" "$tag"
		done
	} >"${CHANGELOG_FILE}"
}

write_new_release() {
	local tag="$1"
	local content="${2:-content for ${tag}}"
	printf '## [%s] - 2026-09-18\n\n%s\n' "$tag" "$content" >"${NEW_RELEASE_FILE}"
}

release_tags() {
	sed -n 's/^## \[\([^]]*\)\].*/\1/p' "${CHANGELOG_FILE}"
}

@test "a new release preserves all existing releases below the five-release limit" {
	write_changelog v0.1.0 v2026.x v2025.x
	write_new_release v0.2.0

	run bash "${SCRIPT}" v0.2.0 "${NEW_RELEASE_FILE}" "${CHANGELOG_FILE}"

	[[ "${status}" -eq 0 ]]
	[[ "$(release_tags)" == $'v0.2.0\nv0.1.0\nv2026.x\nv2025.x' ]]
}

@test "a new release retains only the four most recent previous releases" {
	write_changelog prev1 prev2 prev3 prev4 prev5
	write_new_release new

	run bash "${SCRIPT}" new "${NEW_RELEASE_FILE}" "${CHANGELOG_FILE}"

	[[ "${status}" -eq 0 ]]
	[[ "$(release_tags)" == $'new\nprev1\nprev2\nprev3\nprev4' ]]
	[[ "$(release_tags | wc -l)" -eq 5 ]]
}

@test "rerunning the same release replaces its prior section without duplication" {
	write_changelog v0.2.0 v0.1.0
	write_new_release v0.2.0 'replacement content'

	run bash "${SCRIPT}" v0.2.0 "${NEW_RELEASE_FILE}" "${CHANGELOG_FILE}"

	[[ "${status}" -eq 0 ]]
	[[ "$(release_tags)" == $'v0.2.0\nv0.1.0' ]]
	[[ "$(grep -c '^## \[v0.2.0\]' "${CHANGELOG_FILE}")" -eq 1 ]]
	grep -q 'replacement content' "${CHANGELOG_FILE}"
	! grep -q 'content for v0.2.0' "${CHANGELOG_FILE}"
}

@test "an unusual historical tag does not displace the previous SemVer release" {
	write_changelog v0.1.0 branch_feature_test-branch-changelog v2025.x
	write_new_release v0.2.0

	run bash "${SCRIPT}" v0.2.0 "${NEW_RELEASE_FILE}" "${CHANGELOG_FILE}"

	[[ "${status}" -eq 0 ]]
	[[ "$(release_tags)" == $'v0.2.0\nv0.1.0\nbranch_feature_test-branch-changelog\nv2025.x' ]]
}
