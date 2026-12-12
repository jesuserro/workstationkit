# Windows-native Android in WorkstationKit

Use native Windows PowerShell for ADB and scrcpy. Run device commands in the
operator's local session. Keep device identifiers, target tokens, network
addresses, pairing codes, package names, file names and paths out of shared
logs and screenshots.

## Provision and switch ADB

The optional WinGet import declares Google Platform Tools and Genymobile
scrcpy at the versions reviewed for this candidate. Confirm the exact package
IDs, sources, versions and scrcpy dependencies locally with `winget show`.
Inventory any SDK installation and active ADB server before authorizing a
switch. The SDK and its operator-managed keys stay in place.

After approval, import from a non-elevated native PowerShell session under the
Windows user who will use ADB and scrcpy. An elevated WinGet import rejected the
user-scope package. For operator-managed remote provisioning, use the existing
WorkstationKit precedent of a temporary Interactive scheduled task with
RunLevel Limited in that user's Windows session. Remove the task after the
run and keep the existing execution policy.
Run
`winget import --import-file .\config\windows\android\winget.json --no-upgrade`.
Run the inventory below to see the resolved tools. The helper uses this order:

1. The process override, or the persistent Windows User override when the
   process has no override. Use full paths in `WSK_ANDROID_ADB` and
   `WSK_ANDROID_SCRCPY`.
2. The exact user-scoped WinGet package directory for each tool.
3. The current Windows User PATH from the user environment, then the
   process PATH, then the standard local SDK location for ADB.

This lets an already running App or Core resolve the new WinGet tools even
with an older process PATH. Ambiguous executable matches in a source and
invalid explicit overrides fail closed. Automatic PATH resolution skips ADB
beside scrcpy. A running server from a different ADB or an externally
configured server endpoint blocks diagnostics and mirroring.
When no ADB server is running, the helper first starts the selected one
through ShellExecute. A server started from a redirected client inherits the
caller's output pipe and keeps the Herdr exec open until it times out, which
previously left the view blank after a reboot.

If switching from an active SDK server, first coordinate with other Windows
ADB clients. Close them and have the operator stop that server using the
previously recorded exact SDK path and `kill-server`. Start diagnostics with
the selected Platform Tools binary only. Clear or update any inherited
process override before switching if it still points at the SDK. For rollback,
close the new clients, stop their server with the selected binary, restore the
previous path or override, and verify SDK diagnostics again. WinGet removal is
a separate operator decision. Keep the existing Android keys throughout.

## Inspect devices

From the checkout in native PowerShell:

```powershell
$helper = '.\config\windows\android\Android.ps1'
& $helper -Action Inventory
& $helper -Action Devices
& $helper -Action Health -Target $Target
```

Set `$Target` from the exact selected device row in the local Devices result.
Refresh after a disconnect or when the intended device is ambiguous. With
several devices attached, inspect the model labels and confirm which one you
intend to use. Disconnect unrelated devices if identity remains ambiguous.
A target combines the ADB transport ID with a digest of its serial. Treat the
token as private and short-lived.

When the same model appears on more than one connected transport, Devices
reads `ro.serialno` on each one and merges transports only when model and
serial match. Missing output and generic values such as `unknown`, repeated
characters or `0123456789ABCDEF` keep rows separate. The serial and its digest
stay in the helper. A merged row prefers USB and labels its transports, for
example `USB + Wi-Fi`. Unknown transport metadata is never shown as USB.
The view retries Health, Directory and Mirror on the other transport once
when the preferred one reports DISCONNECTED or OFFLINE. Rows that are
unauthorized or offline are never probed or merged.

| State | Interpretation |
| --- | --- |
| CONNECTED | ADB reported at least one authorized, addressable transport. Multi-device results include a connected count and still require explicit selection. |
| UNAUTHORIZED | Device authorization is pending |
| OFFLINE | ADB can see the transport but cannot use it |
| DISCONNECTED | No device or the selected transport disappeared |
| UNAVAILABLE | Tool missing or an ADB ownership/configuration conflict |
| UNKNOWN | Mixed or unrecognized states without an authorized target, command failure or timeout |

