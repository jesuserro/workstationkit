# Repository map for agents

| Path | Authority |
|---|---|
| `flake.nix`, `flake.lock` | Locked workstation inputs and packages |
| `nix/modules/` | Shared Home Manager ownership |
| `nix/hosts/` | Thin home/office profile composition |
| `config/home/` | Static user configuration published by Home Manager |
| `config/windows/` | Windows source assets, copied/applied at the host boundary |
| `ai/assets/` | Canonical MCP manifest plus retained handoff, prompt, and rule assets; the shared skills catalog is retired |
| `bin/`, `local/bin/` | Launchers published by Home Manager |
| `scripts/` | Host integration, validation, and operational helpers |
| `system/packages/` | Minimal non-Nix host prerequisites |
| `tests/python/` | Deterministic ownership and reproducibility contracts |
| `tests/bats/` | Retained shell/WSL/Windows behavior |
| `docs/adr/` | Architectural decisions |

Before editing a symbol, run GitNexus impact analysis. Before committing, run changed-scope detection. If the shared index is stale, report it and ask before refreshing.

Do not recreate retired compatibility layers. Home Manager is the only user-space publication mechanism, and mutable runtime state stays outside declarative configuration.
