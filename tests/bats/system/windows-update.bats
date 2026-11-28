#!/usr/bin/env bats

setup() {
	load '../helpers/common'
	DOTFILES_DIR="$(cd "${BATS_TEST_DIRNAME}/../../.." && pwd)"
	WINGET_FIXTURES="${DOTFILES_DIR}/tests/fixtures/winget"
	setup_temp_dir
}

@test "winget parser extracts Spanish package failure and success" {
	local log="${TEST_TEMP_DIR}/windows-winget-upgrade.log"
	cat >"$log" <<'EOF'
(1/2) Encontrado Pandoc [JohnMacFarlane.Pandoc] Versión 3.9.0.2
Iniciando la desinstalación de paquete...
Error de desinstalación con el código de salida: 1603

(2/2) Encontrado Microsoft Teams [Microsoft.Teams] Versión 26106.1911.4707.3286
Iniciando instalación de paquete...
Se instaló correctamente. Reinicie la aplicación para completar la actualización.
EOF
	run python3 "${DOTFILES_DIR}/scripts/update/parse-winget-log.py" "$log"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *$'WARN\tWindows\tWinGet package Pandoc [JohnMacFarlane.Pandoc]\tupgrade failed with code 1603'* ]]
	[[ "$output" == *$'OK\tWindows\tWinGet package Microsoft Teams [Microsoft.Teams]\tupdated successfully'* ]]
}

@test "winget parser extracts legacy UTF-16 mojibake package details" {
	local log="${TEST_TEMP_DIR}/legacy-winget.log"
	python3 - "$log" <<'PY'
from pathlib import Path
import sys
text = """(1/2) Encontrado Pandoc [JohnMacFarlane.Pandoc] Versi├│n 3.9.0.2
Iniciando la desinstalaci├│n de paquete...
Error de desinstalaci├│n con el c├│digo de salida: 1603

(2/2) Encontrado Microsoft Teams [Microsoft.Teams] Versi├│n 26106.1911.4707.3286
Iniciando instalaci├│n de paquete...
Se instal├│ correctamente. Reinicie la aplicaci├│n para completar la actualizaci├│n.
"""
Path(sys.argv[1]).write_bytes(text.encode("utf-16"))
PY
	run python3 "${DOTFILES_DIR}/scripts/update/parse-winget-log.py" "$log"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *$'WARN\tWindows\tWinGet package Pandoc [JohnMacFarlane.Pandoc]\tupgrade failed with code 1603'* ]]
	[[ "$output" == *$'OK\tWindows\tWinGet package Microsoft Teams [Microsoft.Teams]\tupdated successfully'* ]]
}

@test "winget parser extracts package details from real binary log fixture when present" {
	local real_log="/mnt/c/Users/jesus/AppData/Local/dotfiles/update-runs/20260523T155942Z-62167/logs/windows-winget-upgrade.log"
	[[ -f "$real_log" ]] || skip "real Windows winget log fixture not present on this host"
	run python3 "${DOTFILES_DIR}/scripts/update/parse-winget-log.py" "$real_log"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *$'WARN\tWindows\tWinGet package Pandoc [JohnMacFarlane.Pandoc]\tupgrade failed with code 1603'* ]]
	[[ "$output" == *$'OK\tWindows\tWinGet package Microsoft Teams [Microsoft.Teams]\tupdated successfully'* ]]
}

