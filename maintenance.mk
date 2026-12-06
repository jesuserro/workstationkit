# On-demand only. NO cron, Task Scheduler, systemd timer or other automatic trigger.
DOTFILES_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
MAINTENANCE_PS := $(DOTFILES_DIR)/scripts/maintenance/manual-windows.ps1
TOOLING_OPEN := $(DOTFILES_DIR)/scripts/maintenance/tooling_open.py

.PHONY: maintenance-run maintenance-status maintenance-dry-run maintenance-preflight maintenance-report tooling-open maintenance-reverify-chatgpt

# Explicit mutating entry point. Nothing updates until the human invokes it.
# Terminal stays compact (full stage output in per-run logs); set
# MAINTENANCE_FULL_OUTPUT=1 to stream everything. On a TTY the final tooling
# report path is an OSC 8 hyperlink (Ctrl+click in Windows Terminal).
maintenance-run:
	@command -v powershell.exe >/dev/null 2>&1 || { echo 'Windows PowerShell interop required'; exit 1; }
	@color_arg=''; if [ -t 1 ] && [ -z "$${NO_COLOR:-}" ] && [ "$${TERM:-}" != dumb ]; then color_arg='-Color'; fi; \
		link_arg=''; if [ -t 1 ] && [ "$${TERM:-}" != dumb ]; then link_arg='-Hyperlinks'; fi; \
		full_arg=''; if [ "$${MAINTENANCE_FULL_OUTPUT:-}" = 1 ]; then full_arg='-FullOutput'; fi; \
		powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$$(wslpath -w "$(MAINTENANCE_PS)")" -Run $$color_arg $$link_arg $$full_arg

maintenance-status:
	@powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$$(wslpath -w "$(MAINTENANCE_PS)")" -Status
	@bash "$(DOTFILES_DIR)/scripts/maintenance/manual-linux.sh" --status

# Read-only: reprints the last compact, sanitized, ANSI-free report.
maintenance-report:
	@powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$$(wslpath -w "$(MAINTENANCE_PS)")" -Report

# Read-only: open the latest existing per-run tooling.md (HTML sibling) in Chrome.
# Fallback for the link printed by maintenance-run (which never opens a browser).
# Never re-probes inventory or starts MCP; safe when no runs / non-Windows.
tooling-open:
	@python3 "$(TOOLING_OPEN)"

# Offline observation only; CLI disables Python bytecode writes.
maintenance-preflight:
	@bash "$(DOTFILES_DIR)/scripts/maintenance/manual-linux.sh" --preflight

maintenance-dry-run:
	@bash "$(DOTFILES_DIR)/scripts/maintenance/manual-linux.sh" --dry-run
	@bash "$(DOTFILES_DIR)/scripts/maintenance/manual-apt.sh" --dry-run
	@powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$$(wslpath -w "$(MAINTENANCE_PS)")" -DryRun

# Offline/current-user observation only. Explicit historical TSV; no latest rewrite.
maintenance-reverify-chatgpt:
	@test -n "$(WINGET_RESULTS)" || { echo 'Set WINGET_RESULTS to the WSL path of windows-winget-results.tsv'; exit 2; }
	@powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$$(wslpath -w "$(DOTFILES_DIR)/scripts/maintenance/reverify-chatgpt.ps1")" -ResultsPath "$$(wslpath -w "$(WINGET_RESULTS)")"

# Read-only, on-demand current-user storage and connector snapshot.
.PHONY: maintenance-health
maintenance-health:
	@python3 "$(DOTFILES_DIR)/scripts/maintenance/storage_health.py"
