# Neon: CLI, hosted MCP and readiness

| Surface | Owner | Auth owner |
|---|---|---|
| `neon` CLI, pin **9.9.10** | `nix/pkgs/neon-cli.nix` | local CLI profile; human login |
| Hosted Neon MCP, read-only | `ai/assets/mcps/MANIFEST.yaml` + generator | each client's own OAuth store |
| PostgreSQL MCP (unchanged) | `bin/mcp-postgres-launcher` | existing sops-nix DSN |
| Claude's Neon connector (unchanged) | Claude account | Claude; outside Dotfiles |

No credential, header or API key belongs in Git, the manifest or `config/home/`.

## Readiness

```bash
make neon-readiness           # offline: no API request, credentials file not opened
make neon-readiness PROBE=1   # one authenticated identity read + unauthenticated MCP discovery
NEON_ORG_ID=org-example make neon-readiness PROBE=1  # optional: list projects in one organization
python3 scripts/neon_readiness.py --probe --json --timeout 20
```

Installed, version, auth and connectivity are separate fields; one never implies
another. Offline exits 0. `PROBE=1` exits nonzero unless `cli_gate=VERIFIED`, which needs
both the pinned version and a successful authenticated read.

| Field | Values |
|---|---|
| `cli.version_state` | `PINNED`, `DRIFT`, `UNVERIFIED` |
| `cli.auth` | `VERIFIED`, `API_KEY_ENV`, `STORED_UNVERIFIED`, `AUTH_REQUIRED`, `AUTH_EXPIRED`, `AUTH_REJECTED`, `KEYRING_UNVERIFIED`, `PROFILE_UNKNOWN`, `PROFILE_UNREADABLE`, `STORED_UNREADABLE`, `UNVERIFIED` |
| `cli.connectivity` | `NOT_PROBED`, `VERIFIED_READONLY`, `TIMEOUT`, `NETWORK_ERROR`, `CLI_ERROR`, `ORG_REQUIRED`, `INVALID_RESPONSE`, `UNVERIFIED` |
| `mcp.declared.*` | `READ_ONLY`, `UNSAFE`, `MISSING` (generated config, not the live client) |
| `mcp.connectivity` | `NOT_PROBED`, `REACHABLE`, `UNEXPECTED_STATUS`, `NETWORK_ERROR` (never proves auth) |
| `postgres_mcp.*` | file presence only; always `NOT_PROBED` |

The probe runs `neon me` (or `neon projects list --org-id` when `NEON_ORG_ID` is set) with no stdin,
validates the JSON response privately and reports fixed categories only. A zero exit with
empty or invalid JSON is not success. Manual maintenance appends the same bounded check to
its single tooling report, warning without failing on HOLD. It uses a hard timeout and an allowlisted environment. `CI=1` blocks
browser login. An OAuth session near expiry is reported without starting the request,
and `NEON_OAUTH_HOST` points at a closed loopback port, so a 401 cannot rotate the
stored refresh token. API/OAuth host overrides are dropped. Keyring profiles are not probed
because reading one may prompt. On a 401 the CLI may briefly create its own refresh
lock file in the config directory.

## CLI auth and profiles (human only)

```bash
neon login                                   # browser; DEFAULT profile
neon login --profile diagnostics             # browser; named profile
neon profile create agent --api-key -        # store an existing key read from stdin
neon profile list                            # shows account labels; do not paste into logs
NEON_PROFILE=diagnostics make neon-readiness PROBE=1
```

`AUTH_EXPIRED` needs a human `neon login` again (or any normal CLI command, which
refreshes the session). `NEON_API_KEY` wins over `NEON_PROFILE`. Agents never
run these login commands.

## MCP auth

OpenCode v2 uses the nested `mcp.servers` schema and defaults to enabled; the generator preserves every prior server and its runtime arguments.

All three clients use `https://mcp.neon.tech/mcp?readonly=true`. The server removes write tools
in that mode. Codex and OpenCode also request only the `read` OAuth scope. Cursor has
no scope setting without a static client id; choose read-only on its consent screen.