Health reads model, Android release, API, current battery level and temperature,
the battery status, the data volume and the global Wi-Fi enabled flag.
The parser accepts both the standard data mount and Samsung’s user-zero mount. Wi-Fi enabled does not
establish association or internet reachability. Missing fields are unknown.
Diagnostics use a four-second command budget plus brief output drain.

For local review only, `-Action Memory` reports total and available memory,
`-Action Apps` reports up to 300 third-party package names, and
`-Action LargeFiles -Folder Download` reports up to 50 paths over 100 MiB
within two levels of the approved shared folder. The other allowed folders
are DCIM and Movies. These are bounded snapshots. Review results on the host.

## Authorize and disconnect

For USB, use a data-capable cable, unlock the device and inspect the RSA
authorization prompt before approving the expected host. If it stays
unauthorized, check the device's Developer options and the cable, then
refresh. When finished, disconnect USB. The operator can revoke USB debugging
authorizations via Developer options if the host should no longer be trusted.

For wireless, use Android's Wireless debugging screen on a trusted private
network. Use the selected Windows executable for each command. Pairing and
connection ports can differ.

```powershell
& $adb pair $PairEndpoint
& $adb connect $ConnectEndpoint
& $adb devices -l
# When finished
& $adb disconnect $ConnectEndpoint
```

Enter the pairing code at the prompt. Forget the paired workstation in the
device UI and switch off Wireless debugging when appropriate. Keep the
endpoints on the private network. Do not expose ADB publicly, forward a port
or enable the legacy TCP/IP 5555 flow.

For an approved transfer, keep the exact local serial or wireless target in
`$Serial` and provide an explicit source and destination. Use
`& $adb -s $Serial pull $DeviceFile $HostDestination` for one authorized file.
A reverse transfer with `push` writes device data and requires separate
approval. Review the destination first to avoid overwriting data. Routine
maintenance is read-only. App removal, debloat, deletion and settings changes
require separate authorization.

## Optional Android Devices view

Install the dedicated HEC layout with its native selector, tab strip and
active terminal. Capacity keeps its original layout. Android endpoints are
ADB transports, and the view creates no machines or spaces. Its terminal area shows the active host tab.

Save a private model-to-label JSON file outside Git, for example
`{"SM-S911B":"Galaxy S23","SM-X910":"Galaxy Tab S9 Ultra"}`. Model keys are
case-insensitive and dash/underscore variants match. Use models only.
Rows with the same model get a number and each action binds to the displayed
row's validated transport token. Confirm the intended row before opening a
shell when models are identical.

From WSL, preview using the App home and a fresh private backup as described
in the [Herdr profile runbook](herdr-app-windows-wsl.md).

```bash
python3 scripts/herdr_app_profile.py android-dry-run \
  --app-root "$HERDR_PROFILE_APP" --backup "$HERDR_PROFILE_BACKUP" \
  --android-labels "$PRIVATE_ANDROID_LABELS"
```

The installer leaves the HEC selector unchanged. Once the layout is
installed, the selector lists **Android Devices** under Infrastructure
through the native `herdr.layouts()` API. The App CLI `layout.switch` with
name `android-devices` also works. After review, use `android-apply` with
the same arguments and the App closed. Roll back with the same App root and
private backup. A layout or mod drift error requires review of those files
before upgrade.

### Upgrade an existing pilot install

The installer refuses any Android file that differs from the candidate,
including an earlier pilot's files, with `Unadopted Android mod drift` or
`Unadopted Android Devices layout drift`. It does not tell a known pilot from
local edits, so upgrade in one of these reviewed ways with the App closed.
Neither path deletes unknown local state. Herdr's generated `gpui-kit.d.ts`
and `jsconfig.json` in the mod folder stay in place.

1. **Pilot backup available.** Run `rollback` with the same App root and the
   private backup from the pilot's `android-apply`. Rollback restores only
   files whose content still matches what the pilot wrote. Any changed file
   stops it before writing. Then run `android-dry-run` and `android-apply`
   for the candidate with a new private backup.
