# MCP taxonomy

The manifest classifies each global workstation MCP and its runtime strategy.

| Kind | Contract |
|---|---|
| `npx` | Upstream package invoked from the Nix-owned Node runtime |
| `uvx` / Python | Pinned requirement executed through `mcp-python-launcher` |
| repository launcher | Versioned script published by Home Manager |
| `remote` | Hosted HTTPS server; native client OAuth, no embedded credentials (Neon, read-only) |
| Docker | Explicit host daemon/image boundary |
| GitNexus | Retained upstream installer plus stable launcher |

All productive client configuration is generated from `ai/assets/mcps/MANIFEST.yaml` into `config/home/`. Home Manager owns publication. Project-specific MCP files remain in their consumer repositories.

Secrets never appear in static config. sops-nix publishes private files for the GitHub, PostgreSQL, MinIO, and Grafana launchers. The Filesystem and Obsidian paths are explicit non-secret settings in the manifest/generator.

Validate with `make ai-mcp-governance`; regenerate intentionally with `make ai-mcp-generate APPLY=1`.
