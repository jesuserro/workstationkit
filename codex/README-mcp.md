# Codex MCP configuration

The MCP manifest is `ai/assets/mcps/MANIFEST.yaml`. `scripts/generate-mcp-configs.py` deterministically produces the static Codex, Cursor, and OpenCode client artifacts under `config/home/`; Home Manager publishes them.

```bash
make ai-mcp-governance
make ai-mcp-generate APPLY=1
```

Static configs contain commands and non-secret settings only. GitHub, PostgreSQL, and MinIO launchers read sops-nix secret files at runtime.
