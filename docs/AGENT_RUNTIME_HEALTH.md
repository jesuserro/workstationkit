# Agent Runtime Health and persistent user sessions

This is the common, on-demand preflight for Codex, Claude Code, OpenCode,
native OpenCode Go, Cursor CLI, Neon CLI, Vercel CLI and HOME Desktop Commander.
It extends the [Neon v1.0.63 pattern](NEON.md) and addresses the CLI/session
boundary in the previous internal review.
The existing Vercel and Neon MCP connections do not authenticate their CLIs.

```bash
make agent-runtime-health             # offline, versions and store presence
DOTFILES_VERCEL_SCOPE=jesus-erro DOTFILES_VERCEL_PROJECT=jesuserro.com \
  make agent-runtime-health PROBE=1    # bounded identity/project/status reads
python3 -B scripts/agent_runtime_health.py --probe --json --timeout 3 \
  --vercel-scope jesus-erro --vercel-project jesuserro.com
```

Scope accepts the team slug or ID; project accepts its name or ID. Both are
required; there is no automatic project linking. The JSON must identify the
requested project. The scope must match the `whoami` team's slug or ID, and
project `owner.slug` must match that team's slug. Legacy responses may instead
match `accountId` to the team ID. When both ownership fields are present, both
must agree; contradictory, null or missing ownership evidence stays HOLD.
Personal scopes without matching team evidence stay HOLD. The `home-wsl`
profile defaults the non-secret `DOTFILES_VERCEL_SCOPE=jesus-erro` and
`DOTFILES_VERCEL_PROJECT=jesuserro.com` through `home.sessionVariables`;
the office profile has no such defaults. Explicit environment/CLI selectors
remain available. Never put a token in an argument.

## Evidence and gates

| Field | Meaning |
| --- | --- |
| `path` / `installed` | Executable found in this process's PATH; not proof of auth |
| `version`, `pin`, `version_state` | Sanitized observed version; Vercel/Neon exact repository pins; other package versions are not guessed from a lock hash |
| `auth` | Store presence, provider-local readiness or verified identity, as explicitly reported |
| `execution` | An actual read-only request, local readiness, or NOT_PROBED; never inferred from PATH/auth |
| `probes.*` | Exact spawned PID, exit code, timeout and fixed outcome; no raw vendor output |
| `quota` | UNKNOWN; no model calls, balance requests or quota inference |
| `gate` | PASS for verified identity/read with acceptable version; HOLD for a demonstrated missing prerequisite, drift or failed probe; UNKNOWN for insufficient evidence |

Offline mode exits 0 (informational). Probe mode exits 1 unless the aggregate
gate is PASS. Codex, Claude and OpenCode report native store presence only;
they do not get PASS from having a file. Go uses the existing
`scripts/opencode_go_smoke.py --harness opencode --check` mechanism with ambient
API keys removed. It reads OpenCode's native store, preferring `opencode-go`
over legacy `opencode`; CREDENTIAL_AVAILABLE proves only local availability.
Pi's independent store cannot satisfy this check. Execution and quota remain
unverified; OpenCode `opencode v2.3.0` is reported as version `2.3.0`.
Use the existing, separately authorized
`pkc-opencode-go-smoke` only when model execution is deliberately requested.
No model prompts are part of either default or `--probe` mode.

Cursor's `status --format json` can exit zero when unauthenticated, or report
authenticated after a failed identity request. PASS requires actual user
identity fields. Cursor probes copy only the access token into a private,
disposable store. This native build requires a token pair before `getMe`, so
the snapshot substitutes a non-secret refresh-disabled marker; it never copies
the real refresh token. An expired access token cannot be renewed by this
probe. Vercel snapshots likewise copy only the access token (`token`).
Cursor account auth is separate from
`cursor-agent mcp login neon`; the latter grants only the MCP client session.
The report retains Neon's independent declared MCP/read-only/OAuth fields.

All children use no stdin/TTY, an isolated working directory, an environment
allowlist and a timeout per command (default 5 seconds, range 1–15). Version
checks use a scratch HOME. The supervisor waits/reaps its own exact PID and
kills only its own process group on completion/timeout, never finds processes
by name. Output is privately captured, bounded on read, validated, and reduced
to fixed categories; exceptions and account/project bodies are not logged.
No endpoint, billing-key, debug or tunnel-key overrides enter the children.

## Official persistence and human login

Home Manager publishes `AGENT_CLI_CREDENTIAL_STORE=file`, the official Cursor
CLI setting for an owner-only, persistent file store. It publishes no session
file and performs no migration. Existing sessions in another credential store
are not converted automatically. On Linux the installed Cursor build uses
`${XDG_CONFIG_HOME:-$HOME/.config}/cursor/auth.json`; keep the same HOME/XDG
directories in interactive shells and agent/DC processes.

