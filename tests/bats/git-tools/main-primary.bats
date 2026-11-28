#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	GITCONFIG="${DOTFILES_DIR}/config/home/gitconfig"
	setup_temp_dir
}

teardown() {
	teardown_temp_dir
}

@test "gitconfig does not publish removed Gitflow aliases" {
	local alias_name
	for alias_name in \
		merge-cleanup start-feature feat feat-help pr pr-help rel rel-help \
		rel-resolve rel-resolve-help workflow; do
		run git config --file "$GITCONFIG" --get "alias.${alias_name}"
		[[ "$status" -eq 1 ]]
	done
}

@test "legacy Gitflow runtime and active support files are absent" {
	local relative_path
	for relative_path in \
		scripts/git_start_feature.sh scripts/git_start_feature.md \
		scripts/git_feat.sh scripts/git_feat.md \
		scripts/git_rel.sh scripts/git_rel.md scripts/git_rel_resolve.sh \
		scripts/git_workflow.sh scripts/git_merge_cleanup.sh \
		scripts/git_flow_policy_print.sh scripts/lib/git_flow_policy.sh \
		scripts/git_pr.sh scripts/git_pr.md \
		docs/GIT_FLOW_POLICY.md docs/GIT_REL_INCIDENT.md \
		docs/examples/git-flow-policy.env \
		docs/examples/dotfiles-legacy-git-flow-policy.env \
		ai/assets/skills/git/git-rel-troubleshooting/SKILL.md; do
		[[ ! -e "${DOTFILES_DIR}/${relative_path}" ]]
	done
}

@test "comparison helpers default to main" {
	local repo="${TEST_TEMP_DIR}/repo"
	create_git_repo "$repo"
	git -C "$repo" branch -M main
	git -C "$repo" checkout -q -b feature/example
	printf 'feature\n' >"${repo}/feature.txt"
	git -C "$repo" add feature.txt
	git -C "$repo" commit -q -m "feat: example"

	run bash -c "cd '$repo' && '$DOTFILES_DIR/scripts/git_prettylog.sh'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"Historial de commits desde main"* ]]

	run bash -c "cd '$repo' && '$DOTFILES_DIR/scripts/git_diffstat.sh'"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"Estadísticas de cambios desde main"* ]]

	run bash -c "cd '$repo' && '$DOTFILES_DIR/scripts/git_branch_changelog.sh'"
	[[ "$status" -eq 0 ]]
	grep -q '^\*\*Rama base:\*\* main' "${repo}/releases/branch_feature_example.md"
}

@test "comparison helpers accept only one explicit base" {
	run bash "${DOTFILES_DIR}/scripts/git_prettylog.sh" main extra
	[ "$status" -eq 1 ]
	[[ "$output" == *"Argumento desconocido: extra"* ]]

	run bash "${DOTFILES_DIR}/scripts/git_diffstat.sh" main extra
	[ "$status" -eq 1 ]
	[[ "$output" == *"Argumento desconocido: extra"* ]]
}

@test "inline comparison aliases and branch cleaners use main" {
	[[ "$(git config --file "$GITCONFIG" --get alias.prettysince)" == *'base=${1:-main}'* ]]
	[[ "$(git config --file "$GITCONFIG" --get alias.prettyuntil)" == *'base=${1:-main}'* ]]

	local clean_alias
	for clean_alias in cleanBranches gclean; do
		local value
		value="$(git config --file "$GITCONFIG" --get "alias.${clean_alias}")"
		[[ "$value" == *main* ]]
		[[ "$value" != *dev* ]]
	done

	grep -q '^BASE_BRANCH="main"$' "${DOTFILES_DIR}/scripts/git_clean_branches.sh"
	run grep -q '"dev"' "${DOTFILES_DIR}/scripts/git_clean_branches.sh"
	[[ "$status" -eq 1 ]]
}
