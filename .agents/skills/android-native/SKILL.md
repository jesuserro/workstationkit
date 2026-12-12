---
name: android-native
description: Uses WorkstationKit's Windows-native Android diagnostics and optional Android Devices view in Herdr. Use when inspecting USB or wireless ADB connectivity, device health, or scrcpy on a WorkstationKit host.
---

# Windows-native Android

Read [the Android runbook](../../../docs/runbooks/android-native.md) before
running native commands. Use the Windows operator session or HOME Desktop
Commander Windows for approved host work.

- Resolve and inventory one Windows ADB. Run Devices first and reselect the
  explicit target after a disconnect. Keep serials, Wi-Fi addresses, pairing
  codes, installed apps and device files private.
- Use Health by default. Ask for the intended scope before inspecting file
  names or transferring files. Keep package and file lists in the local session.
- Leave USB authorization, wireless pairing and revocation to the operator.
  Use the Android Wireless debugging pairing screen on a trusted network.
- Have the operator verify external scrcpy video. The panel only confirms an
  initial process launch.
- For optional Termux work, use the runbook's explicit target and debug-build
  checks. Run the maintenance script's default inventory. Install or update
  only manifest packages with explicit `--approved`; offline runs report SKIP.
  Never run a full upgrade.
- Require separate authority for live provisioning, profile activation, device
  writes and destructive maintenance. Report unverified capability as pending.
