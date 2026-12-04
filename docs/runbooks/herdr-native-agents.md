# Native Herdr Agents compatibility and process-presence supplement

WSK #16 adds two independent, opt-in compatibility surfaces for the native
Windows Herdr App with WSL Core:

1. a separate native `agent-processes` mod that supplements, but never replaces,
   Herdr's built-in Agents mod; and
2. an additive Cursor Agent lifecycle hook adapter for terminals where Cursor
   does not report OSC 7501 itself.

The implementation is intentionally not wired into the shared Capacity profile
while WSK #15 is changing that profile. Apply the small integration steps below
only after #15 merges. No provider hook, global layout, authentication, IDE, JEC
or live Core configuration is changed by the source increment.

## Evidence and ownership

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
WSK owns the native supplemental panel and the opt-in host hook files.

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

## Director-only integration after WSK #15 merges

Do not apply these edits in the #16 worktree while #15 is active. Re-read the
post-merge files and retain #15's Local CI panel, positions and 50/50 center.

1. In `scripts/herdr_app_profile.py`, inside `render`, after the pinned-source
   loop and before layout rendering, stage the new local mod:

   ```python
       local_mod = ASSETS / "agent-processes"
       for file in sorted(local_mod.iterdir()):
           if not file.is_file():
               continue
           data = file.read_bytes()
           if file.suffix == ".js":
               data = data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode())
           payload[f"mods/agent-processes/{file.name}"] = data
   ```

2. In `config/windows/herdr-app/capacity-static.json`, add this entry under
   `capacity`, so adopt/verify/restore fingerprints the new static assets:

   ```json
   "agent-processes": [
     "fallback.js",
     "main.js",
     "mod.json",
     "native_agent_status.py"
   ]
   ```

3. Keep the approved Capacity layout unchanged. The native Agents panel is the
   single default agent list. The process-presence mod is a diagnostic only,
   default off; do not insert an always-visible sibling or fork the native
   Agents mod. Use a disposable or explicitly selected optional layout for
   diagnostics. Preserve the Local CI block, sidebar order and center weights.

4. In `tests/Makefile.tests`, add the three new Python test paths to the
   explicit `test-pkc` list next to `test_herdr_app_profile.py`, so CI does not
   silently omit them:

   ```make
   "$(CURDIR)/tests/python/test_herdr_agent_processes_mod.py" \
   "$(CURDIR)/tests/python/test_herdr_native_agent_hooks.py" \
   "$(CURDIR)/tests/python/test_herdr_native_agent_status.py" \
   ```

   The mod test invokes `tests/js/herdr_native_agents_fallback.test.mjs` with
   Node's built-in runner; no separate JavaScript dependency or Make target is
   needed.

5. Run the focused tests and the existing `test_herdr_app_profile.py` contracts,
   then perform the profile dry-run/apply against the selected disposable or
   explicitly authorized App home. The existing profile backup/rollback owns
   the mod files. No layout or provider hook activation is implied by merging
   the source files alone.

## Operator install, upgrade and rollback

These are post-merge operator steps, not actions performed by #16. First apply
the integrated WSK profile using the existing
[Windows/WSL profile runbook](herdr-app-windows-wsl.md). Then select the actual
Cursor hooks file and a **new**, owner-only backup outside Git and the App home:

```bash
export HERDR_NATIVE_AGENT_HELPER="$HERDR_PROFILE_APP/mods/agent-processes/native_agent_status.py"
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

The source increment does not claim these live acceptance steps:

1. With hooks absent, verify the built-in Agents rows and controls are unchanged.
   The supplemental panel shows the current unreported OpenCode and any external
   Claude/Cursor processes as presence only, without duplicate native rows.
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
