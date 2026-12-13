# Read-only version inventory and update candidate reporting.

DOTFILES_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
VERSIONS_ARGS ?=

.PHONY: agents-status versions versions-outdated versions-diff versions-snapshot nix-drift diagnose-windows-gh

# Informational version probes only: does not start agent sessions or inspect auth.
agents-status:
	@python3 $(DOTFILES_DIR)/scripts/agents_status.py

# Offline facts by default; PROBE=1 adds one bounded read-only request (docs/NEON.md).
# RENEW=1 (implies PROBE) lets the native CLI refresh its own expired session once.
.PHONY: neon-readiness
neon-readiness:
	@python3 $(DOTFILES_DIR)/scripts/neon_readiness.py $(if $(filter 1,$(PROBE)),--probe,) $(if $(filter 1,$(RENEW)),--renew,)

# Read-only KeePassXC CLI availability: runs only `keepassxc-cli --version`;
# never opens a vault (docs/runbooks/local-technical-auth.md).
.PHONY: keepassxc-status
keepassxc-status:
	@python3 $(DOTFILES_DIR)/scripts/keepassxc_status.py

# Shared read-only preflight. Scope/project come from explicit user environment.
.PHONY: agent-runtime-health
agent-runtime-health:
	@python3 -B $(DOTFILES_DIR)/scripts/agent_runtime_health.py $(if $(filter 1,$(PROBE)),--probe,) $(if $(filter 1,$(RENEW)),--renew,)

versions:
	@python3 $(DOTFILES_DIR)/scripts/versions_inventory.py inventory $(VERSIONS_ARGS)

versions-outdated:
	@python3 $(DOTFILES_DIR)/scripts/versions_inventory.py outdated $(VERSIONS_ARGS)

versions-diff:
	@python3 $(DOTFILES_DIR)/scripts/versions_inventory.py diff $(VERSIONS_ARGS)

versions-snapshot:
	@python3 $(DOTFILES_DIR)/scripts/versions_inventory.py snapshot $(VERSIONS_ARGS)

# Read-only Windows gh.exe shadow diagnostic (previous review). Never uninstalls or edits Machine PATH.
diagnose-windows-gh:
	@python3 $(DOTFILES_DIR)/scripts/windows_gh_shadow.py $(VERSIONS_ARGS)

nix-drift:
	@python3 $(DOTFILES_DIR)/scripts/nix_drift.py $(VERSIONS_ARGS)

# Offline full before/after table from existing inventory snapshots.
.PHONY: versions-report project-versions
versions-report:
	@python3 $(DOTFILES_DIR)/scripts/versions_inventory.py report $(VERSIONS_ARGS)

# Curated own projects; GET only, never changes authentication or forge state.
project-versions:
	@python3 $(DOTFILES_DIR)/scripts/project_versions.py $(VERSIONS_ARGS)
