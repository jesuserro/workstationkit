# MCP quick reference

## Governance

```bash
make ai-mcp-validate
make ai-mcp-render
make ai-mcp-drift
make ai-mcp-governance
make ai-mcp-generate APPLY=1
```

`MANIFEST.yaml` plus the Python generator own the three static client artifacts in `config/home/`. The generate target is plan-only unless `APPLY=1` is supplied. Home Manager publishes the reviewed artifacts later; generation never changes the live home.

## Obsidian vault

The technical default is the work vault `vault_trabajo`
(`/mnt/c/Users/jesus/Documents/vault_trabajo`). The personal vault `vault` is
used only by explicit selection and is never a default. The Obsidian MCP in
Codex, Cursor, and OpenCode is rooted at `vault_trabajo`; the filesystem launcher
includes that same root (`MCP_OBSIDIAN_VAULT_PATH` overrides it explicitly).
Excalidraw's default workspace is `vault_trabajo/excalidraw`, with an explicit
`EXCALIDRAW_WORKSPACE_HOST` override for host helpers. Generated MCP clients use
Docker `--mount type=bind`, which fails if the workspace is absent rather than
creating it. No vault directories or contents are created or migrated by this
configuration recovery.

Regenerate with `make ai-mcp-generate APPLY=1`, then run
`make ai-mcp-governance`. Build both Home Manager profiles before human-approved
activation. Cursor and OpenCode use the published sources; existing Codex
configuration requires the explicit approval-preserving `CODEX_CONFIG_UPDATE=1`
update described in [PKC_TOOLCHAIN.md](PKC_TOOLCHAIN.md). Build and generation
alone do not change running clients. Restart clients after authorized activation.

Portable Obsidian skills are externally owned. Inspect their installed vault
paths separately; WorkstationKit does not distribute or rewrite them. Their examples
and folder conventions must not override the active vault or its organization.

## Launchers

Home Manager installs launchers in `~/.local/bin`. Python MCPs run through `mcp-python-launcher`; GitHub, PostgreSQL, MinIO, and Grafana use launchers that read sops-nix files. GitNexus remains an explicit upstream-runtime exception.

## Diagnosis

1. Run `make ai-mcp-governance`.
2. Confirm the launcher is present in the selected Home Manager build.
3. Run `make secrets-check` without printing values.
4. For Docker MCPs, confirm Docker Desktop or the host daemon is running.
5. For project-specific servers, inspect that project's configuration separately.

## Hosted Neon MCP

Read-only remote server; each client owns its OAuth login. Commands, readiness and the
unchanged PostgreSQL MCP: [NEON.md](NEON.md).

## X radar (opt-in)

On-demand, read-only X lookups from a separate Cursor workspace, outside the
global manifest: [X_RADAR.md](X_RADAR.md).

## GitNexus + Serena

GitNexus provides repository structure, execution flows, and blast radius. Serena provides semantic editing/navigation where configured. Use GitNexus to determine what is defined and referenced before selecting the narrower tool.

Both remain optional, manifest-declared knowledge MCPs for Cursor/Codex/OpenCode. Status in inventories is “declared launcher / version unknown”, not proof of a live server. Do not start, stop, or re-probe them from `make maintenance-run` or `make tooling-open`. Active Codex sessions already using Serena/GitNexus stay unaffected under PIN-FROZEN.
