#!/usr/bin/env bats

bats_require_minimum_version 1.5.0

setup() {
	load '../helpers/common'
	DOTFILES_DIR="$(cd "${BATS_TEST_DIRNAME}/../../.." && pwd)"
	MAINTENANCE_PS="${DOTFILES_DIR}/scripts/maintenance/manual-windows.ps1"
	MAINTENANCE_FIXTURES="${DOTFILES_DIR}/tests/fixtures/maintenance"
	setup_temp_dir
}

require_powershell_interop() {
	command -v powershell.exe >/dev/null 2>&1 || skip "requires powershell.exe accessible from WSL"
	command -v wslpath >/dev/null 2>&1 || skip "requires wslpath"
	run powershell.exe -NoProfile -Command 'exit 0'
	[[ "$status" -eq 0 ]] || skip "PowerShell interop unavailable"
}

run_simulation() {
	local scenario="$1"
	local state_dir="${TEST_TEMP_DIR}/${scenario}"
	run env NO_COLOR=1 TERM=dumb powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Simulate -Scenario "$scenario" -FixtureRoot "$(wslpath -w "$MAINTENANCE_FIXTURES")" -StateRoot "$(wslpath -w "$state_dir")"
}

@test "maintenance simulation streams seven phases and exports verified ANSI-free report" {
	require_powershell_interop
	run_simulation success
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"[1/7] Tooling baseline"* ]]
	[[ "$output" == *"[2/7] APT"* ]]
	[[ "$output" == *"[6/7] FirstMate"* ]]
	[[ "$output" == *"[7/7] Tooling report"* ]]
	[[ "$output" == *"START  APT"* ]]
	[[ "$output" == *"RUNNING  APT"* ]]
	[[ "$output" == *"PASS  APT"* ]]
	[[ "$output" == *"git | 2.52.0 -> 2.54.0"* ]]
	[[ "$output" == *"codex | 0.146.0 -> 0.162.1"* ]]
	[[ "$output" == *"Cursor [Anysphere.Cursor] | 3.24.18 -> 3.25.0"* ]]
	[[ "$output" == *"FirstMate PIN-FROZEN"* ]]
	[[ "$output" == *"PIN-FROZEN policy"* ]]
	[[ "$output" != *$'\033'* ]]
	# Phased APT deferrals are one benign PASS line, not SKIPPED noise.
	[[ "$output" == *"PASS  APT - PHASED | APT phased updates | 1 deferred"* ]]
	[[ "$output" != *"PHASED libgbm1:amd64"* ]]
	[[ "$output" == *"[APT] 2 detail lines kept in log=<run>/apt.log"* ]]
	# Absolute click target plus readable paths and fallback; no file://~ link.
	[[ "$output" == *"Open:     file://wsl.localhost/Ubuntu/home/tester/"*"/tooling.html"* ]]
	[[ "$output" == *"Markdown: /home/tester/"*"/tooling.md"* ]]
	[[ "$output" == *"Fallback: make tooling-open"* ]]
	[[ "$output" != *"file://~"* ]]
	local report="${TEST_TEMP_DIR}/success/latest-maintenance-report.txt"
	[[ -f "$report" ]]
	grep -Fq -- "Summary: PASS=7 WARN=0 FAIL=0 SKIPPED=0 UPDATED=4 FAILED_ITEMS=0 SKIPPED_ITEMS=0 DEFERRED_ITEMS=1" "$report"
	grep -Fq -- "Deferred, benign (1):" "$report"
	grep -Fq -- "Tooling: tooling.md + tooling.html" "$report"
	grep -q $'^APT\tPHASED\tAPT phased updates' "$(find "${TEST_TEMP_DIR}/success/manual-runs" -name maintenance-events.tsv -print -quit)"
	run ! grep -q $'\033' "$report"
	run ! grep -Eq '/home/[^ /]+' "$report"
	run ! grep -Eq "[A-Z]:\\\\Users\\\\" "$report"
}

