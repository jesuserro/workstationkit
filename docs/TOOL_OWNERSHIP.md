# Tool ownership

Each active surface has one owner. WorkstationKit owns workstation infrastructure;
DevXKit is the independent Apache-2.0 Harness Engineering product for portable
development operations, context, delivery and reusable skills. Its canonical
[upstream ownership contract](https://github.com/jesuserro/devxkit/blob/d46edb087a25cc73ced3ac9755b860274c4a6239/docs/ownership.md)
does not impose an orchestration protocol.
The active [consumer contract](runbooks/devxkit-consumer.md) defines the
installation pin and compatibility boundary.

| Surface | Owner | Notes |
|---|---|---|
| Cloudflare CLI `cf` / `cloudflare` | Home Manager `nix/pkgs/cloudflare-cli.nix` | Official npm `cf`, exact release candidate 1.0.0-rc.2; automatic updates HOLD; runtime Node 24, locked dependencies |
| Cloudflare Tunnel `cloudflared` | Home Manager `nix/pkgs/cloudflared.nix` | Separate 2026.11.1 artifact; not replaced by `cf` |
| Wrangler | Each Workers project | Project-local only; no global package |
| Cloudflare ChatGPT connector | ChatGPT connection | Separate from WSL CLI; no additional WSL MCP without demonstrated need |
| User CLI packages and versions | Nix flake / Home Manager | No global language-manager duplicate |
| Codex and OpenCode CLIs | Home Manager via locked `pkgsLatest` (`nixpkgs-unstable`) | One package entry each; inspect with `make agents-status` |
| Claude Code official CLI | Home Manager via locked `nixpkgs-unstable` with narrow proprietary-license allowlist | OAuth Pro stays in private native store; FirstMate Claude integration is a separate gate |
| Cursor Agent CLI | Official vendor `~/.local/bin/agent` and `~/.local/bin/cursor-agent` installation | Not duplicated in Nix; recovery primary only under existing FirstMate policy |
| Bash, Zsh, Vim, Git and GitHub CLI config | Home Manager | Built from `nix/modules/` and `config/home/` |
| AI client configs, prompts, commands, launchers, and supported PKC personal-policy materialization | Home Manager | Canonical repository sources, no shared skill-catalog wrapper |
| MCP secret publication | sops-nix | Age identity remains local |
| KeePassXC GUI and `keepassxc-cli` | Existing native Windows KeePassXC installation | Not duplicated in Nix; read-only `make keepassxc-status`; separate technical KDBX with user-mediated unlock; KeePassXC MCP registration on HOLD. [Runbook](runbooks/local-technical-auth.md) |
| Nix installation and minimal OS packages | Host bootstrap | Required before Home Manager can run |
| WSL/Windows and WinGet | Windows host scripts | Outside Linux user profile |
| Native Windows Herdr App profile | WorkstationKit Windows host assets | Opt-in Capacity launcher and static profile. App/Core own machine registration and runtime state. [Runbook](runbooks/herdr-app-windows-wsl.md) |
| Local CI panel and Windows notifier | WorkstationKit presentation of DevXKit evidence | Read-only Capacity panel and opt-in host notifier consuming `devxkit ci observe` (observation v1/v2). DevXKit owns the evidence and gate semantics; WSK owns display, dedup state and toasts. [Runbook](runbooks/herdr-app-windows-wsl.md#local-ci-monitoring-and-windows-notifications) |
| Personal agent autonomy | Operator-owned launch commands | Explicit per-launch opt-in that survives Home Manager updates. [Runbook](runbooks/personal-agent-autonomy.md) |
| Docker Desktop and Azure CLI host integration | Explicit installers | OS/vendor boundary |
| GitNexus binary installation, MCP configuration | WorkstationKit | Host ownership; Nix does not currently package GitNexus |
| GitNexus cross-project status/refresh, per-index concurrency and MCP diagnostics | DevXKit | Use `devxkit gitnexus status --all` and explicit `refresh`; Dotfiles mcp-status/mcp-dedupe delegate and fail closed below 1.1.0 |
| WorkstationKit-specific GitNexus host checks and post-commit policy | WorkstationKit | Retained local refresh/pending helpers and shared libraries still serve the host/hook contracts; overlap is documented in the historical adoption record, not a second cross-project service |
| Portable skills, context and delivery | DevXKit | Explicit package-owned `devxkit-*` skills distribution; project-local data stays with each consumer; no copy in Dotfiles |
| Agent process status and transcript tail | DevXKit via thin Home Manager delegators (minimum ≥1.1.0, fail closed) | [active consumer contract](runbooks/devxkit-consumer.md); runtime auth and machine readiness remain Dotfiles |
| Independent DevXKit package | Single user-level `uv tool` git pin; human upgrade command only | Canonical v1.1.0 release commit pinned; v1.1.0 consumer baseline ([upgrade and rollback](runbooks/devxkit-consumer.md)); future upgrades require human authority; no secret in Nix/CI, no second copy, no retired DIL bootstrap |
| Authentication, caches, sessions, FirstMate/Treehouse state | Runtime tools and local machine | Mutable and untracked |
| HOME Desktop Commander WSL (stdio DC via OpenAI Secure MCP Tunnel) | Home Manager `services.home-mcp-tunnel` on home-wsl only; runtimes pinned in `config/home-mcp-tunnel/pins.json` | Private `runtime.env` stays local; DC Remote is retired; [operator runbook](runbooks/home-mcp-tunnel.md) |
| HOME Desktop Commander Windows | WorkstationKit native Windows installer and per-user scheduled task | Separate personal tunnel and current-user DPAPI credentials. [Operator runbook](runbooks/home-mcp-tunnel-windows.md) |
| Windows PowerShell 7, Node.js with bundled npm, and ripgrep | Windows host packages via operator provisioning and existing WinGet maintenance | Observed by `make versions` and the standard maintenance report. WSK manages the tunnel release and task separately from these packages. [Maintenance](UPDATE.md#windows-tunnel-runtime-prerequisites) |

Pi (`pi-coding-agent`), Herdr, Treehouse, No Mistakes, Memex, and the AXI tools are assembled by `nix/modules/pkc.nix`. Pi alone comes from the narrow `nixpkgs-pi` input; Herdr uses the official `herdrdev/herdr-nix` binary packaging flake; Treehouse uses its upstream flake; Memex uses a pinned GitHub release binary plus a conservative `programs.memex` module (no daemon). FirstMate source remains an external pinned checkout described by `config/firstmate-pin`, while Home Manager publishes only its runtime environment and personal policy. Herdr plugins Memex and herdr-reviewr are versioned by `config/herdr-plugins-pin` and reconciled with `make herdr-plugins-reconcile` (frozen default-off: registered but disabled in the Herdr 0.9.5 registry — [runbook](runbooks/herdr-frozen-plugins.md)); Herdr owns plugin config/state.

Pin and compatibility details live in [PKC_TOOLCHAIN.md](PKC_TOOLCHAIN.md).

Retired owners include Chezmoi, global mise, Aqua, Oh My Zsh/Powerlevel10k, DevX/DIL bootstrap, broad update wrappers, generated command adapters, and repository tree snapshots. They are absence invariants, not compatibility paths. This retirement does
not prohibit installing the independent DevXKit package as a host tool.

Optional third-party agent skills are external to Dotfiles and must not be treated as repository-owned policy or a shared catalog published by Home Manager.

WSL tooling additions, pinned Neon/Vercel packages, and complete
before/after inventories: [WSL_TOOLING_REPORT.md](WSL_TOOLING_REPORT.md).
