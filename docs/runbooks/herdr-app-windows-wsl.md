# Herdr App on Windows with WSL Core

WorkstationKit owns this opt-in Windows profile. Herdr App and Core own the
machine registration, spaces, tabs, worktrees, and private settings. DevXKit
owns portable development operations. The older Herdr TUI uses its own runtime
and provisioning.

## Engineering Cockpit

The profile installs Capacity, Metro, Mission Control, Power Tools, T3, Board,
Agent Usage, Knowledge, and Health. The Capacity Start menu launcher selects
Capacity even if the App is already running. Capacity splits the graph and
terminal equally. Open the picker with Ctrl+Shift+L. Health retains the
`operations-lab` layout ID for existing shortcuts.

For a new install, provision the native Windows App and its shipped assets
first. The Agents enhancement verifies the native Agents source from App
0.1.20 before deriving its copy. Use the same WSL distro and Linux user as the
registered Core. The source checkout supplies the path for the two read-only
maintenance diagnostics. The installer binds the App path and exact registered
machine name, which may differ from the WSL distro name. Python 3 and Git
stage the profile. Node and native provider CLIs are needed only by the panels
that use them. Complete GitHub and provider sign-in in the local sessions that
own it.

Use the [clean install procedure](#clean-install-dry-run-apply-and-rollback) for a new App home.
To migrate an installed lab profile, close the App only when you can do so
without disrupting active work. Set `HERDR_PROFILE_APP` to the App home as
seen from WSL, `HERDR_PROFILE_MACHINE` to the registered Core name, and
`HERDR_PROFILE_BACKUP` to a new private directory outside the App home.

```bash
python3 scripts/herdr_app_profile.py hec-dry-run \
  --app-root "$HERDR_PROFILE_APP" --wsl-machine "$HERDR_PROFILE_MACHINE" \
  --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py hec-apply \
  --app-root "$HERDR_PROFILE_APP" --wsl-machine "$HERDR_PROFILE_MACHINE" \
  --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py rollback \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_PROFILE_BACKUP"
```

The migration reconciles the nine layout files, their mods and managed
keybindings. Settings, unrelated layouts, and optional locally installed
Omarchy panels stay in place. Metro uses the native Files and Changes panels,
initially hidden, with the approved Overview and navigation. The optional
Omarchy diff wrapping and embedded graph are unavailable through the portable
native fallback. Power Tools omits the optional Spotify slot. Its work sheet
stacks Git Panel, a fixed Git Diff block, and the active tab's terminal at
45/45/10 weight. Only Power Tools sets the fixed-diff props. In that layout,
Git Panel sends diff requests to the fixed block instead of splitting a pane.
The block follows the focused tab, accepts only that tab's requests, and
clears its view when the tab changes. Other layouts keep upstream behavior.
Clean installs
omit the separately managed Usage Bar and use pinned upstream OpenCode
collectors. Reconciliation retains an existing Usage Bar and an existing
OpenCode fallback. Agent Usage keeps its own provider-specific availability
and relies on local sign-in and session data. Pipelines uses the registered
WSL Core's native GitHub CLI identity. Health shows ACPI thermal zones when
Windows exposes them. It samples Windows and WSL separately and pauses periodic
sampling while hidden.

To reproduce spaces on another host, keep a private inventory of name, machine,
and folder from the App's read-only listing:

```bash
umask 077
herdr-app.exe ls | jq '[.spaces[] | select(.folder != null and .folder != "") |
  {name, machine, folder}]' > "$PRIVATE_SPACE_INVENTORY"
```

Use the native App to add missing spaces after verifying each folder exists on
its target Core. Reuse matching spaces already present. The Board operates across
all spaces by default. A local `board.core-spaces` shared preference can list
the exact space names classified as Core. Keep aliases and this inventory
outside Git. Machine registration, provider auth, sessions, and private
App settings belong to App/Core and the operator. Electrical and connector
readings depend on the target host's available telemetry.

The HEC layout chooser opens from the layout name or **Ctrl+Shift+L**.
It starts on **All**, with Capacity first. Use **Engineering**, **Knowledge**,
**Infrastructure**, or **Labs** to filter the list. A check mark identifies
the active layout. Existing layout shortcuts still work.

The chooser always lists the nine layouts managed by HEC. The native
`herdr.layouts()` API lists layout IDs in the App's `layouts/` directory.
When those IDs are present, the chooser adds Android Devices and Synology NAS to
**Infrastructure** and Supervision, Git History, and Timeline to **Labs**.
If the API is unavailable, the chooser shows only the managed layouts.
Synology NAS also needs a reachable TCP port. When the chooser opens with the
NAS layout installed, it runs the pilot's `probe.py` once on the WSL Core with
a 4-second limit. The entry appears only if DSM or SMB accepted a TCP
connection. A failure, timeout, missing private configuration, or unreachable
result hides it until the chooser opens again. The layout-name button and
redraws do not probe, and no timer repeats the check.
The Android layout installer does not patch the chooser.

### Optional Synology NAS pilot

Opt in by placing a private `local.json` in the App home's
`mods/wsk-synology-nas/` directory before running the HEC profile dry-run and
apply. Use the [synthetic example](../../tests/fixtures/herdr/synology-local.json)
as a schema example. Set `host` to a private IPv4 address and list only the
Windows share names you intend to browse. An optional `size` on each share and
the `snapshot` fields are recorded observations. Keep the file outside Git and
leave out credentials. The profile manages the NAS layout and mod files through
its regular backup and rollback. It leaves `local.json` in place.

Open **Infrastructure → Synology NAS**. **Check TCP** tests DSM port 5000 and
SMB port 445 from the WSL Core on demand. A reachable port only establishes that
TCP responded. The dated snapshot supplies the status sidebar and the recovery
hold when the recorded filesystem check says `FAIL`. Select a share to request
one Windows SMB directory listing. The request uses the existing Windows
session, rejects reparse-point traversal, and shows metadata for up to 500
entries. If access is unavailable, the recorded inventory remains visible.

For shell access, create or reuse a native WSL tab named **NAS** in the App
space you use for the pilot, then select it from the layout's native tab bar.
The layout does not embed a terminal. It opens no SSH session and performs no
storage writes or recovery operations.

Update a dependency by selecting a concrete upstream revision and verifying the
license, notices and installed entry points. Update `sources.json` and rebase
its narrow patches against a fresh stage. Run the pinned profile tests, check
the staged mods with `herdr-app check` using an isolated `HERDR_APP_HOME`,
and inspect all nine views on a disposable App setup before live reconciliation.
DevXKit continues to provide launch placement and Local CI evidence. The
WorkstationKit profile owns the presentation and installation.

### Git refresh concurrency

HEC reconciliation stages Git Graph and Git Panel from their existing
third-party pins and applies the WorkstationKit patches. The installed mod
IDs, layout references and manual refresh actions stay the same. Reconcile
checks the installed Git mod files against the prior pinned WSK versions
and the candidate before writing. If it reports unadopted drift, retain
the locally modified file and review it against the pinned source before
running reconcile again.

Git Graph runs three repository status reads per scan or picker batch,
down from eight. The explicit bulk-fetch path is capped at four, down
from eight. Capacity's existing observation-only patch keeps that path
disabled. Folder refresh issues up to three Git commands at once,
down from seven. Git Panel refresh issues the six reads in two batches of
three. Its background repository peek runs two status reads at a time
and waits at least 60 seconds between rounds, up from 30 seconds. The
existing visible-panel, app-focus, refresh and adaptive-backoff guards
remain in place. Git Graph's remote history polls every 45 seconds when
idle and reads other remote spaces on demand. A failed refresh keeps the
last rendered history for that repository and shows a stale banner. An
unavailable newly selected repository shows its own error. These are per-path limits. Watchers, windows and other
panels can still run concurrently.

Capacity declares history-only paths for the two Windows-mounted vaults.
Entering a matching vault or using Graph's Refresh reads commit and ref
metadata. Graph skips working-tree status and background refresh for those paths.
The last valid history stays visible with **Stale history · Refresh failed** if
a refresh fails. An earlier visit's result cannot replace the current Graph.
If Core refuses a foreground read with "execs are running already", Graph retries it once
after about 2.5 seconds. A folder, scope or newer refresh cancels that retry, a second
refusal stays an error until Refresh, and timer polls never retry.

Metro still lists the vault repos, branches, and worktrees. It skips vault
change counts, including the diff and untracked-file line counts used for
those badges. Power Tools' Git Panel offers **Manual refresh · Scan vault**
for an explicit worktree read and excludes vaults from repository-list peeks.
The native Files and Changes drawers start closed in Capacity and Metro.
When opened, they share the installed App's status cache. Changes still
computes its diff statistics and selected-file preview. These explicit
drawers can be slow on Windows-mounted vaults. Pipelines discovers repository
and default-branch metadata through the registered Core.

Use the existing HEC dry run and rollback with a fresh private backup.
Review local layout or mod drift before applying. For a live comparison,
record the same spaces, drawer visibility and refresh sequence with the full
CI slot idle. In Herdr App use the App-only restart command if reload is
needed. Verify Core and terminal identities before and after the change,
then restore the prior layout and space. Run
`node tests/js/herdr_graph_availability.mjs STAGE/mods/git-graph` against the
patched pin to check the Graph behavior. The [HOME WSL profile](wsl-home-resource-economy.md) is a separate
operator action.

## Native Windows workspace

[Issue #30](https://github.com/jesuserro/workstationkit/issues/30) declares a
`Windows` space in [the HEC workspace fixture](../../config/windows/herdr-app/hec/windows-home.json).
It uses the native App's existing **This computer** Core and the Windows
user's home. Keep the App's default Core on Windows and register WSL as a
separate machine as described below. Use the existing WSL Python and the running Windows App
through WSL interop. The helper probes native PowerShell for its home and
prefers a verified PowerShell 7. If the WSL PATH has no working `pwsh.exe`, it
checks native Windows PowerShell 5.1. Use `--pwsh` with an absolute WSL path
to a working native `pwsh.exe` to require the PowerShell 7 probe. The App
and its Windows Core should run under that same Windows user with the shell
command available. In App arguments, the home remains a Windows drive path.

Set `HERDR_PROFILE_EXE` to the WSL path of the running App executable. Set
`HEC_PRIVATE` to an operator-owned directory on the WSL filesystem outside
Git and the App home, with mode 0700. Use new filenames for each capture.
The inventory contains only space IDs, names, registered machine names and
folders. Keep it private alongside local machine registration and SSH
configuration.

```bash
python3 scripts/herdr_windows_workspace.py inventory \
  --app "$HERDR_PROFILE_EXE" --inventory "$HEC_PRIVATE/spaces.json"
python3 scripts/herdr_windows_workspace.py plan \
  --inventory "$HEC_PRIVATE/spaces.json"
```

`inventory` reads the open App's cached space model. `plan` works from the
private snapshot and the local PowerShell probe, with no App call. A Windows
space with the expected name and home returns `reuse`. Treat a same-name
local conflict as an operator review. WSL space records are available for
review and the existing manual recreation procedure above.

After review, use one writer and leave space creation idle in the App while
applying. `apply` reads a fresh inventory, reuses the current Windows space
if it matches, and otherwise saves the inventory before asking the App to
create a single space with `focus: false`. It leaves existing spaces, tabs,
the nine views, the Capacity launcher and keys untouched.

```bash
python3 scripts/herdr_windows_workspace.py apply \
  --app "$HERDR_PROFILE_EXE" --inventory "$HEC_PRIVATE/before-windows.json"
```

For rollback after a create, capture a new inventory and compare it with
`before-windows.json`. Check the returned space ID, the local machine
(JSON `null`), and the native home. If the response was lost, verify the
unique new matching ID before taking action. Close only that space in the
native UI after checking its terminals, since closing ends them. A `reuse`
result has no rollback action. The inventory records identities for this
comparison and recreation. Core owns the terminal sessions.

### Optional Android Devices view

The [Android runbook](android-native.md) covers the optional Windows tools
and the dedicated Android Devices view. Its terminal area shows the active
Herdr host tab.

### Native Files in Capacity

Select **Windows** and its PowerShell tab in Capacity. The existing native
Files panel follows the active pane's machine and working directory. App
0.1.20 keeps panel visibility at layout scope. To browse briefly and restore
the default, run these controls in order from WSL against the open App:

```bash
"$HERDR_PROFILE_EXE" do layout.select --stack panel-body --child files
"$HERDR_PROFILE_EXE" do layout.show --id panel
# Browse in the native App, then restore Capacity before returning to WSL.
"$HERDR_PROFILE_EXE" do layout.hide --id panel
```

The Director verified selecting the Windows space, opening and hiding the
panel, and returning to the original WSL tab with Capacity active. The
reconciler leaves selection and layout visibility under operator control.

### Remote storage HOLD

The installed App 0.1.20 and Windows/WSL Core 0.1.23 support this local
workflow. The audit also checked DevXKit 1.19.1, native PowerShell 7.7.0
and the 5.1 fallback. No version changes are required.

Keep the NAS on HOLD until backup and ext4 repair are complete. App
0.1.20's Files panel resolves the focused machine and uses Core for
directory listing and previews. Core 0.1.23's SSH transport runs
`hc connect` on the destination. That command can start a stopped Core.
With a missing or incompatible Core, interactive registration can offer
to copy the binary, and `--install` permits the copy without a prompt.
Registration also enables reconnection. These are operational remote
actions. Keep registration out of this workflow. After repair and explicit
approval, use an existing read-only SFTP account outside HEC for browsing
if the NAS already provides one.
[App Files source](https://github.com/herdrdev/herdr-app/blob/v0.1.20/defaults/mods/files/main.js)
and [Core machine documentation](https://github.com/herdrdev/herdr-core/blob/v0.1.23/docs/machines.md).

## Native prerequisites

Use an already provisioned Windows Herdr App with its native Core and a WSL 2
distribution with Herdr Core installed. The layout baseline was cloned from App
0.1.18. Windows `hc machine add --via` requires Core 0.1.20 or newer. Confirm
compatible builds using the operator's installed App and Core versions.
See the [App changelog](https://github.com/herdrdev/herdr-app/blob/master/CHANGELOG.md)
and [Core changelog](https://github.com/herdrdev/herdr-core/blob/master/CHANGELOG.md).

If the distro has yet to be registered, the operator can run this in Windows
PowerShell after verifying the distro name with `wsl.exe --list --quiet`.
Reuse a registration that already connects to the desired distro. Set
`$Distro` and `$Machine` to local values first.

```powershell
hc machine add --via ('wsl.exe -d "{0}" -e sh -c' -f $Distro) --name $Machine
```

Open the intended existing spaces on that machine. The exact Herdr machine name
is the value passed to profile rendering and the GitHub board binding. It can
differ from the WSL distro name. Usage and GitHub helpers need Python 3 and
Node.js respectively on the registered WSL machine. The GitHub board also needs
the operator's native `gh` identity or the upstream-supported credential
environment reference.

## Adopt an installed personal Capacity profile

Use this path when the App already has the approved Capacity layout, including
the Codex/Cursor/Pi usage row, the local Go fallback, and separate Claude Code
and OpenCode Go chips. Keep the existing Start menu launcher. Set
`HERDR_PROFILE_APP` to the Windows App home as seen in WSL and
`HERDR_PROFILE_MANIFEST` to a new file under a private WSL directory outside
Git and the App home. With the App closed so its files are stable, run:

```bash
python3 scripts/herdr_app_profile.py adopt \
  --app-root "$HERDR_PROFILE_APP" --manifest "$HERDR_PROFILE_MANIFEST"
python3 scripts/herdr_app_profile.py verify-adoption \
  --app-root "$HERDR_PROFILE_APP" --manifest "$HERDR_PROFILE_MANIFEST"
```

Adoption leaves the approved assets in place. The owner-only manifest records
the App path and SHA-256 digests of the four static layouts, keys, settings and
allowlisted Capacity dependency files, including Git Graph, CI Dash, Pipelines
and Monitor helpers, icons and embedded notices. It contains no file contents. The
manifest covers usage mod entry points, the local Go helpers, static icons, and
any installed overrides of Capacity's native mod entry points. Other local mods,
machine registrations, private bindings and runtime files stay in the App's
ownership. This record detects drift and is specific to the installed path.
Restoration uses the original private snapshot and its separate manifest.

The command checks required static files and expected compatibility markers
before creating a manifest. Verification checks the same requirements and
then compares the saved hashes. The operator owns review and re-adoption under
a new manifest path after intentional changes. Rollback of adoption is
retiring the manifest, since adoption changes only that record. Actual App
rendering and provider readiness require separate operator validation.

The preserved Pi chip invokes `pi auth check --provider ID --no-refresh --json`
for `openai`, `openai-codex`, and `opencode-go`. It reports readiness without
emitting credentials or generating model output. Adoption does not invoke
those commands or run any of the mods.

## Restore the approved private Capacity profile

Keep the original snapshot and its manifest in an owner-only WSL directory
outside Git. Use a snapshot from your own trusted capture. Its manifest verifies
file integrity and the capture retains machine-specific code and paths. Point
`HERDR_PROFILE_SNAPSHOT` at the directory containing `manifest.json` and `app/`,
`HERDR_PROFILE_TARGET` at a separate disposable App home for rehearsal, and
`HERDR_PROFILE_BACKUP` at a new private WSL directory outside both trees.

```bash
python3 scripts/herdr_app_profile.py restore-dry-run \
  --snapshot "$HERDR_PROFILE_SNAPSHOT" --app-root "$HERDR_PROFILE_TARGET" \
  --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py restore \
  --snapshot "$HERDR_PROFILE_SNAPSHOT" --app-root "$HERDR_PROFILE_TARGET" \
  --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py rollback \
  --app-root "$HERDR_PROFILE_TARGET" --backup "$HERDR_PROFILE_BACKUP"
```

Restoration verifies each selected file against the original SHA-256 manifest
before planning writes. The allowlist covers Capacity, its runtime mod assets,
the three lab layouts, Timeline Lab assets, the four existing layout files,
keys and static settings. Other layouts, secondary layout dependencies such
as Omarchy and Over9k, editor metadata, launcher files, machine registration,
auth, mod settings, logs, layout state, sessions and caches stay outside
restoration. A disposable App home needs separately provisioned native Core
and any secondary layout dependencies. The exact Capacity bits include local
Usage Bar and Go helpers and use the original machine binding. The public
profile stages portable WSL bindings from pinned sources instead.

For an operator-authorized restore into an existing App home, close the App
first. Apply saves previous managed bytes before the first change. Use rollback
with the same App home and backup after a partial application or to undo a
successful restore. Keep the private backup outside Git.

## Clean install, dry-run, apply and rollback

From the same WSL distro, set `HERDR_PROFILE_APP` to the Windows App home as
seen in WSL and `HERDR_PROFILE_MENU` to the Windows user's Start menu Programs
directory as seen in WSL. Use `wslpath -u` to convert Windows paths. Set
`HERDR_PROFILE_MACHINE` to the exact registered name and
`HERDR_PROFILE_BACKUP` to a new private directory on the WSL filesystem,
outside the App home and Start menu. Keep the App closed during apply and
rollback to avoid concurrent config writes. Core can keep running.

```bash
python3 scripts/herdr_app_profile.py dry-run \
  --app-root "$HERDR_PROFILE_APP" --start-menu "$HERDR_PROFILE_MENU" \
  --wsl-machine "$HERDR_PROFILE_MACHINE" --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py apply \
  --app-root "$HERDR_PROFILE_APP" --start-menu "$HERDR_PROFILE_MENU" \
  --wsl-machine "$HERDR_PROFILE_MACHINE" --backup "$HERDR_PROFILE_BACKUP"
```

The clean-install profile is a separate baseline. It refuses to overwrite an
installed Capacity with a Usage Bar slot or a local Go fallback. Existing
settings outside the static preference schema also stop clean-install apply
before backup. Dry-run stages exact commits in scratch storage and lists the
proposed file changes. Use `--sources DIR` to read existing Git clones named for the keys in
`sources.json` under DIR instead of fetching. Local
working-copy modifications are ignored. Applying writes the backup manifest
before the first replacement. Existing unrelated mods and files are left in
place. The profile replaces the managed keys and settings as whole files.

Use **Herdr - Capacity** in Start to open the App and select Capacity. It
tries the CLI against the running App first, starts the App when the status
call fails, and gives up after a 30-second budget. `HERDR_APP_EXE` overrides
the Windows executable path. For a nondefault App home, set Herdr's native
`HERDR_APP_HOME` in the Windows environment to match `--app-root`. The
launcher uses the host PowerShell execution policy. The installed PowerShell
script travels with the Start menu entry.

Click the layout name beside the tabs or press **Ctrl+Shift+L** to open
the four-workspace chooser. Bare function keys remain available to terminal tools. Use **Ctrl+Shift+P** for the App command palette.
The Capacity Start menu entry opens Capacity by default.

| Shortcut | Layout |
| --- | --- |
| Ctrl+Shift+F7 | Metro · project and worktree navigation |
| Ctrl+Shift+F8 | Capacity · terminal, quotas, Git Graph, CI and agents |
| Ctrl+Shift+F10 | Mission Control · cross-project issues and pulls |
| Ctrl+Shift+F11 | Health · WSL monitor and on-demand host storage snapshot |
| Ctrl+Shift+F9 | Supervision · Over9k |
| Ctrl+Shift+F12 | Git History Lab |

Timeline Lab remains available in installed profiles through the native App
palette or `layout.switch` with the name `timeline-lab`. Health keeps the
`operations-lab` layout ID so existing shortcuts and layout state still resolve.
Follow the [manual health and storage procedure](../MANUAL_MAINTENANCE.md#comprobación-preventiva-de-almacenamiento)
for interpreting the snapshot and planning any maintenance.

### Upgrade an installed cockpit

Close the App. Use the existing App directory, registered WSL machine and a
new, private backup directory. Preview with `cockpit-dry-run`, then use
`cockpit-apply` after operator approval. The upgrade retains the installed
layouts' panel definitions and updates their tab chrome. It replaces the
Operations Lab layout with Health using the same ID. The backup contains the
previous static files, including Operations Lab and the updated keybindings.

```bash
python3 scripts/herdr_app_profile.py cockpit-dry-run \
  --app-root "$HERDR_PROFILE_APP" --wsl-machine "$HERDR_PROFILE_MACHINE" \
  --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py cockpit-apply \
  --app-root "$HERDR_PROFILE_APP" --wsl-machine "$HERDR_PROFILE_MACHINE" \
  --backup "$HERDR_PROFILE_BACKUP"
python3 scripts/herdr_app_profile.py rollback \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_PROFILE_BACKUP"
```

On the native desktop, launch Capacity and verify the active label, all four
picker destinations, direct keys and both Lab routes. Check Capacity quotas,
Local CI, Agents, and equal Git Graph/terminal widths at the usual window
sizes. Open Health, run the snapshot, confirm its host and guest readings,
then verify the stale message and a second refresh. Also check the unavailable
paths when using a disposable profile without Windows interop or Docker.

Use Mission Control's GitHub setup on a WSL repository space to bind the
canonical repository root and registered machine to the intended GitHub owner,
repository, and account. The issues and pulls panels show all configured
bindings. Use these panels for tracked issue and PR exceptions. Open the linked
PR to verify required checks and review for the exact revision before acting.
Use Capacity's existing Local CI details for WSL runner exceptions:

| Local CI evidence | Operator interpretation |
|---|---|
| Current run is FAIL | A terminal failure at the displayed revision. Inspect the failed gate in the run details. |
| DevXKit reports cleanup `unknown` and the row shows HOLD | Human follow-up is needed to verify cleanup before retrying or treating the machine slot as free. |
| Evidence is missing, stale or unsupported and the row shows UNKNOWN | Verify observation on the registered Core as the runner's user. The run outcome is unresolved. |

These are worktree and run observations. GitHub remains the authority for
review and hosted checks. No additional view is needed to inspect either
source. Existing configuration and native authentication stay where the
operator manages them. Refer to the pinned
[Mission Control configuration schema](https://github.com/CiprianSpiridon/herdr-mission-control/blob/594284673251bf085d2395b301868147de6e7ca3/docs/configuration.md)
when reproducing bindings on another host.

```bash
python3 scripts/herdr_app_profile.py rollback \
  --app-root "$HERDR_PROFILE_APP" --start-menu "$HERDR_PROFILE_MENU" \
  --backup "$HERDR_PROFILE_BACKUP"
```

Rollback uses the backup from that apply, including if apply failed after
backup creation. It restores previous file contents and removes files that
apply created. It leaves directories and later unrelated files in place. If a
managed file was edited after apply, rollback reports the conflict before
restoring files. Resolve the conflicting file with the backup in hand before
retrying. Keep backups private.

## Local CI monitoring and Windows notifications

WorkstationKit owns a read-only **Local CI** panel in Capacity, between Agents and
Pipelines, and an optional Windows host notifier. [DevXKit
v1.18.0](https://github.com/jesuserro/devxkit/releases/tag/v1.18.0) owns the evidence: the
panel and notifier only call `devxkit ci observe --limit 10` and read observation schema
[v1](https://github.com/jesuserro/devxkit/blob/v1.18.0/src/devxkit/ci/schemas/observation.schema.v1.json)
or [v2](https://github.com/jesuserro/devxkit/blob/v1.18.0/src/devxkit/ci/schemas/observation.schema.v2.json)
(see the [observation contract](https://github.com/jesuserro/devxkit/blob/v1.18.0/docs/ci-observability.md)
and [parallel handoff](https://github.com/jesuserro/devxkit/blob/v1.18.0/docs/runbooks/ci-parallel-handoff.md)).
Nothing here starts CI, opens receipts or logs, adds an HTML dashboard, or changes another
repository. The Capacity centre stays 50/50 (Git Graph and terminal) and every other widget
and the 290 px sidebar are unchanged.

### What it shows

The collector observes explicitly configured Local CI roots and their linked
worktrees. For roots inferred from Herdr spaces, remembered roots or the general
DevXKit repository inventory, a checkout must declare validation commands in
its root `.project.toml`. Generic Git spaces such as vaults stay available in
Herdr. The snapshot reports a count of inferred worktrees skipped for lack of
a CI contract. Use `roots add` for an intentional Local CI registration with
a custom setup. The notifier also uses remembered and configured roots when Herdr
is closed.

On the **WSL machine that runs the CI**, the collector reads the operator's
evidence and displays project, branch, short SHA, stable worktree identity, mode
(full, selective or composite) and execution (sequential or parallel), state, wall elapsed,
gate-count progress (`passed/total`, never time), **every** concurrently running gate with
its elapsed time, dependency, resource and slot waits, limits, wall time versus aggregate
executed and reused time, up to ten recent runs, and a detail dialog on click.

| State | Meaning |
|---|---|
| IDLE | No active run, or the latest run is for another revision than the worktree HEAD (shown as `last: … (other revision)`) |
| RUNNING / WAITING | A live run with a running gate / only gates waiting on a dependency, resource or slot |
| PASS | A complete pass. `PASS selective`, `PASS composite` and `COVERED` are never a full-gate PASS |
| FAIL / TIMEOUT / CANCELLED | Complete run results (`drift` is a FAIL) |
| INTERRUPTED | The runner is dead or replaced; a live child is still reported |
| HOLD | DevXKit reports cleanup `unknown`; shown for the worktree with its run reference |
| UNKNOWN | Evidence unavailable, unsupported schema or an unknown state token |

Unknown values stay unknown. The DAG figure is labelled as a declared dependency-path
estimate and the observed critical path stays unavailable. A snapshot older than 90 seconds,
or a failing collector, shows every row as UNKNOWN; a PASS is never inferred or carried over.
A checkout whose observation times out shows UNKNOWN (`timeout`) and is retried after 60
seconds, so it does not slow the other rows on every refresh. If another collector call is
already refreshing, the panel waits about 2 seconds, then shows the last snapshot under
**Cached snapshot from … ago** with each label marked `(cached)`. The same 90-second limit
applies. The first cold refresh still waits for a slow checkout, up to 25 seconds.
Issue numbers such as `#490` are read from conventional branch names only and are marked
"not proven" in the dialog; DevXKit v1.18.0 provides no verified issue field, and its `agent`
field is always null, so the panel says "none recorded". Local acceptance still comes from
`devxkit ci status` and the configured delivery gates.

### How it works

`mods/local-ci/collect.py` (standard library only) runs on the WSL machine. It lists worktrees
with `git worktree list`, runs `devxkit ci observe` in each (four at a time, 25 s timeout,
read-only, `GIT_OPTIONAL_LOCKS=0`), validates and normalizes only allowlisted fields, and
keeps a six-second snapshot cache. The overview samples every eight seconds
and an open detail view every six seconds. Live worktrees are
re-read on every refresh; idle ones only when the documented evidence directory
(`<evidence-base>/<worktree_id>`) changes or after three minutes. Output carries no commands,
environments, logs, receipt or evidence paths, or absolute paths. State lives outside Git
and the App home, mode 0700/0600, under `${XDG_CONFIG_HOME:-~/.config}/workstationkit/local-ci`
(`config.json`, `preferences.json`) and `${XDG_STATE_HOME:-~/.local/state}/workstationkit/local-ci`.

```bash
python3 .../mods/local-ci/collect.py roots add /path/to/any/worktree   # extra roots
python3 .../mods/local-ci/collect.py prefs show
```

Use `config.json` for a custom DevXKit evidence base when the runner uses one
(`{"roots": [{"path": "/abs/repo", "evidence_dir": "/abs/private/ci"}], "evidence_dir": null}`).
The collector must run as the same user and with the same `XDG_STATE_HOME` as the runner.

### Windows notifications

Herdr's own `notify()` is an in-app toast that exists only while the App is open, so native
notifications use a small host script, `Herdr-LocalCI-Notifier.ps1` (Windows PowerShell 5.1,
no dependency, no registry writes). It polls `wsl.exe … collect.py notify` every ten seconds
and shows what the collector returns. It does not depend on Herdr or any AI agent.

- Events: run start, PASS, FAIL, TIMEOUT, CANCELLED, INTERRUPTED and HOLD (UNKNOWN is off by
  default). Selective and composite results are labelled "not a full gate".
- **Persistent dedup:** the collector records every announced `(worktree, run, event)` in
  its private state, so Windows, WSL or Herdr restarts never repeat a toast. Events are
  claimed before display (at-most-once): a crash in between drops that toast rather than
  repeating it.
- **Baseline suppression:** the first poll (or after unreadable state) records everything
  silently. Later, a newly discovered run is announced only if it is recent (10 minutes; two
  minutes for a newly discovered worktree). Preferences that suppress an event also record
  it, so re-enabling never replays history. More than five events in one poll coalesce.
- **Preferences** (`collect.py prefs set enabled=true sound=false categories.start=false
  modes.selective=false`, `prefs mute PROJECT`; the panel bell and detail dialog toggle the
  same file). **Sound is off by default.**
- Toasts show project, branch, SHA, gate count, mode, duration, issue number and failing
  gate IDs only. They never show commands, logs, receipts, environments or paths.
- **No activation target:** a toast is not clickable and launches nothing. Registering a
  protocol or COM activator would add a host entry point for little value, so a safe details
  target is intentionally not supported yet; open the Capacity panel for details.
- Windows Focus Assist / Do Not Disturb can hide toasts. The script uses the Windows
  PowerShell notification identity, so toasts are labelled "Windows PowerShell". Each poll
  runs `wsl.exe`, which starts the distribution if it was stopped.
- After six consecutive failures it shows one "Local CI monitoring unavailable" toast with
  a short code and shows nothing else until it recovers.

### Upgrade an installed personal Capacity profile

Use this path for an App already adopted as above. The upgrade edits the installed
`layouts/capacity.json` in place (one block after Agents) and adds `mods/local-ci/`; settings,
keys, mod settings, machine bindings, lab layouts and runtime state are not touched. Close
the App first. `HERDR_PROFILE_MACHINE` is the exact Herdr machine name,
`HERDR_PROFILE_DISTRO` the WSL distribution (`wsl.exe --list --quiet`), and
`HERDR_PROFILE_NOTIFIER` an optional Windows directory such as
`%LOCALAPPDATA%\WorkstationKit\LocalCI` as seen from WSL.

```bash
python3 scripts/herdr_app_profile.py local-ci-dry-run \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_PROFILE_BACKUP" \
  --wsl-machine "$HERDR_PROFILE_MACHINE" --wsl-distro "$HERDR_PROFILE_DISTRO" \
  --notifier-dir "$HERDR_PROFILE_NOTIFIER"
python3 scripts/herdr_app_profile.py local-ci-apply \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_PROFILE_BACKUP" \
  --wsl-machine "$HERDR_PROFILE_MACHINE" --wsl-distro "$HERDR_PROFILE_DISTRO" \
  --notifier-dir "$HERDR_PROFILE_NOTIFIER"
```

Omit `--notifier-dir` to install the panel only. The profile must pass the same checks as
adoption first. Because the layout changed on purpose, `verify-adoption` against the old
manifest then reports drift; record a new manifest with `adopt` under a new path. Start
Herdr and select Capacity (`Ctrl+Shift+F8`).

Roll back with the same backup (add the same `--notifier-dir` if it was used). Rollback
restores the layout, removes the files the upgrade created and refuses if any was edited
afterwards:

```bash
python3 scripts/herdr_app_profile.py rollback --app-root "$HERDR_PROFILE_APP" \
  --backup "$HERDR_PROFILE_BACKUP" --notifier-dir "$HERDR_PROFILE_NOTIFIER"
```

The clean-install `dry-run` and `apply` actions ship the same mod and layout and accept the
same optional `--notifier-dir` and `--wsl-distro`.

### Start the notifier and accept it on the native desktop

The upgrade never starts anything. As the operator, in Windows PowerShell:

```powershell
$dir = "$env:LOCALAPPDATA\WorkstationKit\LocalCI"
& "$dir\Herdr-LocalCI-Notifier.ps1" -TestToast   # one labelled synthetic toast, no CI event
& "$dir\Herdr-LocalCI-Notifier.ps1" -DryRun      # prints what would be announced; claims nothing
& "$env:SystemRoot\System32\wscript.exe" //B //Nologo "$dir\Herdr-LocalCI-Notifier.vbs"
```

Stop a resident notifier with `Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
Where-Object CommandLine -like '*Herdr-LocalCI-Notifier*' | ForEach-Object { Stop-Process -Id $_.ProcessId }`.
The scripts run under the host PowerShell execution policy, like the Capacity launcher.
The VBS launcher requires Windows Script Host and the deprecated VBScript engine
(a Windows optional feature on newer builds). It resolves the PowerShell script
and configuration beside itself, waits for the notifier and returns its exit
code without opening a console. If VBScript is unavailable or disabled by policy,
use the existing .cmd for manual operation, or retain the direct PowerShell task
action with -WindowStyle Hidden if a transient console is acceptable. See
[Windows Script Host](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/wscript).

For opt-in logon persistence, install the notifier files through the profile
procedure above, preview with `-DryRun`, and stop any manually launched copy.
Register the task from the Windows account that uses the App. If the task
already exists, inspect its settings before making a change.

```powershell
$task = 'WorkstationKit Local CI Notifier'
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\wscript.exe" -Argument ('//B //Nologo "{0}\Herdr-LocalCI-Notifier.vbs"' -f $dir)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings
Start-ScheduledTask -TaskName $task
Get-ScheduledTask -TaskName $task
Get-ScheduledTaskInfo -TaskName $task
```

To migrate an existing task, first install the new launcher through the profile
procedure above and verify that the task is the notifier for this account.
Stop it, then use `Set-ScheduledTask -TaskName $task -Action $action`
with the action above. Start it again to verify the change.

Verify the task stays Running with the current user's enabled logon trigger,
interactive limited principal, one wscript.exe action pointing to the installed
VBS launcher, IgnoreNew, battery support and no time limit. A Running task or a
successful TestToast command establishes execution. Check notification visibility
separately on the Windows desktop. A safe dedup check uses disposable collector
state and separate poll processes, with no Windows or WSL reboot.

To undo logon persistence, run `Stop-ScheduledTask -TaskName $task` and then
`Unregister-ScheduledTask -TaskName $task` from the registering account.
Do this before rolling back the installed notifier files. Retain the collector
state if you want to preserve deduplication on reinstallation.

Native acceptance (not covered by automated tests) on the real desktop: Local CI sits between
Agents and Pipelines with no clipped neighbours at your usual window sizes; Git Graph and the
terminal are still equal; rows and the detail dialog show a sequential run and a parallel
run (all running gates, waits, wall versus aggregate); HOLD, selective and UNKNOWN look
distinct; the bell and dialog toggles persist; `-TestToast` and a real start/terminal
sequence each raise exactly one toast; restarting Windows, WSL and Herdr repeats none; sound
stays silent unless enabled; no toast mentions an agent, command, log or path.

## Source and compatibility

Capacity, Supervision and Mission Control adapt the native layout from
[Herdr App v0.1.18 under Apache-2.0](https://github.com/herdrdev/herdr-app/blob/v0.1.18/LICENSE).

[The source manifest](../../config/windows/herdr-app/sources.json) pins Metro
(Apache-2.0), Over9k Sidebar (MIT), OpenCode Go Usage (MIT), and Mission Control
GitHub (MIT), plus Git Graph, CI Dash, Pipelines and Monitor (MIT). Capacity
uses the approved 290 px rail with Spaces, Agents, Pipelines, CI runs and
CPU/RAM. Git Graph and the terminal section share equal weights (50/50).
The public patches make Git Graph observational, show CI runs through the
active native `gh` identity, read GitHub pipeline status using the named WSL
Core, and sample CPU/RAM from that Core's Linux procfs. Pipelines relies on
native `gh` auth. Health and Git History Lab reuse the staged Monitor and Git Graph respectively.
Staging retrieves the selected trees from those revisions,
retains upstream license and notice files, and applies the
[profile patches](../../config/windows/herdr-app/patches). Mission Control uses
a WSL backend and a narrow compatibility patch for GitHub pagination and
the `gh` account option. OpenCode uses the upstream collector over WSL. Its
local fallback collector is outside this profile.

The live Usage Bar revision `422ae6576ef69dffe9f48926fe72167739f181a3` has no
verified redistribution license. The profile omits its Codex/Cursor row by
default. `--keep-usage-bar` keeps those slots when the operator already has a
separately sourced compatible mod. That option leaves the existing mod files
under the operator's control.

Metro substitutes the built-in Files and Changes panels for the Omarchy
variants. The inspected Omarchy revision
`257e21bc73f61792ceed2a23240600cd01762af3` ships notices for components but
the license covering the full required mod sources was unverified. Metro's
preview image is omitted. The retained Omarchy key scope is available to an
independently managed Omarchy layout.

This increment was implemented with AI assistance. Fixture checks cover
source retrieval, rendering, backup and rollback. On an authorized disposable
Windows/WSL setup, verify the Start menu entry with App initially closed and
already open, switch all six public layouts, verify the two usage panels available in
that setup, and confirm the GitHub boards point at the intended WSL spaces.