@test "maintenance simulations cover no-change and localized unknown versions" {
	require_powershell_interop
	run_simulation no-change
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"no package version changes"* ]]
	[[ "$output" == *"no packages to upgrade"* ]]
	[[ "$output" == *"UPDATED=0"* ]]

	run_simulation localized-unknown
	[[ "$status" -eq 0 ]]
	[[ "$output" != *"Leyendo lista de paquetes"* ]]
	grep -q "Leyendo lista de paquetes" "$(find "${TEST_TEMP_DIR}/localized-unknown/manual-runs" -name apt.log -print -quit)"
	# Known MSI->MSIX hold is HELD, distinct from WARN/FAIL and without exit=;.
	[[ "$output" == *"WinGet - HELD | PowerShell 7.6.10.0-x64 [Microsoft.PowerShell] | 7.6.10.0 -> 7.6.10.0 | known MSI->MSIX migration hold; candidate=7.7.0.0 not applied; not an error"* ]]
	[[ "$output" != *"exit=; HOLD"* ]]
	[[ "$output" == *"Aviso localizado conservado en stderr"* ]]
	[[ "$output" == *"APT hold preserved"* ]]
	[[ "$output" == *"unknown/not verified"* ]]
	[[ "$output" == *"target=2.0"* ]]
	[[ "$output" != *"Aplicación [Example.Unknown] | 1.0 -> 2.0"* ]]
	[[ "$output" == *"SKIPPED  WinGet"* ]]
	[[ "$output" == *"FirstMate PIN-FROZEN"* ]]
}

@test "maintenance distinguishes valid empty WinGet plan from unavailable discovery" {
	require_powershell_interop
	run_simulation no-change
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"PASS  WinGet"* ]]
	[[ "$output" == *"WinGet - UNCHANGED | managed packages | no packages to upgrade"* ]]

	run_simulation winget-missing
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WARN  WinGet"* ]]
	[[ "$output" == *"winget not found on Windows PATH"* ]]
	[[ "$output" != *"WinGet - UNCHANGED | managed packages"* ]]
	[[ "$output" == *"- WinGet: WARN"* ]]
	[[ "$output" == *"Tooling report: not generated this run"* ]]
	[[ "$output" == *"Fallback: make tooling-open"* ]]

	run_simulation winget-source-failure
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"WARN  WinGet"* ]]
	[[ "$output" == *"WinGet sources"* ]]
	[[ "$output" == *"exit 23"* ]]
	[[ "$output" == *"windows-winget-source.log"* ]]
	[[ "$output" != *"WinGet - UNCHANGED | managed packages"* ]]
}

@test "maintenance partial failures remain actionable and return nonzero" {
	require_powershell_interop
	run_simulation partial-failure
	[[ "$status" -eq 1 ]]
	[[ "$output" == *"FAIL  APT"* ]]
	[[ "$output" == *"exit=42"* ]]
	[[ "$output" == *"FAIL  WinGet"* ]]
	[[ "$output" == *"exit=1618"* ]]
	[[ "$output" == *"Installer already running"* ]]
	[[ "$output" == *"wsl --shutdown later"* ]]
	# FirstMate is PIN-FROZEN (PASS); WSL remains WARN; APT+WinGet FAIL.
	[[ "$output" == *"Summary: PASS=4 WARN=1 FAIL=2"* ]]
	# Failed stages replay their hidden tail so real errors are never suppressed.
	[[ "$output" == *"[APT] last 1 of 1 hidden detail lines:"* ]]
	[[ "$output" == *"[APT]   Fetching package indexes"* ]]
	[[ "$output" == *"E: repository temporarily unavailable"* ]]
	[[ -f "${TEST_TEMP_DIR}/partial-failure/latest-maintenance-report.txt" ]]
	# WinGet child may exit 0 while aggregate package rows are FAIL (previous review).
	grep -q 'WinGet: FAIL' "${TEST_TEMP_DIR}/partial-failure/latest-maintenance-report.txt"
	grep -Eq 'exit=0.*aggregate package FAIL|aggregate package FAIL.*exit=0' "${TEST_TEMP_DIR}/partial-failure/latest-maintenance-report.txt"
}

