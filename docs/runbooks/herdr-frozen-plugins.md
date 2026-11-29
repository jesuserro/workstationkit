# Herdr frozen plugins (default-off registry contract)

Issue #5 contract: native Herdr 0.9.5 serves as the DXK cockpit while the
frozen PKC compatibility plugins (`nicosuave.memex`, `persiyanov.reviewr`)
stay **registered but disabled** in the plugin registry, so their startup and
worktree event hooks never execute. No uninstall, no pin change, no
reactivation, no new daemon or orchestration. Pins:
[`config/herdr-plugins-pin`](../../config/herdr-plugins-pin);
reconciler: [`scripts/reconcile-herdr-plugins.sh`](../../scripts/reconcile-herdr-plugins.sh).

## Frozen reconcile invariant (fail-closed)

Both pinned registrations must already exist and match before any write.
A missing entry, a pin mismatch, an ambiguous enabled/disabled state, or a
failed registry read aborts with **zero mutations** — frozen reconcile never
installs, fetches, links or updates. The reason is a verified Herdr 0.9.5
behavior: re-registration (`plugin install` / `plugin link`) resets
`enabled=true`, so any automatic install path would itself re-activate a
frozen plugin (or leave it enabled when a later freeze fails). Registering or
re-pinning a plugin is therefore a deliberate, separate operator action with
the Herdr CLI, followed by a re-run of the reconcile. Existing correctly
pinned **enabled** entries may be frozen only through the supported
server-mediated `herdr plugin disable`; already-disabled entries are left
alone, so a fully frozen machine reconciles offline. Root policy flags stay
in place as defense-in-depth.

## Audit evidence (2026-11-29, read-only + isolated experiments)

Pinned hook semantics, verified against the pinned checkouts in the live
registry (memex `a205ca710c21a9d62419fa4ad33d7cb00237a30f`, reviewr
`1760576166ac0e76e80a70ed76a31cae3f75a6a3`):

- **memex startup hook** (`herdr/plugin.sh`, `startup` mode): exits
  immediately unless `index_on_startup=true`:
  `[ "$index_on_startup" = "true" ] || exit 0`. With the WSK root flag
  `index_on_startup = false` the hook process runs at each server start but
  does nothing: no index, no background process. The flag is re-read from
  `$HERDR_PLUGIN_CONFIG_DIR/config.toml` on every run.
- **reviewr event hooks** (`worktree.created` / `worktree.opened` →
  `bin/herdr-reviewr --action auto-open`, `src/actions.rs`): validates its
  config, performs an idempotent launch-link repoint
  (`~/.local/state/herdr/plugins/persiyanov.reviewr/bin`, plus `~/.local/bin`
  only when that directory already exists), then returns before any workspace
  read or pane write when `auto_open` is false. Effects are neutralized, but
  the binary still executes on every worktree event.

Herdr 0.9.5 registry mechanisms, verified only in an isolated registry (temp
`HOME`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, unique
`HERDR_SOCKET_PATH`; isolation proven by an empty registry before any
mutation — `HERDR_HOME` does **not** isolate the plugin registry on 0.9.5):

- Offline registry operations (no server): `plugin list`, `plugin install`,
  `plugin link`, `plugin config-dir`.
- Server-mediated only: `plugin enable`, `plugin disable`,
  `plugin action list`. Without a server they fail `server_not_running` and
  leave the registry file untouched (no partial write).
- `plugin disable <id>` flips only the `enabled` boolean in
  `$XDG_CONFIG_HOME/herdr/plugins.json`: manifest, pinned source and install
  record are preserved, unrelated entries are untouched, the call is
  idempotent, and `plugin enable <id>` reverses it exactly.
- Upstream docs and a marker experiment agree: `[[startup]]` hooks run "once
  for each **enabled** plugin" — a disabled plugin's startup hook does not
  run at server start.
