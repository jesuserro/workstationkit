# Dependencies and provenance

WorkstationKit's original integration code and configuration are Apache-2.0.
[NOTICE](../NOTICE) identifies authorship and third-party boundaries. This is a
configuration source release, not a distribution of every installed program.
Do not infer a dependency's license from this repository's license.

| Surface | Pin authority | Upstream licensing boundary |
|---|---|---|
| Nixpkgs stable, unstable and narrow Pi input | `flake.lock` exact revisions/NAR hashes | Nixpkgs expressions are primarily MIT; each packaged program has its own metadata/license |
| Home Manager | `flake.lock` | MIT |
| sops-nix | `flake.lock` | MIT; SOPS/Age retain their own upstream terms |
| Herdr packaging and Treehouse | `flake.lock`, explicit Treehouse tag in `flake.nix` | Inspected pinned source licenses: MIT; installed tools retain their own terms; frozen compatibility inputs |
| FirstMate checkout and Herdr plugins | `config/firstmate-pin`, `config/herdr-plugins-pin` | Inspected pinned source licenses: MIT; not vendored or relicensed here |
| DevXKit | `scripts/lib/devxkit_delegator.sh` | Independent Apache-2.0 project, installed separately |
| Astral uv/ruff/ty, No Mistakes, Memex | `nix/pkgs/*.nix` versions and artifact SHA-256 | Upstream licenses/notices apply (Astral MIT/Apache-2.0; No Mistakes and Memex MIT) |
| AXI npm tools | `nix/pkgs/axi/` version, tarball hash and lockfiles | Upstream npm licenses; packaging declares MIT; retain package notices |
| Cloudflare `cf`, cloudflared; Neon; Vercel | `nix/pkgs/` recipes and npm locks | `cf` MIT OR Apache-2.0; cloudflared, Neon and Vercel Apache-2.0; transitive packages keep their own terms |
| Desktop Commander and tunnel runtime | `config/home-mcp-tunnel/pins.json`, npm lock | Upstream package/release licenses; host-local runtime, separate from Nix profile builds |
| Claude Code / Cursor | Narrow Nix allowlist / vendor installation | Proprietary vendor terms; no Apache grant from WorkstationKit |
| Other MCP clients and servers | Mixed exact pins and operator-reviewed dynamic declarations (below) | External services/tools retain their own terms; optional network access and auth |

The npm lockfiles retain resolved public registry URLs, integrity hashes and
available license metadata. They include platform-optional packages and mixed
licenses; they are not a blanket MIT declaration. Nix retains source license
files in its packaged outputs where upstream packaging provides them. Before
redistributing a binary closure, review its full dependency license obligations,
including copyleft source/notice requirements, separately from this source tree.
No lockfile, scanner or automated metadata check proves authorship rights.

The Desktop Commander runtime lock includes `buffers@0.1.1`, whose published
tarball has no license field or license file. No license grant is inferred for
that package here. Resolve its upstream licensing before redistributing a
bundled runtime; this source repository does not vendor its implementation.

## GitHub Actions trust

All direct actions use full upstream commit SHAs verified against their public
major tags during preparation: checkout v6, determinate-nix-action v3,
upload-artifact v4, and create-pull-request v8. Their action definitions and
licenses were inspected; upstream action repositories retain their own terms.
Determinate's composite action pins its installer action, whose installer
release is a separate upstream supply-chain boundary. Updates require review;
a major-tag name in a comment is provenance, not an update policy.

PR jobs have read-only contents permission, no persisted checkout credentials,
no secrets and no write-capable follow-up consuming PR artifacts. The report-only
Astral `workflow_run` job uses the default-branch script with read permissions;
it never executes candidate code or downloads artifacts and always holds merges.
Scheduled/manual updater writes require the exact canonical repository and main
ref/default branch. Nix installer token forwarding is disabled. Treehouse remains
manual-only; Pi, Herdr and FirstMate pins are not routine update targets.

Anonymous retrieval must be checked separately from a cached Nix build. A build
that reused `/nix/store` does not prove public availability or license compliance.

## Optional MCP dynamic runtime boundary

The locked Nix shell and profile do **not** pin every optional MCP runtime.
The manifest enables client declarations; generator recipes and local launchers
choose executable arguments. These runtime resolutions have **no pin guarantee**:

| Runtime entry | Dynamic dependency |
|---|---|
| Context7 | `npx -y @upstash/context7-mcp` |
| Sequential thinking | `npx -y @modelcontextprotocol/server-sequential-thinking` |
| Obsidian | `npx -y @bitbonsai/mcpvault` |
| Playwright | `npx -y @executeautomation/playwright-mcp-server` |
| Filesystem launcher | `npx -y @modelcontextprotocol/server-filesystem` |
| Fetch | `uvx mcp-server-fetch` |
| Git launcher | `uvx mcp-server-git` |
| Grafana launcher | `uvx mcp-grafana` |
| OpenTelemetry | `uvx opentelemetry-mcp`; its AI semantic-conventions add-on alone is exact `0.4.13` |
| Excalidraw MCP and separate canvas | `ghcr.io/yctimlin/mcp_excalidraw:latest`, `ghcr.io/yctimlin/mcp_excalidraw-canvas:latest` |
| Docker Desktop MCP gateway | Host-managed gateway and selected server catalog outside Nix |
| GitHub MCP | `npx -y @modelcontextprotocol/server-github` via the local Codex launcher |
| Remote Neon MCP | Provider-managed remote service; client scope is read-only, server version is external |

No existing tested exact version or image digest was established in the tracked
sources for those floating entries during this review. Do not invent versions
or equate a registry's latest release with the working client version. These
remain a separate **operator-reviewed dynamic boundary**: before enabling or
updating them, review upstream origin, version/digest, licensing, permissions
and client compatibility. Runtime startup can resolve a different artifact;
`npx -y` accepts installation without a prompt. This source release offers no
reproducibility or pin guarantee for those downloads or their transitive graph.
No runtime was launched, downloaded or upgraded for this review.

Existing narrow pins remain: Serena `serena-agent==1.7.0`, the archived Postgres
launcher `@modelcontextprotocol/server-postgres@0.6.2`, and direct Python versions
in `ai/runtime/mcp/requirements.txt`. Exact direct requirements alone do not lock
all Python transitives. Desktop Commander's separate npm lock does not lock
these MCP recipes. Any future pin change must update the generator owner and
regenerate all clients together, then verify governance and client startup in
an explicitly authorized environment; do not independently patch Codex output.
