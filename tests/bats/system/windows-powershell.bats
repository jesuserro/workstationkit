#!/usr/bin/env bats
# Static contracts + native PowerShell self-tests for Windows profile helpers.

load '../helpers/common'

setup() {
	setup_temp_dir
	DOTFILES_DIR="$(get_dotfiles_dir)"
	COMMON_PROFILE="${DOTFILES_DIR}/config/windows/profile-common.ps1"
	OMP_THEME="${DOTFILES_DIR}/config/windows/jesus.omp.json"
	WINDOWS_POWERSHELL_PROFILE="${DOTFILES_DIR}/config/windows/WindowsPowerShell_profile.ps1"
	POWERSHELL_PROFILE="${DOTFILES_DIR}/config/windows/Microsoft.PowerShell_profile.ps1"
	PREFER_GH="${DOTFILES_DIR}/config/windows/Prefer-ModernGitHubCliPath.ps1"
	FIXTURE_GH="${DOTFILES_DIR}/tests/fixtures/windows_gh_shadow_sample.json"
}

teardown() {
	teardown_temp_dir
}

require_powershell_interop() {
	command -v powershell.exe >/dev/null 2>&1 || skip "requires powershell.exe accessible from WSL"
	command -v wslpath >/dev/null 2>&1 || skip "requires wslpath to pass repo paths to powershell.exe"
	run powershell.exe -NoProfile -Command 'exit 0'
	if [[ "$status" -ne 0 ]]; then
		skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
	fi
}

@test "Windows PowerShell source files exist" {
	[[ -f "${COMMON_PROFILE}" ]]
	[[ -f "${OMP_THEME}" ]]
	[[ -f "${WINDOWS_POWERSHELL_PROFILE}" ]]
	[[ -f "${POWERSHELL_PROFILE}" ]]
	[[ -f "${DOTFILES_DIR}/config/windows/Diagnose-GitHubCliShadow.ps1" ]]
	[[ -f "${PREFER_GH}" ]]
}

@test "profile-common does not silently auto-prepend gh Path" {
	# Must not contain the removed ProductVersion auto-prepend block.
	if grep -q 'Get-Command gh -All' "${COMMON_PROFILE}"; then
		echo "profile-common must not auto-probe gh via Get-Command gh -All" >&2
		return 1
	fi
	if grep -q 'ProductVersion' "${COMMON_PROFILE}"; then
		echo "profile-common must not select gh by ProductVersion" >&2
		return 1
	fi
	if grep -Eq '\$env:Path\s*=' "${COMMON_PROFILE}"; then
		echo "profile-common must not assign \$env:Path" >&2
		return 1
	fi
	grep -q 'Prefer-ModernGitHubCliPath.ps1' "${COMMON_PROFILE}"
	grep -q 'ApplyUserPath is refused' "${PREFER_GH}"
	grep -q 'Authenticode' "${PREFER_GH}"
	grep -q 'SelfTest' "${PREFER_GH}"
}

@test "Prefer-ModernGitHubCliPath SelfTest positive and negative contracts" {
	require_powershell_interop
	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$PREFER_GH")" -SelfTest
	echo "$output"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"SelfTest PASSED"* ]]
}

@test "Prefer-ModernGitHubCliPath default and -WhatIf are no-op against fixture" {
	require_powershell_interop
	local win_script win_fixture
	win_script="$(wslpath -w "$PREFER_GH")"
	win_fixture="$(wslpath -w "$FIXTURE_GH")"

	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$win_script" -FixtureJson "$win_fixture"
	echo "$output"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WhatIf:"* ]]
	[[ "$output" != *"Session PATH updated"* ]]

	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$win_script" -FixtureJson "$win_fixture" -WhatIf
	echo "$output"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WhatIf:"* ]]
}

@test "Prefer-ModernGitHubCliPath -ApplySession fixture stub restores Path" {
	require_powershell_interop
	# Runner script keeps Path check in the same process as -ApplySession simulate.
	local runner="${TEST_TEMP_DIR}/prefer-gh-apply-fixture.ps1"
	cat >"$runner" <<'EOF'
param([string]$PreferScript, [string]$FixtureJson)
$ErrorActionPreference = 'Stop'
$before = $env:Path
$out = & $PreferScript -FixtureJson $FixtureJson -ApplySession 2>&1 | Out-String
Write-Output $out
if ($env:Path -ne $before) {
    Write-Output 'PATH_LEAK'
    exit 3
}
Write-Output 'PATH_INTACT'
exit 0
EOF
	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$runner")" \
		-PreferScript "$(wslpath -w "$PREFER_GH")" \
		-FixtureJson "$(wslpath -w "$FIXTURE_GH")"
	echo "$output"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"Session PATH updated (simulated)"* ]]
	[[ "$output" == *"PATH_INTACT"* ]]
	[[ "$output" != *"PATH_LEAK"* ]]
}

@test "Oh My Posh theme is valid schema v4 JSON using options" {
	skip_if_command_missing "python3"

	python3 - "${OMP_THEME}" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    theme = json.load(handle)

assert theme["version"] == 4
assert isinstance(theme["blocks"], list)
assert theme["blocks"]

saw_options = False
for block in theme["blocks"]:
    assert "properties" not in block
    for segment in block.get("segments", []):
        assert "properties" not in segment
        if "options" in segment:
            saw_options = True
            assert isinstance(segment["options"], dict)

assert saw_options
PY
}
