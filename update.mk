# Host integrations outside Home Manager. There is deliberately no broad
# `update` target: locked user-space updates are reviewed flake.lock changes.

DOTFILES_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))

.PHONY: update-windows github-identity-check
.PHONY: excalidraw-start excalidraw-stop excalidraw-status excalidraw-update

update-windows:
	@bash $(DOTFILES_DIR)/scripts/update/update-windows.sh

github-identity-check:
	@bash $(DOTFILES_DIR)/scripts/github-identity-check.sh --offline --warn-only

excalidraw-start:
	@bash $(DOTFILES_DIR)/scripts/update/update-excalidraw.sh start

excalidraw-stop:
	@bash $(DOTFILES_DIR)/scripts/update/update-excalidraw.sh stop

excalidraw-status:
	@bash $(DOTFILES_DIR)/scripts/update/update-excalidraw.sh status

excalidraw-update:
	@bash $(DOTFILES_DIR)/scripts/update/update-excalidraw.sh update
