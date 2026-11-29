# Workstation profiles

The supported Home Manager configurations are:

- `jesus@home-wsl`
- `jesus@office-wsl`

Both compose the same shared modules and lock file. Host modules may hold real host differences, but must not introduce a second package manager or another owner for user-space configuration.

```bash
make workstation-check
make home-build NIX_HOME_PROFILE=jesus@office-wsl
```

The first command builds both profiles without activation. The second creates `./result` for inspection; activation is a separate human action.

A future mini-PC profile should reuse these modules and state explicit host differences. This repository does not claim a physical mini-PC validation.

## Public defaults to review

The username and Linux home directory are personal profile choices (`jesus`,
`/home/jesus`); they are not confidential host identifiers. The Windows user
folder and vault paths in generated MCP configuration are also profile defaults,
not discovered locations. Adapt the manifest/generator inputs and regenerate
clients with `make ai-mcp-render`; do not patch generated clients independently.
A vault is local private data, not a public repository dependency. Optional
service endpoints require local configuration and native authentication.

The home tunnel uses a generic placeholder in public/pure builds. A real HOME
generation must use the owner-only
`~/.config/workstation/home-mcp-tunnel-hostname` selector through
the HOME-only `make home-build` route and impure Nix evaluation. A provisioned
tunnel refuses activation with the placeholder or a selector that does not
match the current host. The office profile neither reads the selector nor
inherits home-only services. No endpoint or auth readiness is implied by a
successful build. See the tunnel runbook.

## Local Codex project trust

The public template trusts only this workstation repository's current and legacy
checkouts, the upstream FirstMate source checkout and its workstation project.
Other repositories and concrete worktrees belong only in the mutable local
`~/.codex/config.toml`, with an explicit table for each reviewed absolute path:

```toml
[projects."/srv/projects/example-site/worktree"]
trust_level = "trusted"
```

Review each path before adding it; never trust HOME, a worktree parent or a glob
to cover multiple projects. This is ordinary Codex configuration, not an include
file or a new override loader. Do not put local paths in the tracked template.
Normal Home Manager activation preserves the existing mutable file byte for
byte. Explicit `CODEX_CONFIG_UPDATE=1` updates and legacy store-symlink migration
preserve existing exact-path `trust_level` decisions and hook approvals; local
`untrusted` decisions override template trust. Other mutable settings are not
merged. A fresh config receives only the template. Updates keep a mode-0600
`config.toml.pre-codex-sync` backup; the sync script's `--rollback --target`
restores it. This source change does not edit a live configuration.

## Home Vercel selectors

`DOTFILES_VERCEL_SCOPE` and `DOTFILES_VERCEL_PROJECT` in `nix/hosts/home-wsl.nix`
are intentionally public, nonconfidential account/project selectors for the
maintainer's public website. They identify the native Vercel CLI target, not a
repository URL, checkout location, credential or permission grant. Keeping these
home-only defaults preserves the existing shell and tunnel service behavior.
Operators may override the `lib.mkDefault` values in a local profile module;
the service receives the same selected values. Native authentication remains
local. Office does not inherit these selectors. See `AGENT_RUNTIME_HEALTH.md`
for the bounded read-only readiness checks.
