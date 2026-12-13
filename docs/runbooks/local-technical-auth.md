# Local technical authentication with KeePassXC

This runbook is opt-in. It describes how an operator can keep the few
credentials needed to sign native CLIs into their own local profiles in a
separate KeePassXC database. Agents never receive vault contents. They use the
native CLI profiles that already exist and the existing readiness checks.

## Ownership

| Surface | Owner |
|---|---|
| KeePassXC GUI and `keepassxc-cli.exe` | Existing native Windows KeePassXC installation (`C:\Program Files\KeePassXC`) |
| Technical KDBX file and its master password or key file | The operator, outside Git and outside every repository |
| Native CLI sessions (`gh`, `vercel`, `neon`, ...) | Each CLI's own local profile ([TOOL_OWNERSHIP.md](../TOOL_OWNERSHIP.md)) |
| MCP secret publication | sops-nix, unchanged ([SECRETS_EXAMPLES.md](../SECRETS_EXAMPLES.md)) |

WorkstationKit doesn't package KeePassXC in Nix. The locked `nixos-26.05`
`keepassxc` (2.8.0) is the full Qt application, and adding it would duplicate the
Windows install. WorkstationKit adds no broker, bridge, service, wrapper or MCP
for KeePassXC.

## Status check (agent-safe)

```bash
make keepassxc-status                                   # fixed text facts
python3 scripts/keepassxc_status.py --json              # same facts as JSON
```

The check accepts no database, key file, entry or group argument. It finds
`/mnt/c/Program Files/KeePassXC/keepassxc-cli.exe` (override the mount root
with `WSK_WINDOWS_ROOT`) or a `keepassxc-cli` on `PATH`. It runs only
`--version` with stdin closed, a minimal environment and a 10 second timeout.
It prints `installed`, `source`, `version`, `duplicate`, `vault: NOT_INSPECTED`
and `mcp_registration: HOLD`. Raw CLI output is never printed. Exit status `0`
means the CLI was found and reported a recognized version. Exit status `1`
covers `NO`, `UNRECOGNIZED`, `TIMEOUT` and `NOT_EXECUTABLE`. `duplicate: YES`
means a Linux copy exists beside the Windows owner. Remove it before relying
on either copy.

## Procedure (operator)

1. **Separate technical KDBX.** In the KeePassXC GUI on Windows, create a new
   database used only for technical, non-personal credentials, such as a
   bootstrap token or a recovery code for a CLI login. Keep it in your Windows
   profile, outside Git, outside any worktree and outside the Nix store. Don't
   reuse your personal vault. Don't put this database's master password in the
   vault itself, in sops, in an environment variable or in any agent config.
2. **User-mediated unlock.** Unlock the database interactively in the
   KeePassXC GUI or in your own terminal (`keepassxc-cli.exe open <db>`). Never
   do this in an agent pane or tab. Each unlock is a human action. Nothing
   unlocks unattended, and no key file without a password stands in for you.
3. **Native client authentication.** Use the value to finish the native CLI's
   own login flow in your own terminal: `gh auth login`, `vercel login`,
   `neon login`, or `neon profile create <name> --api-key -` for a technical key
   typed or pasted on stdin, never as an argument ([NEON.md](../NEON.md)). The CLI
   stores its session in its existing local profile. Then lock the database.
4. **Agent verification.** Agents check the result only through the existing
   read-only evidence: `make agent-runtime-health`, `make neon-readiness` and
   the CLI's own status commands. They never read the vault, the CLI token store
   or process environments.

## Fixed operations

| Who | Allowed | Output |
|---|---|---|
| Agent | `make keepassxc-status` only | Fixed categories, no vault access |
| Operator, own terminal | `keepassxc-cli.exe --version`, `db-info <db>`, `ls <db> [group]` | Non-secret metadata, kept out of agent context |
| Operator, GUI | Create, edit and rotate entries | Stays in KeePassXC |

Agents must not run, wrap or request any of these, nor pipe their output into
agent context: `open`, `show`, `clip`, `export`, `import`, `attachment-export`,
`totp` (including `show --totp`), `add`, `edit`, `rm`, `mv`, `merge`,
`db-create`, `generate`, `diceware` or `estimate`. The following are also
forbidden: unattended unlock, cached master passwords, quick unlock granted to
agents, enabling browser integration for agents, `socat` or other TCP bridges,
broad permission grants such as allowing `keepassxc-cli*` in an agent's
settings, and generic "run with secret" wrappers. Don't use tool restrictions
or sandboxes to bypass any of this.

## Third-party MCP evaluation: `tuaris/keepassxc-mcp`

Reviewed read-only from public source, `src/keepassxc_mcp/server.py` at
commit `0136479` (2026-05-01). The project is a mirror of
`pacyworld.dev/daniel/keepassxc-mcp`, licensed BSD-2-Clause, at v0.2.3. Nothing
was installed or executed.

| Tool | Behavior | Verdict |
|---|---|---|
| `get_logins` | Returns name, login, plaintext **password**, UUID, TOTP and custom string fields for a URL | Credential disclosure to the model |
| `get_totp` | Returns the current TOTP code | OTP disclosure to the model |
| `set_login` | Creates or overwrites entries with model-supplied passwords | Vault mutation |
| `generate_password` | Returns a generated password in the tool result | Secret in model context |
| `associate` | Stores a long-lived browser-protocol identity key under `~/.local/share/keepassxc-mcp/` | New persistent credential |
| `get_database_groups`, `get_database_hash`, `lock_database` | Group tree, database hash, lock | Metadata, but only reachable through the same server |

Other findings:

- It requires KeePassXC browser integration on the unlocked database.
- From WSL to Windows, it needs a TCP bridge (`kpxc-bridge`). That bridge
  starts at login and adds a Windows Firewall rule, which is a new TCP bridge.
- Error results echo raw exception text.
- The WSK MCP manifest enables every listed server on Cursor, Codex and
  OpenCode alike, with no per-tool allowlist.

**Decision: HOLD.** Don't register this server in the MCP manifest, in client
configs or by hand. The optional metadata-only status isn't available without
running this server and its bridge, and the existing framework supplies no
metadata-only mode. `make keepassxc-status` covers capability status instead.
Reopening needs separate maintainer authority and an upstream or reviewed
build that offers only metadata tools with no credential-returning tool.

## Limitations

- `make keepassxc-status` proves the CLI is installed and its version. It
  doesn't prove that a technical KDBX exists, is unlocked or contains anything.
- The native Windows version isn't pinned by WSK. Updates follow the
  operator's existing Windows package maintenance.
- Rotation and revocation stay manual in each native CLI and the KeePassXC GUI.