The HOME DC systemd unit also declares `AGENT_CLI_CREDENTIAL_STORE=file` and
the HOME profile's Vercel selectors: services do not source shell session
variables. This is declarative configuration only; this correction does not
activate Home Manager, reload systemd or restart the running service.

Vercel owns `${XDG_DATA_HOME:-$HOME/.local/share}/com.vercel.cli/auth.json`.
Its official CLI also recognizes legacy `~/.now` and XDG `now` directories.
Home Manager leaves those mutable stores alone. Nix upgrades replace binaries,
not user sessions. No keys, credentials or secret-file links are added to
Dotfiles, SOPS, command arguments or diagnostic logs.

Human steps when HOLD says AUTH_REQUIRED (run yourself in a private WSL terminal):

```bash
# Cursor account, no browser auto-open and no IDE launch:
AGENT_CLI_CREDENTIAL_STORE=file NO_OPEN_BROWSER=1 cursor-agent login
# Open the displayed URL yourself, complete consent, then rerun the preflight.

# Vercel account; suppress browser launch and open the displayed URL yourself:
BROWSER=/bin/false vercel login
# Complete the displayed device/login flow. Do not paste its code or URL into logs.

# Validate through the sanitized reporter, never paste raw account output:
DOTFILES_VERCEL_SCOPE=jesus-erro DOTFILES_VERCEL_PROJECT=jesuserro.com \
  make agent-runtime-health PROBE=1
```

Agents never run these login commands. No billing change, new key, logout,
browser launch, IDE launch or credential rewrite is a recovery step here.
Cursor and Vercel probes read private temporary snapshots, removed on exit;
Vercel receives only the existing access token in its native file format and
no refresh token, so diagnostics cannot rotate the user's session. A session
requiring renewal remains HOLD until an explicit native renewal or human login. Cursor snapshots contain only
its account access token plus a non-secret refresh-disabled marker (the real
refresh token is never copied), so the native status command cannot start a
refresh flow. Native original files and permissions stay untouched.

Persistence after shell/WSL restart and HM activation is **PENDING**, not
proven by unit tests. After an authorized future activation, use a new WSL
terminal and compare `make agent-runtime-health PROBE=1` with the same explicit
selectors. Repeat after the human's planned WSL restart, from both a terminal
and DC. Compare only sanitized categories and native file modes/mtime locally;
do not copy credentials. Login alone does not establish model quota.

## Authentication lifecycle and opt-in renewal (v1.0.67)

```bash
DOTFILES_VERCEL_SCOPE=jesus-erro DOTFILES_VERCEL_PROJECT=jesuserro.com \
  make agent-runtime-health RENEW=1     # RENEW=1 implies PROBE=1
python3 -B scripts/agent_runtime_health.py --renew --json --vercel-scope S --vercel-project P
make neon-readiness RENEW=1             # Neon only
```

Default and `PROBE=1` stay read-only: an expired snapshot is **reported, never
renewed**. Expiry is read from native-store metadata only (Vercel `expiresAt`,
Neon `expires_at`, refresh-token *presence*); token values are never read into
output. Probe rows then carry fixed fields:

| Field | Values |
| --- | --- |
| `auth` | `AUTH_EXPIRED` = stored session past its expiry (not proof a login is needed) |
| `recovery` | `RENEW_AVAILABLE` (refresh token present, run `RENEW=1`), `LOGIN_REQUIRED` (no refresh token or the issuer rejected it; human `login`), `NONE` |
| `session` / `session_after` | `{state, expires_at (epoch s), refresh}` before / after a renewal attempt |
| `renewal` | `NOT_REQUESTED`, `NOT_ATTEMPTED` (prerequisite missing, e.g. no scope/CLI), `NOT_NEEDED`, `NOT_APPLICABLE` (API key, keyring, unreadable), `RENEWED`, `UNPROVEN`, `TRANSIENT_FAILURE`, `LOGIN_REQUIRED`, `FAILED_UNCLASSIFIED` |

`RENEW=1` makes exactly **one** native attempt per tool, only when the stored
session is expired and a refresh token exists: Vercel
`whoami --json --non-interactive --scope S --global-config <native dir>`; Neon
`me --output json --no-analytics` (or `projects list --org-id` when
`NEON_ORG_ID` is set) with the production OAuth host left reachable. The native
CLI refreshes and rewrites its own store; this tool never copies, rotates or
edits credentials, passes no token argument/env, opens no browser, has no TTY,
never calls `login`, and never retries. Timeout is 10–15 s (Neon up to 60), the
process group is reaped.

