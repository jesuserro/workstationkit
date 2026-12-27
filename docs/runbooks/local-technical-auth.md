# Local technical authentication with KeePassXC

The status command checks the native Windows CLI version. Operators can use
their existing native CLI profiles directly. A separate technical KeePassXC
database is optional and reserved for human use.

**OpenBao remains on HOLD.** Keep existing credentials in their current
stores. This workflow requires no migration, additional store or new KDBX.
MCP secret publication stays with sops-nix.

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

## Optional human use and user-mediated unlock

If you already use a dedicated technical KDBX, keep it outside Git, worktrees
and the Nix store. Keep personal entries separate. Keep the master password
out of the vault, sops, environment variables and agent configuration.
Unlock the database yourself in the Windows GUI. Complete the native client's
login in your own session and lock the database. Agents use existing readiness
checks such as `make agent-runtime-health` and `make neon-readiness`.

## Fixed operations

| Who | Allowed | Output |
|---|---|---|
| Agent | `make keepassxc-status` only | Fixed categories, no vault access |
| Operator, own terminal | `keepassxc-cli.exe --version` | CLI version |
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
