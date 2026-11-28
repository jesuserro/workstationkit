# Office WSL setup

The office machine uses the same repository and `flake.lock` as home.

```bash
make bootstrap-os DRY_RUN=1
make bootstrap-os
mkdir -p ~/.config/sops/age
# Provision the existing Age identity out of band.
nix flake check --no-build
make workstation-check
make home-build NIX_HOME_PROFILE=jesus@office-wsl
```

Inspect `./result/activate`, activate only with human approval, start a fresh login shell, then run:

```bash
make secrets-check
make ai-mcp-governance
github-identity-check --offline --warn-only
```

Windows/WinGet, Docker Desktop, Azure CLI, and WSL integration remain explicit host prerequisites. Authentication and agent runtime state are local and must not be copied from the repository.
