#!/usr/bin/env bash
# Guidance for the small host-owned boundary that Nix/Home Manager cannot own.

set -euo pipefail

printf '%s\n' 'External host boundary (no changes performed):'
printf '%s\n' '  - Determinate Nix: system-wide human installation when absent'
printf '%s\n' '  - Docker Desktop/Engine: host daemon and WSL integration'
printf '%s\n' '  - Windows: PowerShell, WinGet, Windows Terminal'
printf '%s\n' '  - Azure CLI: optional host-specific installer (make install-azure-cli)'
printf '%s\n' '  - GitNexus: upstream installer retained because nixpkgs has no package'

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
	printf 'OK      Docker daemon responds\n'
else
	printf 'WARN    Docker daemon unavailable (optional)\n'
fi
