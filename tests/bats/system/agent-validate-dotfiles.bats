#!/usr/bin/env bats
# agent-validate-dotfiles: orchestrator contract (read-only gate).

load '../helpers/common'

bats_require_minimum_version 1.5.0

setup() {
	setup_temp_dir
	REAL_DOTFILES="$(get_dotfiles_dir)"
	SCRIPT="${REAL_DOTFILES}/scripts/agent-validate-dotfiles.sh"
	FAKE_REPO="${TEST_TEMP_DIR}/fake-dotfiles"
	FAKE_BIN="${TEST_TEMP_DIR}/bin"
	MAKE_LOG="${TEST_TEMP_DIR}/make.log"
	TOOL_LOG="${TEST_TEMP_DIR}/tool.log"
	mkdir -p "${FAKE_BIN}" "${FAKE_REPO}/scripts"
	: >"${MAKE_LOG}"
	: >"${TOOL_LOG}"

	create_git_repo "${FAKE_REPO}"
	mkdir -p "${FAKE_REPO}/scripts"

	cp "${SCRIPT}" "${FAKE_REPO}/scripts/agent-validate-dotfiles.sh"
	chmod +x "${FAKE_REPO}/scripts/agent-validate-dotfiles.sh"

	cat >"${FAKE_BIN}/make" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >>"${MAKE_LOG}"
exit 0
EOF
	chmod +x "${FAKE_BIN}/make"

	cat >"${FAKE_BIN}/home-manager" <<EOF
#!/usr/bin/env bash
printf 'home-manager %s\n' "\$*" >>"${TOOL_LOG}"
exit 99
EOF
	chmod +x "${FAKE_BIN}/home-manager"

	cat >"${FAKE_REPO}/scripts/agent-validate-changed.sh" <<EOF
#!/usr/bin/env bash
printf 'agent-validate-changed %s\n' "\$*" >>"${TOOL_LOG}"
exit 0
EOF
	chmod +x "${FAKE_REPO}/scripts/agent-validate-changed.sh"
}

teardown() {
	teardown_temp_dir
}

run_orchestrator() {
	run env \
		DOTFILES_DIR="${FAKE_REPO}" \
		PATH="${FAKE_BIN}:${PATH}" \
		bash "${FAKE_REPO}/scripts/agent-validate-dotfiles.sh"
}

@test "agent-validate-dotfiles script exists and is executable" {
	[[ -f "${SCRIPT}" ]]
	[[ -x "${SCRIPT}" ]]
}

@test "agent-validate-dotfiles runs without Home Manager activation or make update" {
	run_orchestrator
	[[ "${status}" -eq 0 ]]
	[[ -f "${MAKE_LOG}" ]]
	run ! grep -Eq '(^|[[:space:]])update([[:space:]]|$)' "${MAKE_LOG}"
	run ! grep -q 'home-manager' "${MAKE_LOG}"
	run ! grep -q 'home-manager' "${TOOL_LOG}"
}

@test "agent-validate-dotfiles orchestrates expected validators" {
	run_orchestrator
	[[ "${status}" -eq 0 ]]
	grep -q 'agent-validate-changed --full' "${TOOL_LOG}"
	run ! grep -q 'ai-mcp-governance\|bats-docs' "${MAKE_LOG}"
	grep -q 'test-pkc' "${MAKE_LOG}"
}

@test "Makefile defines agent-validate audit and full targets" {
	run make -pn -C "${REAL_DOTFILES}"
	[[ "${status}" -eq 0 ]]
	[[ "${output}" == *"agent-validate:"* ]]
	[[ "${output}" == *"agent-validate-audit:"* ]]
	[[ "${output}" == *"agent-validate-full:"* ]]
	[[ "${output}" == *"agent-validate-dotfiles.sh"* ]]
}

@test "agent-validate-audit remains quality-check plus security-check" {
	run make -pn -C "${REAL_DOTFILES}"
	[[ "${status}" -eq 0 ]]
	echo "${output}" | grep '^agent-validate-audit:' | grep -q 'quality-check'
	echo "${output}" | grep '^agent-validate-audit:' | grep -q 'security-check'
}