`RENEWED` is claimed only when the read succeeded **and** the stored expiry
moved later than before; a successful read with no expiry change is `UNPROVEN`.
`TRANSIENT_FAILURE` (timeout/network/5xx/429) leaves `auth=AUTH_EXPIRED` and
`recovery=RENEW_AVAILABLE`: retry later by hand. `LOGIN_REQUIRED` is definitive
(no refresh token, `invalid_grant`-class rejection, or the CLI asking to sign in
again); only then does a human run `vercel login` / `neon login`. Anything else
is `FAILED_UNCLASSIFIED`, never presented as a login requirement. After a
Vercel `RENEWED`/`UNPROVEN`, the usual private-snapshot identity and project
reads still decide the gate. Cursor is unchanged (its snapshot cannot refresh).
Remaining limit: a timeout can kill the CLI mid-rotation; re-run `PROBE=1` to see
the real store state before any login.

## Maintenance and DC recovery

`make maintenance-run` keeps its existing Windows → Linux maintenance path.
Before evaluating its clean approved checkout, it validates the single private
HOME host selector with `scripts/home_mcp_host_selector.py` and passes it only
to impure HOME evaluation. Missing, malformed, placeholder, wrong-owner/mode or
host-mismatched input blocks before activation; the value is never reported.
The office build remains pure and does not consume the HOME selector. A
provisioned HOME activation independently refuses the public placeholder or a
kernel-host mismatch before the write boundary.
If candidate activation fails, maintenance automatically invokes the previous
generation only after its generated tunnel unit proves the same validated
`ConditionHost`; missing, placeholder, or different conditions refuse recovery
without reporting either hostname.
Before mutations it captures the offline common preflight in
`runtime-health-before.json` alongside the existing inventory baseline.
The final stage stores `runtime-health-after.json` and appends a structured
table to the single `tooling.md` / HTML report. The human-invoked
`make maintenance-run` explicitly requests one native Vercel/Neon renewal
if eligible; direct `--tooling-report` without `--renew` stays read-only.
The normal probe timeout is five seconds; native renewal is separately
bounded. The report shows the actual aggregate gate and specific actionable
causes; deliberately unprobed model execution or DC remote routes do not
generate a warning. A real HOLD, malformed evidence or failed probe remains
a warning. No models, login, browser, timer or service. Do not run maintenance
as a health check: use the default or `PROBE=1` for read-only inspection.

DC diagnostics read only selected `systemctl --user show` properties, the
exact `MainPID` executable under `/proc`, and loopback HTTP status for
`/readyz`, `/health/control-plane`, `/health/mcp`. No credential environment,
process command line or journal payload is printed. `NeedDaemonReload=yes`,
active tunnel-client version drift and failed readiness become HOLD. Local
HTTP 200 is LOCAL_READY, never proof of authenticated ChatGPT tool execution.
The separate `session=NOT_PROBED` and `incident_cause=UNPROVEN` fields preserve
that boundary even when local checks pass. This command cannot establish the
state of the Director's independent Desktop Commander session.
`NRestarts` counts systemd automatic restarts in this lifecycle; it says nothing
about child retries, host reboots or end-to-end availability.

The existing unit already uses `Restart=on-failure`, a 10-second retry, a
30-second stop timeout and cgroup cleanup; tunnel-client supervises its own
stdio child. There is no demonstrated cause justifying another watchdog or
an automatic restart of an active service. Readiness failure needs evidence
at both layers. See [the tunnel runbook](runbooks/home-mcp-tunnel.md) for independent
terminal diagnosis, including user-manager and condition failures.

When the bus is inaccessible, the result is manager UNAVAILABLE/HOLD, not a
claim that DC crashed. From an **independent local terminal**, a human may run:

```bash
systemctl --user show home-mcp-tunnel.service \
  -p LoadState -p ActiveState -p SubState -p Result -p NRestarts \
  -p MainPID -p NeedDaemonReload -p ConditionResult
systemctl is-active user@$(id -u).service
loginctl show-user jesus -p State -p Linger
curl --max-time 3 --noproxy '*' -fsS -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:49187/readyz
```

If inactive/failed, inspect the demonstrated prerequisite and bounded journals
locally; redact before sharing. Only after fixing that cause may the human
start the unit with `systemctl --user start home-mcp-tunnel.service`. If active
and ready, leave it running. Any required daemon-reload/restart belongs to a
later explicitly authorized maintenance window from that independent
terminal, followed by these checks and a read-only tool call through ChatGPT.
Never restart the tunnel through itself or restart WSL as a diagnostic shortcut.

## Validation

```bash
nix develop --command python3 -m pytest tests/python/test_agent_runtime_health.py \
  tests/python/test_neon_readiness.py tests/python/test_tooling_report.py -q
make agent-validate-changed
make test-pkc
make workstation-check
git diff --check
```

