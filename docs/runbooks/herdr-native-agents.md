# Native Herdr Agents compatibility and process-presence supplement

WSK #16 adds two independent, opt-in compatibility surfaces for the native
Windows Herdr App with WSL Core:

1. a version-pinned extension generated locally from Herdr's built-in Agents mod,
   adding process-presence rows in the same list; and
2. an additive Cursor Agent lifecycle hook adapter for terminals where Cursor
   does not report OSC 7501 itself.

The upgrade is explicit and reversible. The installed Capacity layout is never changed. No provider hook or authentication is changed by installing the source increment alone.

## Evidence and ownership

For personal WSK implementation, launch each worker in an existing native
Capacity space with DevXKit 1.19. Verify task-tab placement on the registered
Core separately from native provider status. The compatibility supplement
below reports process presence where applicable. Follow the
[implementation launch procedure](../AGENT_WORKFLOW.md#personal-wsk-implementation-launch).

The inspected baseline is App 0.1.20, WSL Core 0.1.23 and DevXKit 1.18.0. Core
0.1.23 documents status as program-supplied OSC 7501 and has neither `hc report`
nor a status-report RPC. Relevant upstream contracts are the
[Core protocol](https://github.com/herdrdev/herdr-core/blob/v0.1.23/schema/README.md),
[herdr-app#98](https://github.com/herdrdev/herdr-app/issues/98),
[herdr-core#42](https://github.com/herdrdev/herdr-core/issues/42), and
[DXK #60](https://github.com/jesuserro/devxkit/issues/60).

DevXKit owns portable process discovery and native launch/identity evidence. The
mod only executes `devxkit agent status --json`; it does not rescan `/proc`,
inspect raw command lines or environments, read transcripts, or infer activity.
WSK owns the single-list extension and opt-in host hook files.

A sanitized local read-only check of this implementation terminal found both
`HC_TERMINAL_ID` and `HC_TERMINAL_SOCKET` present, an owned Unix Core socket, a
live Core record whose cwd equals this worktree, and exactly one DXK OpenCode
`RUNNING` process matching the Core foreground PID and cwd. Core reported
`reported=false` and `status=null`. The native foreground descriptors' device
matched the root terminal's controlling PTY, while tool subprocesses had no
controlling tty. This verifies placement, the PTY comparison and the need for
the supplement; it is not a model or provider-lifecycle smoke test.

## Provider behavior

| Provider | Native reported status | Supplemental DXK process evidence | WSK lifecycle adapter |
| --- | --- | --- | --- |
| Codex | Built-in Agents remains authoritative whenever present | Supported by current DXK | None; no missing native protocol is assumed |
| Claude Code | Built-in Agents remains authoritative whenever present | Supported, including external processes with no tty | None; no hidden-console or tty assumption is added |
| Cursor Agent | Built-in Agents remains authoritative whenever present | Supported by current DXK | Opt-in `sessionStart`, `beforeSubmitPrompt`, `stop`, `sessionEnd` adapter |
| OpenCode | Built-in Agents remains authoritative whenever present | Supported by current DXK | None |
| Pi | Built-in native Pi reports remain untouched | Current DXK 1.18 has no Pi process discovery, so no Pi fallback row is claimed | None implemented without verified lifecycle evidence |

`RUNNING` and `UNKNOWN` are displayed as **process presence**, never as working,
idle, done, blocked, success or failure. `UNKNOWN` is labeled `state unknown`.
The supplement clears its rows on command, schema or freshness failure rather
than leaving stale evidence on screen.

Native rows keep all built-in ordering, grouping, pin, focus and status behavior.
Supplemental rows have no click action, pin, focus, kill, peek or other native
control. An exact terminal label is shown only when one live terminal matches
the DXK PID, provider and cwd. Multiple or mismatched candidates remain
unassociated. Native-address matches are suppressed, and an unassociated process
with the same provider and exact cwd/worktree as a reported native row is also
suppressed conservatively to avoid duplicates. Ambiguous same-provider rows with
unknown cwd are withheld too. A nested native agent with no such evidence cannot
be mapped; the implementation does not guess.

## Cursor lifecycle and safe OSC delivery

The additive hook maps only actual Cursor events. The version 1 `hooks.json`
shape, stdin JSON contract and `stop.status` values follow the reviewed
[Cursor hook contract](https://cursor.com/docs/hooks):

| Cursor event | OSC state |
| --- | --- |
| `sessionStart` | `idle` |
| `beforeSubmitPrompt` | `working` |
| `stop` with `status == "error"` | `error` |
| other `stop` outcomes | `idle` |
| `sessionEnd` | `clear` |

There is no `blocked` mapping: the reviewed Cursor contract does not provide a
pure approval-observation event that cannot also decide the approval. Process
presence never generates these events. `done` is not used as a task verdict.

The adapter emits only a fixed ASCII OSC 7501 sequence with `app=cursor`; no
prompt, model, transcript or arbitrary hook field is copied. A declared
`hook_event_name` must match the installed event. Invalid or oversized payloads,
unknown events and runtime failures produce no output and exit zero so reporting
cannot approve, deny or otherwise alter provider behavior.

Delivery requires all of the following:

- inherited `HC_TERMINAL_ID` and an absolute, existing, current-user Unix
  `HC_TERMINAL_SOCKET`;
- an exact live `hc get TERMINAL_ID --json` record on that profile;
- no conflicting pre-existing native status (a `cursor-agent` report is treated
  as native and preserved); and
- an inherited writable descriptor or `/dev/tty` whose device equals the root
  terminal process's controlling PTY, parsed from `/proc`.

A tty-less hook is a no-op. The adapter never opens `/proc/PID/fd/*` for output,
attaches to another console, writes `CONOUT$`, changes permissions, discovers a
different Core, or assumes hook stdout reaches the native pane. If Cursor later
reports natively as `cursor-agent`, the adapter yields. A future native report
named exactly `cursor` is not distinguishable from this adapter; retire the hook
when native Cursor reporting is available.

The inspected real `~/.cursor/hooks.json` had schema version 1 and one
`sessionStart` command referencing the legacy `herdr-agent-state.sh` TUI hook.
Its command was not printed or changed. The installer preserves every existing
entry and appends only the four native commands. The legacy `HERDR_ENV` path is
therefore still the only WSK hook active in the TUI, while the new adapter needs
`HC_*` in the native App. Possible existing OSC/native Cursor writers, malformed
files, symlinks and conflicting WSK paths fail closed.

## Native integration (opt-in)

The approved Capacity geometry and panel order are unchanged. The compatibility upgrade applies
four bounded edits to the native Agents source from Herdr App v0.1.20,
[upstream Apache-2.0 source](https://github.com/herdrdev/herdr-app/blob/v0.1.20/defaults/mods/agents/main.js).
The normalized source SHA-256 must match the pinned upstream hash; otherwise
it refuses to modify the App. It generates an independent local `wsk-agents`
mod from the verified installed source because Herdr rewrites its bundled mods
at startup. No upstream source is vendored in Git. Only the existing Agents
block changes its mod reference; the original mod remains intact. The same
Agents list contains read-only `Present · status unknown`
rows only where native status is missing and DXK confirms a project process or
an exact terminal association. Unassociated home/provider daemon processes
are excluded. There is no standalone supplement.
Native rows and their controls are unchanged.

With Herdr closed, use the same private backup/rollback contract as Local CI:

```bash
python3 scripts/herdr_app_profile.py agents-dry-run \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_AGENTS_BACKUP" --wsl-machine wsl
python3 scripts/herdr_app_profile.py agents-apply \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_AGENTS_BACKUP" --wsl-machine wsl
```

The original native source stays untouched; the changed layout is backed up. Re-adopt the
profile under a new manifest path; the new helper assets are included. Roll back
before reapplying a changed native source or upgrading an unsupported App
version. No automatic patching of unknown versions.

## Operator install, upgrade and rollback

These are post-merge operator steps, not actions performed by #16. First apply
the explicit Agents upgrade above. Then select the actual
Cursor hooks file and a **new**, owner-only backup outside Git and the App home:

```bash
export HERDR_NATIVE_AGENT_HELPER="$HERDR_PROFILE_APP/mods/wsk-agents/native_agent_status.py"
export HERDR_CURSOR_HOOK_BACKUP="/private/new/cursor-hook-backup"

python3 scripts/herdr_native_agent_hooks.py plan \
  --hooks "$HOME/.cursor/hooks.json" --helper "$HERDR_NATIVE_AGENT_HELPER"
python3 scripts/herdr_native_agent_hooks.py apply \
  --hooks "$HOME/.cursor/hooks.json" --helper "$HERDR_NATIVE_AGENT_HELPER" \
  --backup "$HERDR_CURSOR_HOOK_BACKUP"
```

The plan prints counts only, not existing commands. Apply preserves the original
file mode and exact pre-install bytes in the private backup. Repeating apply with
the same helper is idempotent and creates no backup. A normal profile upgrade
replaces the helper at the same path, so hook commands need no rewrite. Start a
new Cursor Agent session for lifecycle acceptance; do not restart an existing
worker merely to load hooks.

Roll back hooks **before** rolling back the profile, so no command points at a
removed helper:

```bash
python3 scripts/herdr_native_agent_hooks.py rollback \
  --hooks "$HOME/.cursor/hooks.json" --backup "$HERDR_CURSOR_HOOK_BACKUP"
```

Then use the matching profile rollback from the existing runbook. Hook rollback
refuses if Cursor hooks changed after installation; preserve and review that
later edit rather than overwriting it. To change helper paths, roll back the old
hook installation first and make a new backup for the new installation.

## Native acceptance checklist

For each future App or provider version, verify these live acceptance steps:

1. With hooks absent, verify the built-in Agents rows and controls are unchanged.
   The same Agents list shows unreported DXK-confirmed project processes as
   presence only, without duplicate native rows.
2. Confirm an external process row has no native action and no terminal label;
   confirm an exact PID+provider+cwd native match has a terminal label but still
   no supplemental control.
3. In a new native Cursor tab, verify `HC_TERMINAL_ID` and `HC_TERMINAL_SOCKET`
   and use actual Cursor lifecycle events for `idle → working → idle/error`.
   Inspect only that tab with `hc get "$HC_TERMINAL_ID" --json`. If the hook has
   no matching PTY, it must remain unreported and the process row must remain;
   this is a supported safe degradation, not a reason to bypass tty boundaries.
4. Verify a native Codex/Claude/OpenCode/Pi report, when available, stays in the
   built-in Agents panel and is not replaced or duplicated by the supplement.
5. Verify the legacy Cursor TUI `sessionStart` entry remains present and the new
   commands are inert without `HC_*`. Do not infer a successful TUI run from the
   JSON structure alone.
6. Check Capacity's Local CI and existing panels, lateral order, usage rows and
   50/50 terminal/Git Graph center after #15 integration. Test App restart and
   Core restart; no process history is persisted as current activity.

Focused synthetic tests are `test_herdr_native_agent_status.py`,
`test_herdr_native_agent_hooks.py`, `test_herdr_agent_processes_mod.py`, and
`tests/js/herdr_native_agents_fallback.test.mjs`. They use no real provider
session, credentials, model call or live global configuration.


## ThinkPad acceptance, 2026-12-04

- DXK 1.19.0 native App launch: real Claude and OpenCode interactive sessions
  reported native `blocked` and `idle`, respectively, without a model prompt.
- The installed `cursor-agent` entrypoint opened Grok Build with an auth-blocked
  native report. No sign-in or provider configuration was changed. A real Cursor
  lifecycle remains unverified on this version; DXK did not discover that process.
- A real Claude print-mode process waiting on a pipe, with no model request and
  no native terminal, was displayed in the same Agents list as `Present · status
  unknown`. No duplicate or second panel was visible.
- A synthetic Cursor hook event sequence delivered `working`, `idle`, and `clear`
  through the actual installed Core PTY. This is transport acceptance, not a
  claim of a live provider lifecycle.
- Herdr overwrites bundled mods on restart. The generated custom mod and its
  hook helper survived a restart; the Local CI block and 50/50 geometry remained.
  The initial direct patch attempt was rolled back before the durable upgrade.
- Pi stopped at its workspace trust dialog without an OSC report; no persistent
  trust or provider configuration was changed. Pi native lifecycle and process
  discovery remain unverified.

## Cursor launch identity drill

Use the opt-in WorkstationKit `wsk-cursor-agent` entrypoint for Cursor tasks.
The official vendor installer manages `~/.local/bin/cursor-agent` and its
release target under `~/.local/share/cursor-agent/versions/<release>/cursor-agent`.
The launcher resolves only that dedicated alias and requires a canonical regular
executable at the versioned location before forwarding arguments.

1. Run `wsk-cursor-agent --check` in the intended WSL terminal (or
   `bin/wsk-cursor-agent --check` from this checkout before activation).
   This checks the path and switch presence without running the vendor CLI.
2. The switch record is `grok-switch.json` under `$CURSOR_CONFIG_DIR`, otherwise
   `$XDG_CONFIG_HOME/cursor`, otherwise `~/.cursor`. Whitespace-only overrides
   fall through to the next location. Any record at the selected
   path, including a dangling symlink, yields HOLD. Missing or unexpected
   executable targets and uncertain filesystem results also yield HOLD.
3. On HOLD, stop. The operator owns vendor recovery using the official
   [installer](https://cursor.com/install) and vendor guidance. Repeat the
   check after recovery. The launcher leaves vendor aliases and config intact.
4. After a successful check, use `wsk-cursor-agent` as the provider executable
   for an authorized visible native launch without a task prompt. Inspect the
   actual foreground UI and native provider report in the assigned tab before
   sending any assignment or prompt. Grok, ambiguous identity or unknown
   provider status remains HOLD. A versioned vendor executable has previously
   opened Grok. The path/switch check establishes only the preflight conditions.

Do not probe Cursor with the generic `cursor --version`. From WSL it reached
the Windows remote shim, which unexpectedly bootstrapped Cursor Server and
cleaned old installations. Use only `wsk-cursor-agent --check` and inspect the
actual UI. A native Core report of `reported=false` / `status=null` means the
status is unknown: it stays HOLD, even when the provider answers in the tab.

The launcher reserves the standalone `--check` invocation. Other arguments are
forwarded unchanged after the same preflight. It performs no signature or
provenance verification. No global command routing is required.

## Cursor native status drill, 2026-12-25 (#16)

Installed Cursor CLI `2026.12.23-045d656` launched real Cursor Auto in a native
tab with no prompt. The project `sessionStart` hook fired with the matching
event, and `HC_TERMINAL_ID`/`HC_TERMINAL_SOCKET` were present. Its fds 0/1/2
were not TTYs, and opening `/dev/tty` failed with `ENXIO`. Native status stayed
unknown. Core 0.1.23 has no status-report RPC, so the adapter correctly stayed
a no-op. The sanitized record is in a private local probe outside Git.

Result: **HOLD**. Do not fake a status, write through `/proc/*/fd` or another
TTY, or edit global hooks to force one. Use the fallback provider for tasks
that need a native status, and keep #16 open until Cursor or Core provides a
supported report path.

Dot has no direct webhook for completion of a private worker. While the
director is attached, wait on the exact attempt with
`devxkit event wait-receipt`. After the atomic owner-only receipt and a
successful native ledger pass, an optional authorized rendezvous can post one
opaque comment on a private merged PR with `devxkit event wake-private`. That
comment is a wake hint only: it carries no result, receipt contents or CI
evidence. Keep a scheduled fallback. Follow
[DXK private worker wake](https://github.com/jesuserro/devxkit/blob/main/docs/events.md#private-worker-wake).
Keep private repository names, PR numbers, actor IDs and tokens out of this
runbook. Product-PR and CI notifications remain a separate GitHub path.

## Opt-in ACP observation route

This opt-in personal route records Cursor ACP session evidence. It is not
native Herdr OSC 7501 status. Keep [herdr-core#42](https://github.com/herdrdev/herdr-core/issues/42)
and WSK #16 open. Do not fake OSC, force hooks, or treat ACP, process,
session or receipt records as native Agents status. WorkstationKit owns this
personal workflow. DevXKit portable commands stay unchanged.

Launch with `devxkit herdr native-launch` in the existing Capacity space and
the exact managed worktree. Use the explicit human tab name
`Cursor ACP · <task>`. Verify placement separately from native status.
Core 0.1.23 has no `hc report`. A live vendor `node`/`index.js` process in
the exact cwd, including a sampled PID and start time, does not prove native
status. A Core record with `reported=false` and `status=null`, or a native
panel of unknown, stays unknown. The real Cursor process can also deny
access to its /proc exe and cwd links after startup; do not bypass that
restriction or infer an active agent from the wrapper process alone.

Use installed `acpx` 0.19.4 and `wsk-cursor-agent` in that worktree with the
existing vendor login. Cursor Auto is model `default[]`. `--auth-policy skip`
uses that login only; it does not start a new login, PIN or API-key flow.
Use only permissions approved for that launch. The 2026-12-25 dogfood used
`--approve-all` after explicit authorization. Point `--mcp-config` at a
private JSON file whose `mcpServers` value is an empty array
(`{"mcpServers":[]}`). An empty object fails validation. This route does not
change authentication, hooks or global installs.

For the visible tab, prompt with `--format text`. That stream shows the
readable reply and a `[done]` line with `end_turn`. Keep `--format json` for
machine diagnostics, private status, receipts and ledger gates. The user sees
the clean terminal; machine history stays private. Do not copy raw session
contents into Git or shared reports.

Do not infer the provider from acpx text. The default textual label can still
say `codex` when `--agent` is overridden. Confirm `agentCommand` privately with
`acpx --format json … sessions show <name>` (the full response can contain
private history; retain only the needed metadata). The JSON `status` command
reports the model and queue state. Empty `request_token_usage` and
`cumulative_token_usage` are unknown, not zero consumption; use the existing
quota-axi snapshot for subscription windows.

After the turn, close the session, then export. Export before close fails
while the queue owner is locked. Inspect the export return code and confirm
the archive mode is `600`.

```bash
ASSIGNED_WORKTREE="/path/to/assigned-worktree"
EMPTY_MCP_CONFIG="/path/to/empty-mcp.json"
SESSION_NAME="assigned-session"
TASK_FILE="/path/to/task.md"
ARCHIVE="/path/to/owner-only/archive.json"

# Launch first with native-launch: exact worktree, Capacity space,
# tab name "Cursor ACP · <task>". Add permission flags only when that
# launch is explicitly authorized.

ACPX_TEXT=(
  acpx
  --agent "wsk-cursor-agent acp --trust"
  --cwd "$ASSIGNED_WORKTREE"
  --format text
  --auth-policy skip
  --model "default[]"
  --mcp-config "$EMPTY_MCP_CONFIG"
)

"${ACPX_TEXT[@]}" sessions new --name "$SESSION_NAME"
"${ACPX_TEXT[@]}" prompt -s "$SESSION_NAME" -f "$TASK_FILE"
"${ACPX_TEXT[@]}" sessions close "$SESSION_NAME"

acpx --format json \
  --agent "wsk-cursor-agent acp --trust" \
  --cwd "$ASSIGNED_WORKTREE" \
  --auth-policy skip \
  --model "default[]" \
  --mcp-config "$EMPTY_MCP_CONFIG" \
  sessions export "$SESSION_NAME" --output "$ARCHIVE"
# Inspect the export exit code, then confirm mode 600.
```

The empty `mcpServers` array means the ACP client delegates no MCP servers.
It does not guarantee that the agent has no native globally configured MCP
servers.

Observed on 2026-12-31 with acpx 0.19.4 and Cursor Auto `default[]`: native
`devxkit herdr native-launch` used the exact managed worktree and Capacity
space, and the human tab name `Cursor ACP · <task>`. A native `--format text`
prompt showed the readable reply and `[done]` `end_turn`. After close, a
`--format json` `sessions export` wrote an owner-only archive (mode `600`)
with the exact agent command and turn `stopReason`. A full docs task also
completed in text mode, despite optional `cursor/update_todos` method-not-found
warnings. Such warnings are not evidence of failure or success by themselves.
Keep private JSON status and the atomic receipt with the exact ledger and gates.

Observed protocol facts from the 2026-12-25 Cursor Auto ACP dogfood, still
distinct from native Herdr state:

- Raw `initialize` and `session/new` used protocol version 1 and reported
  `currentModelId` `default[]` with the model name Auto.
- `--model auto` and `--model default` were rejected. Omitting `--model`
  also returned `default[]`.
- `--auth-policy fail` demanded `cursor_login`. `--auth-policy skip` used
  the existing login.

Those ACP records remain local session evidence. They do not become native
Herdr Agents rows. Core 0.1.23 can still report `reported=false` and
`status=null`. Keep #16 open. The director verifies the final result and
timing independently. A live ACP worker is not proof that the assignment is
working or done until that observation.
