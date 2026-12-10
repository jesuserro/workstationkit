#!/usr/bin/env bash
# Shared Excalidraw workspace path resolution for MCP checks and update helpers.

DEFAULT_EXCALIDRAW_WORKSPACE_HOST="/mnt/c/Users/jesus/Documents/vault_trabajo/excalidraw"

resolve_excalidraw_workspace_host() {
	if [[ -n "${EXCALIDRAW_WORKSPACE_HOST:-}" ]]; then
		printf '%s\n' "${EXCALIDRAW_WORKSPACE_HOST}"
		return 0
	fi

	printf '%s\n' "${DEFAULT_EXCALIDRAW_WORKSPACE_HOST}"
}

resolve_excalidraw_vault_root() {
	local workspace_host="${1:-}"
	if [[ -z "${workspace_host}" ]]; then
		workspace_host="$(resolve_excalidraw_workspace_host)"
	fi

	local root="${workspace_host%/*}"
	if [[ -z "${root}" || "${root}" == "${workspace_host}" ]]; then
		root="."
	fi
	printf '%s\n' "${root}"
}
