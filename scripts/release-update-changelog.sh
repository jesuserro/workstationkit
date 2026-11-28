#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
	echo "Usage: $0 <tag-name> <new-release-section-file> [changelog-file]" >&2
	exit 2
fi

TAG_NAME="$1"
NEW_RELEASE_FILE="$2"
CHANGELOG_FILE="${3:-CHANGELOG.md}"
DEFAULT_HEADER="# Changelog

Este archivo contiene las últimas 5 releases. Para el historial completo, consulta los archivos en el directorio \`releases/\`."

if [[ ! -f "${NEW_RELEASE_FILE}" ]]; then
	echo "New release section not found: ${NEW_RELEASE_FILE}" >&2
	exit 1
fi

section_tag=$(sed -n 's/^## \[\([^]]*\)\].*/\1/p' "${NEW_RELEASE_FILE}" | head -n 1)
if [[ "${section_tag}" != "${TAG_NAME}" ]]; then
	echo "New release section tag '${section_tag}' does not match '${TAG_NAME}'" >&2
	exit 1
fi

changelog_dir=$(dirname "${CHANGELOG_FILE}")
temporary_dir=$(mktemp -d "${TMPDIR:-/tmp}/release-changelog.XXXXXX")
header_file="${temporary_dir}/header.md"
existing_releases_file="${temporary_dir}/existing-releases.md"
output_file=$(mktemp "${changelog_dir}/.CHANGELOG.tmp.XXXXXX")
trap 'rm -rf -- "${temporary_dir}"; rm -f -- "${output_file}"' EXIT

if [[ -f "${CHANGELOG_FILE}" ]]; then
	awk '
		/^## \[/ { exit }
		{
			lines[NR] = $0
			if ($0 !~ /^[[:space:]]*$/) {
				last_content_line = NR
			}
		}
		END {
			for (line_number = 1; line_number <= last_content_line; line_number++) {
				print lines[line_number]
			}
		}
	' "${CHANGELOG_FILE}" >"${header_file}"
fi

if [[ ! -s "${header_file}" ]]; then
	printf '%s\n' "${DEFAULT_HEADER}" >"${header_file}"
fi

if [[ -f "${CHANGELOG_FILE}" ]]; then
	awk -v target_tag="${TAG_NAME}" -v max_previous=4 '
		function release_tag(heading, remainder, closing_bracket) {
			remainder = substr(heading, 5)
			closing_bracket = index(remainder, "]")
			if (closing_bracket == 0) {
				return ""
			}
			return substr(remainder, 1, closing_bracket - 1)
		}

		/^## \[/ {
			current_tag = release_tag($0)
			keep_section = current_tag != target_tag && kept_sections < max_previous
			if (keep_section) {
				kept_sections++
			}
		}

		keep_section { print }
	' "${CHANGELOG_FILE}" >"${existing_releases_file}"
fi

{
	cat "${header_file}"
	printf '\n\n'
	cat "${NEW_RELEASE_FILE}"
	if [[ -s "${existing_releases_file}" ]]; then
		printf '\n'
		cat "${existing_releases_file}"
	fi
} >"${output_file}"

chmod 0644 "${output_file}"
mv "${output_file}" "${CHANGELOG_FILE}"