After reviewed human activation, preserve the live Codex settings with its native
add command if Neon is not already declared (do not run a full declarative sync
if the live file has unrelated local settings). See [MCP_QUICKREF.md](MCP_QUICKREF.md):

```bash
codex mcp add neon --url "https://mcp.neon.tech/mcp?readonly=true"  # only if absent
codex mcp login neon --no-browser --scopes read  # only if still not logged in
opencode mcp auth neon                # OpenCode v2; run from the WorkstationKit checkout
# If the server registry is cold, run opencode mcp list again or use /mcps.
cursor-agent mcp login neon           # CLI; the IDE offers the same login in MCP settings
```

Log out with `codex mcp logout neon` or `opencode mcp logout neon`. Until login, the server shows as
unauthenticated; other MCPs are unaffected. `send_feedback` stays listed in
read-only mode: it changes no database but sends text to Neon, so do not use it.
Read-only still permits `SELECT`, so results enter the model context. Narrow further with Neon's
`projectId`, `category` or `roleName` URL parameters through the generator.
Do not add a write-mode entry to the global manifest.

## PostgreSQL MCP validation and production safety

1. `make ai-mcp-governance`: the launcher is still declared on all three clients.
2. `make neon-readiness`: launcher and DSN presence, without opening the DSN.
3. `make secrets-check`: sops-nix declaration, without printing values.
4. In a client, run only `SELECT current_user, current_setting('transaction_read_only')`
   against a non-production branch.

Use a dedicated role with only `SELECT` grants: the role, not the MCP
server, is the security boundary. The DSN is visible in local process listings (existing launcher limit).
No migration, DDL, DML, branch, role or endpoint change is part of diagnostics.
Production writes need separate explicit authority outside these tools.

## Candidate 9.9.10: approved pin (reviewed 2026-11-25)

The Director verified 9.6.0 and the isolated npm and Nix 9.9.10 binaries with explicit
organization selection: exit 0 and valid JSON, three projects. The previous failure without
an organization was not proof of invalid authentication. No new credentials or Neon resources
were created. The pin is approved; live workstation activation remains a separate human step.
The v1.0.57 record keeps the 9.9.2 history.

- npm `latest` 9.9.10, published `2026-11-25T11:48:24.964Z` (same day as this review).
- Tarball matched registry SHA-512
  `sha512-MVK0AChPXFfeLZjXH1qeXrmb9za43TqoXvNlj1zRrbNquSSTw3cC9WWHhCO424y7T5sPthXwToZRdXzHQMiuCw==`;
  Nix hash `sha256-v88lh1cLTz1MWBOLU+d/tdpFUOLflZBC2EKQ0klfBVo=`.
- `npmDepsHash` `sha256-wlxgmUwAPNbzIvjlKlkCuSfezCdXkF7nQG5OpGtOIiU=`.
- `publishConfig.provenance=false`, no attestation: registry integrity only. No install lifecycle scripts.
- Lock delta only: `@neon/sdk` 7.14.0 → 7.16.0, `@neon/config` 1.14.2 → 1.14.7,
  `@neon/config-runtime` 1.12.5 → 1.12.10, `@neon/realtime` 0.2.1 → 0.2.2.
- Isolated out-of-tree Nix build and install check passed:
  `/nix/store/s8blqs5223bwlbh8i8hj69vac3bq2rsd-neon-cli-9.9.10` (no GC root).
  Version, help and the four SDK imports passed in a scratch HOME.
- Fake credentials against a loopback API: 9.6.0 and 9.9.10 behave the same under the
  probe guards (no browser, no refresh, credential bytes unchanged).

After the reviewed host activation, run the normal readiness check and authenticate each new MCP client.
The local PostgreSQL MCP DSN targets a local database; the Director's bounded read-only probe
returned AUTH_FAILED. Local containers were deliberately not changed while a separate migration agent
was active. This remains a separate diagnostic HOLD, not a Neon CLI or hosted MCP failure.
