#!/usr/bin/env bash
# Shared gitleaks helpers for working-tree secret scans.
#
# Scope is Git-visible content only: tracked files plus non-ignored untracked
# files (`git ls-files --cached` / `--others --exclude-standard`). Ignored
# runtime caches such as `.gitnexus/` are never staged or traversed.

list_git_visible_files() {
	local repo="$1"

	{
		git -C "${repo}" ls-files --cached
		git -C "${repo}" ls-files --others --exclude-standard
	} | sort -u
}

# _emit_existing_nul_paths
# Read NUL-delimited relative paths on stdin; emit only those that exist in CWD.
# Skips index entries whose working-tree path was deleted (still --cached) so tar
# never receives a nonexistent path.
_emit_existing_nul_paths() {
	local path
	while IFS= read -r -d '' path; do
		[[ -n "${path}" ]] || continue
		# -e covers existing files/dirs; -L keeps broken symlinks scannable.
		[[ -e "${path}" || -L "${path}" ]] || continue
		printf '%s\0' "${path}"
	done
}

# stage_git_visible_tree REPO DEST
# Materialize git-visible paths into DEST via tar (tracked + non-ignored untracked).
# Tracked-but-deleted working-tree paths are omitted (index still lists them).
stage_git_visible_tree() {
	local repo="$1"
	local dest="$2"

	mkdir -p "${dest}"

	# tar is much faster than a per-file hardlink loop for hundreds of paths.
	# An empty path list yields an empty archive and leaves DEST empty.
	(
		cd "${repo}" || exit 1
		{
			git ls-files -z --cached
			git ls-files -z --others --exclude-standard
		} | sort -zu | _emit_existing_nul_paths | tar --null -T - -cf - | tar -C "${dest}" -xf -
	)
}

# git_visible_scope_stats REPO
# Print "files=<n> bytes=<n>" for deterministic scope comparisons.
git_visible_scope_stats() {
	local repo="$1"
	local files=0
	local bytes=0
	local rel src

	while IFS= read -r rel; do
		[[ -n "${rel}" ]] || continue
		src="${repo}/${rel}"
		[[ -f "${src}" && ! -L "${src}" ]] || continue
		files=$((files + 1))
		bytes=$((bytes + $(wc -c <"${src}")))
	done < <(list_git_visible_files "${repo}")

	printf 'files=%s bytes=%s\n' "${files}" "${bytes}"
}

# run_gitleaks_working_tree_scan REPO [SCAN_ROOT]
# Stage git-visible files and run gitleaks --no-git against the stage.
# When SCAN_ROOT is omitted, a temporary directory is created and removed.
run_gitleaks_working_tree_scan() {
	local repo="$1"
	local scan_root="${2:-}"
	local cleanup=0
	local config="${repo}/.gitleaks.toml"
	local status=0
	local -a args

	if [[ -z "${scan_root}" ]]; then
		scan_root="$(mktemp -d "${TMPDIR:-/tmp}/gitleaks-git-visible.XXXXXX")"
		cleanup=1
	else
		mkdir -p "${scan_root}"
	fi

	stage_git_visible_tree "${repo}" "${scan_root}"

	args=(detect --source "${scan_root}" --no-git --redact --no-banner)
	if [[ -f "${config}" ]]; then
		args+=(-c "${config}")
	fi

	gitleaks "${args[@]}" || status=$?

	if [[ "${cleanup}" -eq 1 ]]; then
		rm -rf "${scan_root}"
	fi

	return "${status}"
}