2. **Pilot backup unavailable.** From a checkout of the exact pilot commit,
   run its `android-dry-run` with the same App root and labels file. No
   listed change proves that the installed files are that pilot's output.
   After operator review, move the four managed files
   (`layouts/android-devices.json` and `Android.ps1`, `main.js` and `mod.json`
   in `mods/wsk-android-devices/`) to a private folder outside the App home,
   then apply the candidate. If the pilot dry-run lists any change, the files
   carry local edits. Stop and review them with the operator.

Upgrades no longer touch the HEC selector. If an earlier install used the
removed selector flag, roll it back with that install's backup or let HEC
reconciliation report the selector drift.

Device health cards remain expanded. The view refreshes on entry and has a
manual **Refresh** action. Select a connected device to browse its shared
storage. Directory actions list at most 250 entries at one level, skip
symlinks and the Android app-data subtree, and keep filenames local. The
full current path scrolls horizontally. Use the root breadcrumb or the
parent row to navigate, including from an empty folder.

The explorer lists files only. Herdr's native previews read files on a
registered Core filesystem. Android shared storage is reached through ADB.
The view provides no file preview, write or transfer actions. Its terminal
area remains the active host tab. **Mirror** requests a separate view-only
scrcpy window and preserves health.

### Open Termux on the device

Open Termux from the launcher on either handset. For optional interactive
control, start a separate scrcpy session manually in native PowerShell with
the resolved binaries and the explicitly selected serial. Then click Termux
in that window. Interactive control sends input to the selected device and
can make changes. Clipboard autosync is disabled in this example.

```powershell
$previousAdb = $env:ADB
try {
    $env:ADB = $adb
    & $scrcpy --serial $Serial --no-clipboard-autosync
} finally {
    $env:ADB = $previousAdb
}
```

Set `$adb` and `$scrcpy` to the absolute paths from Inventory in the local
session. The Android Devices view continues to use view-only mirroring.

A row can be **Connected** with transport **Unknown**. Windows ADB may omit
USB metadata. A TCP endpoint is displayed as TCP unless ADB provides the
wireless-debugging service name.

## Optional Termux shell and maintenance

The tablet lab used a debuggable Termux GitHub build. Android `run-as` needs
a debuggable app and runs as the app UID. If it is rejected, use Termux on the
device. Keep Android debugging and permission settings as they are. Add-ons
such as Termux:API and Termux:Boot need a build and signer compatible with
the installed Termux app. The CLI package does not install an Android APK.

### Verify the target and open the shell

Run this in native Windows PowerShell with `$helper` set as above and
`$Target` set to the exact token you chose from the local Devices result.
Repeat target selection after any disconnect. Keep the token and all
command output in the operator's session.

```powershell
$inventory = & $helper -Action Inventory | ConvertFrom-Json
$adb = $inventory.Adb.Path
$list = & $helper -Action Devices | ConvertFrom-Json
$chosen = @($list.Devices | Where-Object {
    $_.Target -ceq $Target -and $_.State -eq 'CONNECTED'
})
if (!$adb -or $chosen.Count -ne 1 -or $Target -cnotmatch '^[0-9]+:[a-f0-9]{64}$') {
    throw 'Refresh and explicitly select one connected device.'
}
$transport = ($Target -split ':', 2)[0]
$packages = & $adb -t $transport shell -T pm list packages com.termux
if ($LASTEXITCODE -ne 0 -or $packages -cnotcontains 'package:com.termux') {
    throw 'Termux is unavailable on the selected device.'
}
& $adb -t $transport shell -T run-as com.termux id
if ($LASTEXITCODE -ne 0) { throw 'run-as unavailable. Use Termux on the device.' }

$command = @'
run-as com.termux /system/bin/env HOME=/data/data/com.termux/files/home PREFIX=/data/data/com.termux/files/usr PATH=/data/data/com.termux/files/usr/bin:/system/bin TMPDIR=/data/data/com.termux/files/usr/tmp LANG=C.UTF-8 /data/data/com.termux/files/usr/bin/bash -c 'cd /data/data/com.termux/files/home && exec bash --noprofile --norc -i'
'@
& $adb -t $transport shell -tt $command
```