Tests use disposable stores and fake CLIs for success, no auth, drift, timeout,
malformed/mismatched responses, secret suppression, no TTY, PID cleanup and
service/readiness failure. They do not establish live account access or
restart persistence.

## Reading a maintenance-run report (v1.0.66)

Evidence: manual-maintenance run `20261127T192622Z-34840` (HOME, after a Home
Manager activation). Expected diagnostics versus drift:

| Row | Verdict | Why |
| --- | --- | --- |
| Cursor `path=MISSING`, `version=UNKNOWN` (auth `STORED_UNVERIFIED`) | **Defect, fixed** | The maintenance process kept a `PATH` without `~/.local/bin`, so `cursor-agent` was not found although the tooling inventory (absolute path) saw `2026.11.19-f005e9d`. The probe now falls back to `$HOME/.local/bin`. |
| Vercel `SCOPE_PROJECT_REQUIRED` | **Defect, fixed** (the diagnostic itself is correct) | `DOTFILES_VERCEL_SCOPE/PROJECT` come from the new generation's `hm-session-vars.sh`, which a pre-existing process never inherits. When unset, the two non-secret values are now read as text (never sourced) from `~/.nix-profile/etc/profile.d/hm-session-vars.sh`. Explicit env/flags win; nothing is invented, and without a source it still reports `SCOPE_PROJECT_REQUIRED`. |
| Neon `AUTH_EXPIRED` | Expected | Stored token is expired; diagnostics never refresh or log in. Human: check `neon me --output json --no-analytics` (the native CLI may renew its own session); if authentication really fails, use `neon login`, then re-run with `PROBE=1`. |
| DC `LOCAL_READY` + `TUNNEL_UNVERIFIED` | Expected | Local readyz only; the ChatGPT route is not proven. |
| `STORED_UNVERIFIED` (Codex/Claude/OpenCode) | Expected | Credential presence is not a login. |
| Gate `HOLD` | Expected | Stays visible until evidence exists; never hidden. |

A new process (fresh login shell, or a re-run after activation) already sees the
new generation; only long-lived callers need the fallbacks above.

## WinGet `Logitech.OptionsPlus` exit `-1978335090`

Read-only evidence (`%LOCALAPPDATA%\dotfiles\maintenance\manual-runs\<run>\winget-results\logs\windows-winget-upgrade-001-Logitech.OptionsPlus.log`,
identical in runs `20261127T173521Z-27528` and `20261127T192622Z-34840`):
WinGet reports (es) *"A newer version was found, but the installer technology
differs from the currently installed version. Uninstall the package and install
the newest version."* Installed `2.9.1013853`, candidate `3.0.1024647`. This is
a package-technology mismatch, not a transient failure; retrying will not pass
and the row stays `FAILED` (never PASS).

Recommendation (human, Windows, not automated): back up Logi Options+ settings,
`winget uninstall Logitech.OptionsPlus`, then `winget install Logitech.OptionsPlus`
(or keep 2.9.x and accept the recurring FAILED). Do not add `--force`; it does not
bypass this check.

## Host PATH resolution and headless Cursor startup

Binary lookup uses the process `PATH`, then `~/.local/bin`, then the current
Home Manager profile (`~/.nix-profile/bin`), for the runtime reporter and the
Neon CLI check alike. Maintenance, systemd and headless launches may inherit a
`PATH` that predates the current generation; before this fallback a minimal
`PATH=/usr/bin:/bin` reported Codex, Claude, OpenCode, Vercel and Neon as MISSING
while Cursor (in `~/.local/bin`) was found. The Neon CLI executable is `neon`
(there is no `neonctl` here). The fallback only locates executables; it does not
prove auth or execution.

Headless Cursor (`cursor-agent` 2026.11.22). Everything below comes from local
`--help` output only: it confirms which flags exist, not what the CLI actually
spawns. No model was run and no MCP server was started to produce this table.

| Need | Flag listed by local `--help` |
| --- | --- |
| Non-interactive run | `-p/--print` with `--output-format text\|json\|stream-json` |
| Read-only task | `--mode plan` or `--mode ask` |
| Trusted workspace without prompt | `--trust`; target with `--workspace <path>` |
| Approve configured MCP servers | `--approve-mcps` |
| Per-server control | `cursor-agent mcp list` (inspection); `enable` / `disable <id>` (changes local server state; not used here) |

No per-invocation flag to select MCP servers appears in the help. Not verified here:
which servers a given invocation spawns, whether omitting `--approve-mcps` avoids
spawning them, and how `--approve-mcps` behaves at startup. A previous headless
startup was observed to be slow with many child processes; it is not established
that `--approve-mcps` was used in that run, nor that every configured server
started. Listing servers with `mcp list` is not evidence of startup behaviour.
This repo does not change Cursor's global MCP config or approvals.
