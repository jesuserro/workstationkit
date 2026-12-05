# Personal agent autonomy

Opt in per launch with `scripts/agent-personal-autonomy.sh` from a stable
WorkstationKit checkout. The operator owns the persistent choice of where to
use it. Home Manager continues to publish base configuration and retains
ownership of its managed files. Native agent credentials and organization
policies retain their existing owners.

For implementation on Jesús's personal WSK profiles, use these launch choices
within the [required native Capacity task tab](../AGENT_WORKFLOW.md#personal-wsk-implementation-launch).
Personal autonomy is a separate operator choice.

| Installed client checked | Explicit personal launch |
| --- | --- |
| Codex CLI 0.170.0 | `codex --ask-for-approval never --sandbox danger-full-access` |
| Claude Code 2.1.327 | `claude --permission-mode bypassPermissions` |
| OpenCode 2.3.0 | `opencode --auto` |
| Cursor Agent 2026.11.22-e9042b2 | Continue using the existing native personal launch |
| Pi 1.0.0 | Continue using the native tools and configured extensions |

Codex's flags select the effective `approval_policy=never` and
`sandbox_mode=danger-full-access`. Claude selects its native
`bypassPermissions` mode. OpenCode auto-approves permission requests that its
configuration allows to be approved. Explicit denials still apply. The
wrapper forwards extra arguments to the named client. Each client runs with
the OS privileges of the WSL user who calls it.

For a persistent shell choice, the operator can place named aliases in
`~/.zshrc.local`, which Home Manager's Zsh config sources. Replace the sample
path with a stable local checkout. Existing plain client commands keep their
standard configuration.

```zsh
alias codex-personal='"$HOME/src/workstationkit/scripts/agent-personal-autonomy.sh" codex'
alias claude-personal='"$HOME/src/workstationkit/scripts/agent-personal-autonomy.sh" claude'
alias opencode-personal='"$HOME/src/workstationkit/scripts/agent-personal-autonomy.sh" opencode'
```

For a personal Herdr launch preset, use the same script's absolute **WSL**
path and the desired client selector as the local command. Source directories
and presets belong to the operator. New launches through those entries grant
agents the user's file, process, and network authority to the extent allowed
by the selected client and any managed policy. Existing sessions retain the
mode they started with.

To roll back, remove the personal aliases or revert the private launch preset
and start a new session using the plain client command. Home Manager updates
require no migration of the aliases or presets.
