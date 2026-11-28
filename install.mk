# Minimal host bootstrap. Home Manager owns user-space workstation state.

DOTFILES_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

BAD_DRY_RUN_VARS := $(strip \
  $(if $(filter command line,$(origin DRY-RUN)),DRY-RUN=$(DRY-RUN)) \
  $(if $(filter command line,$(origin dry-run)),dry-run=$(dry-run)) \
  $(if $(filter command line,$(origin Dry-Run)),Dry-Run=$(Dry-Run)) \
  $(if $(filter command line,$(origin DRYRUN)),DRYRUN=$(DRYRUN)))
ifneq ($(BAD_DRY_RUN_VARS),)
$(error Unsupported variable name: $(BAD_DRY_RUN_VARS). Use DRY_RUN=1 with underscore.)
endif

export DRY_RUN

.PHONY: bootstrap-os install-check install-apt install-external
.PHONY: install-docker-desktop-helper install-azure-cli
.PHONY: install-git-hooks set-default-shell-zsh secrets-check secrets-check-ci secrets-check-input secrets-check-candidate
.PHONY: gitnexus-status gitnexus-refresh-if-stale ai-mcp-validate ai-mcp-render ai-mcp-drift ai-mcp-governance ai-mcp-generate

bootstrap-os: install-check install-apt install-external

install-check:
	@bash $(DOTFILES_DIR)/scripts/install-check.sh

install-apt:
	@bash $(DOTFILES_DIR)/scripts/install-system-packages.sh \
		$(if $(filter 1 true yes on,$(DRY_RUN)),--dry-run,) \
		$(DEPS_INSTALL_ARGS)

install-external:
	@bash $(DOTFILES_DIR)/scripts/install-external.sh

set-default-shell-zsh:
	@bash $(DOTFILES_DIR)/scripts/set-default-shell-zsh.sh

install-docker-desktop-helper:
	@bash $(DOTFILES_DIR)/scripts/install-docker-desktop-helper.sh

install-azure-cli:
	@bash $(DOTFILES_DIR)/scripts/install-azure-cli.sh

install-git-hooks:
	@bash $(DOTFILES_DIR)/scripts/install-git-hooks.sh

secrets-check:
	@bash $(DOTFILES_DIR)/scripts/secrets-check.sh

secrets-check-ci:
	@bash $(DOTFILES_DIR)/scripts/secrets-check.sh --ci

# Structure of a local encrypted input (default path); never decrypts or prints values.
secrets-check-input:
	@bash $(DOTFILES_DIR)/scripts/secrets-check.sh --input "$(or $(INPUT),$(HOME)/.config/workstation/secrets.sops.yaml)" --age-key "$(HOME)/.config/sops/age/keys.txt"

# Public-candidate rules for a tree (ROOT=<dir>); fails while an encrypted payload ships.
secrets-check-candidate:
	@bash $(DOTFILES_DIR)/scripts/secrets-check.sh --candidate $(if $(ROOT),--root "$(ROOT)")

gitnexus-status:
	@bash $(DOTFILES_DIR)/scripts/gitnexus-status.sh

# Explicit human mutation gate, conditional on canonical main index drift.
gitnexus-refresh-if-stale:
	@bash $(DOTFILES_DIR)/scripts/gnx-refresh-if-stale.sh

ai-mcp-validate:
	@python3 $(DOTFILES_DIR)/scripts/validate-mcp-manifest.py

ai-mcp-render:
	@python3 $(DOTFILES_DIR)/scripts/generate-mcp-configs.py render

ai-mcp-drift:
	@python3 $(DOTFILES_DIR)/scripts/generate-mcp-configs.py drift

ai-mcp-governance:
	@bash $(DOTFILES_DIR)/bin/validate-mcp-governance

ai-mcp-generate:
	@python3 $(DOTFILES_DIR)/scripts/generate-mcp-configs.py generate $(if $(filter 1 true yes on,$(APPLY)),--apply,)