@test "winget parser fixtures match expected TSV" {
	local log expected case_name expected_text
	for log in "${WINGET_FIXTURES}"/*.input.txt; do
		case_name="$(basename "$log" .input.txt)"
		expected="${WINGET_FIXTURES}/${case_name}.expected.tsv"
		[[ -f "$expected" ]]
		expected_text="$(awk 'NF {print}' "$expected")"
		run python3 "${DOTFILES_DIR}/scripts/update/parse-winget-log.py" "$log"
		[[ "$status" -eq 0 ]]
		[[ "$output" == "$expected_text" ]]
	done
}

@test "WSL Windows launcher forwards WinGet bridge flags to PowerShell" {
	local fakebin args_file tsv
	fakebin="${TEST_TEMP_DIR}/fakebin"
	args_file="${TEST_TEMP_DIR}/ps-args.txt"
	tsv="${TEST_TEMP_DIR}/retry.tsv"
	mkdir -p "$fakebin"
	: >"$tsv"
	cat >"${fakebin}/wslpath" <<'EOF'
#!/bin/sh
printf 'W:%s\n' "$2"
EOF
	cat >"${fakebin}/powershell.exe" <<'EOF'
#!/bin/sh
printf '%s\n' "$@" >"${FAKE_PS_ARGS_FILE}"
EOF
	chmod +x "${fakebin}/wslpath" "${fakebin}/powershell.exe"

	run env PATH="${fakebin}:/usr/bin:/bin" \
		FAKE_PS_ARGS_FILE="$args_file" \
		DOTFILES_UPDATE_RUN_DIR="${TEST_TEMP_DIR}/run" \
		DOTFILES_WINGET_INCLUDE_UNKNOWN=1 \
		DOTFILES_WINGET_SHOW_INVENTORY=1 \
		DOTFILES_WINGET_RETRY_FAILED_FROM_TSV="$tsv" \
		bash "${DOTFILES_DIR}/scripts/update/update-windows.sh"
	[[ "$status" -eq 0 ]]
	[[ -f "$args_file" ]]
	grep -Fxq -- '-IncludeUnknown' "$args_file"
	grep -Fxq -- '-ShowInventory' "$args_file"
	grep -Fxq -- '-RetryFailedFromTsv' "$args_file"
	grep -Fxq -- "W:${tsv}" "$args_file"
}

@test "PowerShell native runner passes arguments to child processes" {
	command -v powershell.exe >/dev/null 2>&1 || skip "requires powershell.exe accessible from WSL (Windows interop)"
	command -v wslpath >/dev/null 2>&1 || skip "requires wslpath to pass repo paths to powershell.exe"
	run powershell.exe -NoProfile -Command 'exit 0'
	if [[ "$status" -ne 0 ]]; then
		skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
	fi
	run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "${DOTFILES_DIR}/scripts/update/update-windows.ps1")" -SelfTestNativeArguments
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"source"* ]]
	[[ "$output" == *"update"* ]]
	[[ "$output" == *"value with spaces"* ]]
	[[ "$output" == *'quote"inside'* ]]
	[[ "$output" == *"--status"* ]]
	[[ "$output" == *"OK native argument self-test passed"* ]]
}

@test "PowerShell WinGet package parser self-test uses fixtures without running WinGet" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-package-selftest"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetPackageResults
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetPackageResults
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"OK english-success"* ]]
	[[ "$output" == *"OK english-failure"* ]]
	[[ "$output" == *"OK spanish-mixed"* ]]
	[[ "$output" == *"OK unknown"* ]]
	[[ "$output" == *"OK WinGet package parser self-test passed"* ]]
	[[ "$output" != *"==> WinGet sources"* ]]
	[[ "$output" != *"Dotfiles Windows update"$'\n'* ]]
	grep -q $'OK\tWindows\tWinGet package parser self-test\tfixtures matched' "${run_dir}/windows-results.tsv"
}

@test "PowerShell WinGet package workflow self-test covers TSV retry helpers" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-workflow-selftest"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetPackageWorkflow
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetPackageWorkflow
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"OK WinGet package workflow self-test passed"* ]]
	grep -q $'OK\tWindows\tWinGet package workflow self-test\tpackage workflow helpers passed' "${run_dir}/windows-results.tsv"
	grep -q $'package_id\tpackage_name\tversion_before\tversion_target\tversion_after\tstatus\texit_code\tduration_seconds\tlog_path\tmessage' "${run_dir}/windows-winget-results.tsv"
	grep -q $'JohnMacFarlane.Pandoc\tPandoc\t3.7.0\t3.8.0\t\tFAIL\t1618' "${run_dir}/windows-winget-results.tsv"
}

@test "PowerShell MSI/MSIX HOLD self-test pins 7.6 without claiming update or suppressing other FAIL" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-powershell-msi-msix-hold"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestPowerShellMsiMsixHold
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestPowerShellMsiMsixHold
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"OK PowerShell MSI/MSIX HOLD self-test passed"* ]]
	[[ "$output" == *"evidence identity"* ]]
	grep -q $'OK\tWindows\tPowerShell MSI/MSIX HOLD self-test\t' "${run_dir}/windows-results.tsv"
	grep -q $'Microsoft.PowerShell\tPowerShell\t7.6.10\t7.7.0\t7.6.10\tHOLD\t' "${run_dir}/windows-winget-results.tsv"
	grep -q $'JohnMacFarlane.Pandoc\tPandoc\t3.7.0\t3.8.0\t\tFAIL\t1618' "${run_dir}/windows-winget-results.tsv"
}

@test "PowerShell WinGet ambiguous verification never records target as observed version" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-ambiguous-verification"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetAmbiguousVerification
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetAmbiguousVerification
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"OK WinGet ambiguous verification self-test passed"* ]]
	grep -q $'Anysphere.Cursor\tCursor\t1.0\t2.0\t\tWARN\t0' "${run_dir}/windows-winget-results.tsv"
	grep -q $'Cursor\tAnysphere.Cursor\t1.0\t\twarn' "${run_dir}/windows-winget-snapshot.tsv"
}

@test "PowerShell WinGet inventory classifies coverage without selecting unknown versions by default" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-inventory-selftest"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetInventory
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetInventory
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WinGet coverage"* ]]
	[[ "$output" == *"Inventory: "* ]]
	[[ "$output" == *"WinGet managed apps"* ]]
	[[ "$output" != *"Tracked tools"* ]]
	[[ "$output" != *$'\nLoose App\t'* ]]
	[[ "$output" == *"Duplicate package ids:"* ]]
	printf '%s\n' "$output" | grep -Eq 'Pandoc[[:space:]]+JohnMacFarlane\.Pandoc[[:space:]]+3\.10[[:space:]]+3\.10[[:space:]]+unchanged'
	grep -q $'package_id\tpackage_name\tinstalled_version\tavailable_version\tsource\tcoverage_status\tupdate_selected\tduplicate_count\tmessage' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'JohnMacFarlane.Pandoc\tPandoc\t3.10\t\twinget\tcovered-no-update\tfalse\t1' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'GitHub.cli\tGitHub CLI\t2.94.0\t2.95.0\twinget\tupgradeable\ttrue\t2' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'GitHub.cli\tGitHub CLI Preview\t2.94.0\t2.95.0\twinget\tupgradeable\ttrue\t2' "${run_dir}/windows-winget-inventory.tsv"
	grep -q 'multiple installed entries share the same WinGet package id' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'Anysphere.Cursor\tCursor\t3.7.27\t3.8.0\twinget\tunknown-version\tfalse\t1' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'\tLoose App\t1.0\t\t\tambiguous-or-unmanaged\tfalse\t1' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'tool\tpackage_id\tversion_before\tversion_after\tresult' "${run_dir}/windows-winget-snapshot.tsv"
	grep -q $'Cursor\tAnysphere.Cursor\t3.7.27\t3.7.27\tunchanged' "${run_dir}/windows-winget-snapshot.tsv"
	for file in windows-winget-inventory.tsv windows-winget-snapshot.tsv windows-winget-results.tsv; do
		[[ "$(xxd -p -l 3 "${run_dir}/${file}")" != "efbbbf" ]]
	done
}

@test "PowerShell WinGet ShowInventory remains accepted for managed apps output" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-inventory-show"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetInventory -ShowInventory
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetInventory -ShowInventory
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WinGet managed apps"* ]]
	[[ "$output" == *"Package"* ]]
	[[ "$output" == *"Before"* ]]
	[[ "$output" == *"After"* ]]
	[[ "$output" == *"Result"* ]]
	printf '%s\n' "$output" | grep -Eq 'Pandoc[[:space:]]+JohnMacFarlane\.Pandoc[[:space:]]+3\.10[[:space:]]+3\.10[[:space:]]+unchanged'
	printf '%s\n' "$output" | grep -Eq 'GitHub CLI[[:space:]]+GitHub\.cli[[:space:]]+2\.94\.0[[:space:]]+unknown/not verified[[:space:]]+ambiguous'
	printf '%s\n' "$output" | grep -Eq 'Failing Tool[[:space:]]+Example\.FailingTool[[:space:]]+1\.0[[:space:]]+1\.0[[:space:]]+failed'
	printf '%s\n' "$output" | grep -Eq 'Cursor[[:space:]]+Anysphere\.Cursor[[:space:]]+3\.7\.27[[:space:]]+3\.7\.27[[:space:]]+unknown-version'
	[[ "$output" != *"Loose App"* ]]
	[[ "$output" != *"ambiguous-or-unmanaged"* ]]
}

@test "PowerShell WinGet inventory selects unknown versions only with IncludeUnknown" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-inventory-include-unknown"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetInventory -IncludeUnknown
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetInventory -IncludeUnknown
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	grep -q $'Anysphere.Cursor\tCursor\t3.7.27\t3.8.0\twinget\tunknown-version\ttrue\t1' "${run_dir}/windows-winget-inventory.tsv"
	grep -q $'Cursor\tAnysphere.Cursor\t3.7.27\t3.8.0\tpending' "${run_dir}/windows-winget-snapshot.tsv"
}

@test "PowerShell WinGet verbose inventory can show inventory preview" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-inventory-verbose"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetInventory -Verbose
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetInventory -Verbose
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WinGet inventory preview"* ]]
	[[ "$output" == *"Loose App"* ]]
}

@test "PowerShell WinGet quiet presentation hides empty plan and full log paths" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-presentation-empty"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetPresentationNoPackages
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetPresentationNoPackages
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"==> WinGet"* ]]
	[[ "$output" == *"OK sources updated in 3s"* ]]
	[[ "$output" == *"OK no packages to upgrade in 4s"* ]]
	[[ "$output" == *"==> Summary"* ]]
	[[ "$output" == *"WinGet: no packages to upgrade"* ]]
	[[ "$output" == *"Logs: "* ]]
	[[ "$output" != *"WinGet upgrade plan"* ]]
	[[ "$output" != *"0 packages will be upgraded"* ]]
	[[ "$output" != *"Full log:"* ]]
	[[ "$output" != *"Full WinGet source log:"* ]]
	[[ "$output" != *"Full WinGet package list log:"* ]]
	[[ "$(wc -l <"${run_dir}/windows-winget-results.tsv")" -eq 1 ]]
	grep -q $'package_id\tpackage_name\tversion_before\tversion_target\tversion_after\tstatus\texit_code\tduration_seconds\tlog_path\tmessage' "${run_dir}/windows-winget-results.tsv"
	[[ "$(xxd -p -l 3 "${run_dir}/windows-winget-results.tsv")" != "efbbbf" ]]
}

@test "PowerShell WinGet verbose presentation may show detailed log paths" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-presentation-verbose"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetPresentationNoPackages -Verbose
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetPresentationNoPackages -Verbose
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"windows-winget-source.log"* ]]
	[[ "$output" == *"windows-winget-list.log"* ]]
}

@test "PowerShell WinGet warning presentation shows failed package log and retry command" {
	local ps1="${DOTFILES_DIR}/scripts/update/update-windows.ps1"
	local run_dir="${TEST_TEMP_DIR}/winget-presentation-warnings"
	if command -v powershell.exe >/dev/null 2>&1 && command -v wslpath >/dev/null 2>&1; then
		run powershell.exe -NoProfile -Command 'exit 0'
		if [[ "$status" -ne 0 ]]; then
			skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
		fi
		run powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestWinGetPresentationWarnings
	elif command -v pwsh >/dev/null 2>&1; then
		run pwsh -NoProfile -File "$ps1" -RunDir "$run_dir" -SelfTestWinGetPresentationWarnings
	else
		skip "requires powershell.exe or pwsh"
	fi
	[[ "$status" -eq 1 ]]
	[[ "$output" == *"Plan:"* ]]
	[[ "$output" == *"Upgrading:"* ]]
	[[ "$output" == *"WARN failed exit 1618; log:"* ]]
	[[ "$output" == *"FAIL Windows update completed with failures"* ]]
	[[ "$output" == *"WinGet: FAIL (exit=1)"* ]]
	[[ "$output" == *"1 updated, 1 failed"* ]]
	[[ "$output" == *"inspect package evidence"* ]]
	[[ "$output" == *"Failed:"* ]]
	[[ "$output" == *"Pandoc [JohnMacFarlane.Pandoc] exit 1618"* ]]
	[[ "$output" == *"Retry:"* ]]
	[[ "$output" == *"RetryFailedFromTsv"* ]]
	[[ "$output" == *"Logs: "* ]]
}

@test "PowerShell live native runner writes output before child exits and preserves WARN result" {
	command -v powershell.exe >/dev/null 2>&1 || skip "requires powershell.exe accessible from WSL (Windows interop)"
	command -v wslpath >/dev/null 2>&1 || skip "requires wslpath to pass repo paths to powershell.exe"
	run powershell.exe -NoProfile -Command 'exit 0'
	if [[ "$status" -ne 0 ]]; then
		skip "powershell.exe is present but not runnable in this environment (WSL interop unavailable; status=$status)"
	fi

	local run_dir="${TEST_TEMP_DIR}/live-run"
	local output_file="${TEST_TEMP_DIR}/live-output.txt"
	powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "${DOTFILES_DIR}/scripts/update/update-windows.ps1")" -RunDir "$(wslpath -w "$run_dir")" -SelfTestLiveLogging >"$output_file" 2>&1 &
	local powershell_pid=$!
	local saw_first_line=0
	# WSL/PowerShell cold startup is not the streaming latency contract.
	for _ in $(seq 1 300); do
		if grep -q 'live-first' "$output_file" 2>/dev/null; then
			saw_first_line=1
			break
		fi
		sleep 0.1
	done
	local child_was_running=0
	if kill -0 "$powershell_pid" 2>/dev/null; then child_was_running=1; fi
	# Always reap our fixture process, including a failed startup observation.
	# Do not leave a background fixture running after a failed assertion.
	wait "$powershell_pid"
	[[ "$saw_first_line" -eq 1 ]]
	[[ "$child_was_running" -eq 1 ]]
	grep -q 'Updating 2 packages with WinGet\.\.\.' "$output_file"
	grep -q 'Full log: .*native-live.log' "$output_file"
	grep -q 'WARN Live logging self-test exit 23' "$output_file"
	grep -q 'live-second' "$output_file"
	grep -q 'live-first' "${run_dir}/logs/native-live.log"
	grep -q 'live-second' "${run_dir}/logs/native-live.log"
	grep -q $'WARN\tWindows\tLive logging self-test\texit 23' "${run_dir}/windows-results.tsv"
}

@test "winget parser degrades cleanly for unknown log format" {
	local log="${TEST_TEMP_DIR}/unknown-winget.log"
	echo "unrecognized winget output" >"$log"
	run python3 "${DOTFILES_DIR}/scripts/update/parse-winget-log.py" "$log"
	[[ "$status" -eq 0 ]]
	[[ -z "$output" ]]
}