Inside Termux, `pwd` should report the Termux home and `id` should report an
app UID. If the matching API app and CLI are available, use
`termux-battery-status | jq -e 'type == "object"' >/dev/null` as a read-only
check. Run `exit` to return to the Windows host. This is a direct native ADB
session outside the Herdr view.

### Inventory and install optional packages

[The Termux package manifest](../../config/windows/android/termux-packages.txt)
declares the common packages for the rolling Termux repositories, including
`tmux`, `htop`, `iperf3` and `dnsutils`. It installs no Android APKs and
defines no services. Copy the manifest and
[the maintenance script](../../config/windows/android/termux-maintenance.sh)
to a reviewed local path available to the Termux shell, then run it with `sh`.

```bash
sh termux-maintenance.sh "$manifest"                     # inventory (default)
sh termux-maintenance.sh install "$manifest"             # plan only
sh termux-maintenance.sh install "$manifest" --approved  # after approval
sh termux-maintenance.sh update "$manifest" --approved   # after approval
```

Inventory reads the local dpkg database, changes nothing and works offline.
Without `--approved`, install and update print a plan and change nothing.
With approval, the script refreshes the package lists. If the repositories
are unreachable, it prints **SKIP** and changes nothing. `install` adds only
missing manifest packages with `--no-upgrade`. `update` upgrades only the
manifest packages with `--only-upgrade`. In both cases apt may install or
upgrade dependencies it resolves for those packages. Review its prompt before
confirming. The script never runs a full or automatic upgrade. The existing
maintenance runner has no Termux stage.

## Acceptance

| Surface | Evidence |
| --- | --- |
| Existing Windows SDK ADB and two simultaneous Samsung USB devices | Director verified both authorized targets and read-only queries. The locally staged candidate returned all Health fields on both devices under Windows execution policy. |
| Candidate WinGet install and ADB cutover | Director verified both pinned packages installed through a temporary interactive limited task, then removed the task. WinGet ADB served both authorized devices and returned complete Health results. Rollback remains untested. |
| Wireless pairing, connection and revocation | Pending on physical hardware |
| External scrcpy launch and S23 video | Operator verified S23 Health and live scrcpy video from the standalone preview, then restored Capacity. |
| Dedicated Android Devices view | Operator accepted the view. Director verified explicit ADB targeting and bounded directory reads on both devices. |
| Tablet Termux lab | Director verified interactive Bash in Termux home as the app UID, package smoke checks, battery API and a synthetic transfer hash. The synthetic files were removed. The second handset stayed outside this lab. |
| Blank Android view after reboot | Root cause reproduced synthetically: a server started from a redirected client held the exec output pipe. Fixed by a ShellExecute server start. Live re-acceptance after a reboot is pending. |
| Tablet read-only check, 2026-12-12 | Installed helper Devices and Health over Wi-Fi returned complete fields for the tablet (Android 17, API 37). Only the tablet was attached; the second handset and USB+Wi-Fi merge are UNKNOWN. No device writes. |
| Installer and isolated App check, 2026-12-12 | On a disposable App home: candidate dry-run, apply, idempotent rerun and rollback restored the prior files. `herdr-app check` passed on the bound mod. A pilot install reproduced the drift refusal, and both upgrade paths above completed. The live App was not changed. |
| Termux manifest and maintenance script | Synthetic tests only. Device inventory, approved install and offline SKIP are pending operator runs. |
| Tablet visual and connectivity checks | Interactive scrcpy launched. Keyboard and video acceptance, toast visibility, Boot after reboot and wireless pairing remain pending. The temporary SSH trial had no successful handshake and was cleaned up. |

The operator should verify Capacity/default selection, keys and existing
sessions after trying the optional layout. See [Android ADB](https://developer.android.com/tools/adb),
[upstream scrcpy](https://github.com/Genymobile/scrcpy) and
[WinGet import](https://learn.microsoft.com/en-us/windows/package-manager/winget/import).
