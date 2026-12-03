# Herdr App on Windows with WSL Core

WorkstationKit owns this opt-in Windows profile. Herdr App and Core own the
machine registration, spaces, tabs, worktrees, and private settings. DevXKit
owns portable development operations. The older Herdr TUI uses its own runtime
and provisioning.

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

| Shortcut | Layout |
| --- | --- |
| Ctrl+Shift+F7 | Metro |
| Ctrl+Shift+F8 | Capacity |
| Ctrl+Shift+F9 | Supervision |
| Ctrl+Shift+F10 | Mission Control |
| Ctrl+Shift+F11 | Operations Lab |
| Ctrl+Shift+F12 | Git History Lab |

Use Mission Control's GitHub setup on a WSL repository space to bind the
canonical repository root and registered machine to the intended GitHub owner,
repository, and account. The issues and pulls panels show all configured
bindings. Existing configuration and native authentication stay where the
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
native `gh` auth. Operations Lab and Git History Lab use the same staged mods.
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