@test "maintenance report disposition distinguishes never-run legacy partial and current" {
	require_powershell_interop
	local empty_state="${TEST_TEMP_DIR}/disp-empty"
	mkdir -p "$empty_state"
	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Report -StateRoot "$(wslpath -w "$empty_state")"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"report=never-run"* ]]

	local legacy_state="${TEST_TEMP_DIR}/disp-legacy"
	mkdir -p "$legacy_state/manual-runs/old-run"
	printf 'legacy body without markers\n' >"$legacy_state/latest-maintenance-report.txt"
	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Report -StateRoot "$(wslpath -w "$legacy_state")"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"report=legacy-incompatible"* ]]
	[[ "$output" == *"report_body=omitted"* ]]

	run_simulation success
	[[ "$status" -eq 0 ]]
	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Report -StateRoot "$(wslpath -w "${TEST_TEMP_DIR}/success")"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"report=current"* ]]
	[[ "$output" == *"BEGIN WORKSTATIONKIT MAINTENANCE REPORT"* ]]
}

@test "maintenance stdout stderr and heartbeat are visible before simulated child exits" {
	require_powershell_interop
	local state_dir="${TEST_TEMP_DIR}/live"
	local output_file="${TEST_TEMP_DIR}/live-output.txt"
	NO_COLOR=1 TERM=dumb powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Simulate -Scenario localized-unknown -FixtureRoot "$(wslpath -w "$MAINTENANCE_FIXTURES")" -StateRoot "$(wslpath -w "$state_dir")" -HeartbeatIntervalSeconds 1 >"$output_file" 2>&1 &
	local powershell_pid=$!
	local saw_first_line=0
	# WSL/PowerShell cold startup is not the streaming latency contract.
	for _ in $(seq 1 300); do
		if grep -q "Aviso localizado conservado en stderr" "$output_file" 2>/dev/null; then
			saw_first_line=1
			break
		fi
		sleep 0.1
	done
	local child_was_running=0
	if kill -0 "$powershell_pid" 2>/dev/null; then child_was_running=1; fi
	# Always reap our fixture process, including a failed startup observation.
	# Otherwise the maintenance simulation can retain its global mutex and
	# make subsequent tests skip their run without creating a report.
	wait "$powershell_pid"
	[[ "$saw_first_line" -eq 1 ]]
	[[ "$child_was_running" -eq 1 ]]
	grep -q "RUNNING  APT | elapsed=" "$output_file"
	grep -q "Aviso localizado conservado en stderr" "$output_file"
	grep -q "Aviso localizado conservado en stderr" "$(find "$state_dir/manual-runs" -name apt.log -print -quit)"
	grep -q "Leyendo lista de paquetes" "$(find "$state_dir/manual-runs" -name apt.log -print -quit)"
}

@test "maintenance emits OSC 8 link only when requested and full output on demand" {
	require_powershell_interop
	local state_dir="${TEST_TEMP_DIR}/links"
	run env NO_COLOR=1 TERM=xterm-256color powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Simulate -Scenario localized-unknown -FixtureRoot "$(wslpath -w "$MAINTENANCE_FIXTURES")" -StateRoot "$(wslpath -w "$state_dir")" -Hyperlinks -FullOutput
	[[ "$status" -eq 0 ]]
	local url="file://wsl.localhost/Ubuntu/home/tester/.local/state/dotfiles/manual-maintenance/runs/20260101T000000Z-1/tooling.html"
	[[ "$output" == *$'\033]8;;'"$url"$'\033\\\\\\wsl.localhost\\Ubuntu\\home\\tester\\tooling.html\033]8;;\033\\'* ]]
	[[ "$output" == *"Leyendo lista de paquetes"* ]]
	# The shareable report never carries escapes or home paths.
	run ! grep -q $'\033' "${state_dir}/latest-maintenance-report.txt"
	run ! grep -Eq '/home/[^ /]+' "${state_dir}/latest-maintenance-report.txt"
}

@test "maintenance report replay is read-only" {
	require_powershell_interop
	run_simulation success
	[[ "$status" -eq 0 ]]
	local report="${TEST_TEMP_DIR}/success/latest-maintenance-report.txt"
	local before
	before="$(stat -c %Y "$report")"
	run powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(wslpath -w "$MAINTENANCE_PS")" -Report -StateRoot "$(wslpath -w "${TEST_TEMP_DIR}/success")"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *"BEGIN WORKSTATIONKIT MAINTENANCE REPORT"* ]]
	[[ "$(stat -c %Y "$report")" -eq "$before" ]]
}