- Re-registration resets the state: `plugin install` / `plugin link` over a
  disabled entry re-registers it **enabled**. This is exactly why the WSK
  reconciler has no automatic install path: it fail-closes on missing or
  off-pin entries instead, and `--check` requires the disabled state.

## Live transition (2026-11-29, operator-owned)

The Director performed the one-time offline two-flag registry migration at
10:02: both `enabled` flags flipped to `false` in
`$XDG_CONFIG_HOME/herdr/plugins.json` while the default server was stopped,
after proving the byte-equivalent state transition in an isolated registry
first and keeping a backup of the file. The live `engineering` Herdr session
and the both-disabled registry are the expected end state; `make
herdr-plugins-check` passes against it. No agent session wrote the live
registry or started/stopped any server for this transition.

## Operator steps (smallest safe reversible path, supported CLI only)

1. Precondition: Home Manager `herdr` 0.9.5 on PATH (already true on the
   workstation; no activation needed for this runbook).
2. Start Herdr normally (the DXK cockpit start). One-time cost while the
   plugins are still enabled: the memex startup hook executes once and exits 0
   immediately (flag-gated, proven above); reviewr's event hooks do not fire
   at server start (they are event-driven).
3. Freeze both compatibility plugins from any terminal while Herdr runs:

   ```bash
   herdr plugin disable nicosuave.memex
   herdr plugin disable persiyanov.reviewr
   ```

   Only the `enabled` bit changes; pins, installations and unrelated
   entries (for example the DXK-owned `jesuserro.cockpit`) are preserved.
4. Verify offline:

   ```bash
   make herdr-plugins-check
   ```

   Until step 3 has been run, this check fails by design with the exact
   freeze hint (`BAD: ... is enabled; frozen default-off requires disabled`).
5. Reversibility: `herdr plugin enable <id>` is a manual operator decision.
   WSK never re-enables a plugin; the root policy flags stay in place so even
   a manual re-enable keeps the hooks flag-gated inert.

`make herdr-plugins-reconcile` automates exactly this end state under the
fail-closed invariant above: it aborts with zero mutations when a
registration is missing, off-pin, ambiguous or the registry read fails; it
disables only correctly pinned enabled entries (requiring a running Herdr
server, with fail-closed guidance otherwise); it leaves already-disabled
entries alone and re-upserts the root policy flags. A missing or off-pin
registration is resolved deliberately by the operator (register/re-pin with
the Herdr CLI), then the reconcile is re-run.

If a freeze is required **before** the first server start with zero hook
executions: Herdr 0.9.5 offers no supported offline disable (enable/disable
are server-mediated). The only offline alternative is a direct
`$XDG_CONFIG_HOME/herdr/plugins.json` edit flipping `"enabled": false` for
the two ids while the server is stopped. It is byte-equivalent to the
supported disable (the server reads the registry at startup) but it is an
unsupported, undocumented operation: prove it in an isolated registry, back
up the file, and prefer the supported CLI path, whose first-start exposure is
already flag-neutralized. This is how the live transition above was performed
(one-time, operator-owned, backup kept).

## Isolated experiment protocol (for future audits)

```bash
ISO=/tmp/opencode/herdr-iso-<unique>
mkdir -p "$ISO"/{home,xdg-config,xdg-data,xdg-state}
export HOME="$ISO/home" XDG_CONFIG_HOME="$ISO/xdg-config" \
  XDG_DATA_HOME="$ISO/xdg-data" XDG_STATE_HOME="$ISO/xdg-state" \
  HERDR_SOCKET_PATH="$ISO/herdr.sock"
herdr plugin list        # must print "No plugins installed." (isolation proof)
herdr plugin link <local synthetic plugin dir>
nohup herdr server &     # isolated headless server on the unique socket
herdr plugin disable <synthetic id>
herdr server stop
```

Never run these experiments against the default `HERDR_SOCKET_PATH` or the
real `HOME`/`XDG_CONFIG_HOME`; never start the default server from an agent
session. The default server start and the two live `plugin disable` calls
belong to the human operator in their visible cockpit.
