# Canonical AI assets

`ai/assets/` is the repository source of truth:

- `mcps/`: MCP manifest and governance metadata;
- `prompts/` and `rules/`: reusable instructions;
- `handoffs/`: workflow templates.

Home Manager publishes only the retained workstation-owned assets declared in `nix/modules/workstation.nix`. Agent policy is owned by PKC (`config/pkc/AGENTS.md`) only on harnesses that explicitly load it; the retired shared skill catalog has been removed from the active tree and is not materialized into agent runtimes.

MCP client files under `config/home/` are static generated artifacts governed by:

```bash
make ai-mcp-governance
make ai-mcp-generate APPLY=1
```

Secrets are never embedded in those artifacts; launchers read sops-nix files at runtime.
