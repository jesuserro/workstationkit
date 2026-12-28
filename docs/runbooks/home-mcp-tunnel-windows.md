# HOME Desktop Commander Windows

Run this tunnel on the personal HOME Windows x64 host under your normal Windows
account. It uses its own OpenAI tunnel, ChatGPT app, credential store and
loopback health address (`127.0.0.1:19188`). Desktop Commander has the same
rights as that Windows account. Give app access only to people who may run
commands as that account. The runtime key is excluded from Desktop Commander's
environment. DPAPI protects the stored key for the current Windows user, who
can still decrypt it.

Use this connector for native Windows host work. Use
[HOME Desktop Commander WSL](home-mcp-tunnel.md) for Linux development, WSL
worktrees, Git, builds and tests. Provision and rotate credentials from a
local operator terminal. Keep both connectors free of credential reads and
secret values in tool arguments or output.

## 1. Install and smoke locally

Use a native **PowerShell 7.4+** terminal with Windows **Node.js 24 or 26 LTS x64**
(including bundled npm) on PATH. Native ripgrep on PATH is needed for Desktop
Commander's ripgrep-backed search when its npm postinstall is skipped. Provision
these packages through the Windows host's existing WinGet workflow and use
[maintenance inventory](../UPDATE.md#windows-tunnel-runtime-prerequisites)
to review versions. npm ships with Node.js. From the root of a reviewed
checkout in the Windows filesystem:

```powershell
$release = & .\scripts\install-home-mcp-tunnel-windows.ps1
& (Join-Path $release 'Home-McpTunnel.ps1') -Action Smoke
```

The installer reuses the shared Desktop Commander pin and npm lock with
`npm ci --ignore-scripts`. It verifies the official Windows amd64 ZIP against
the [published release SHA-256](https://github.com/openai/tunnel-client/releases/expanded_assets/v0.0.23)
recorded in `config/windows/home-mcp-tunnel/pins.json`, and checks the executable
version and commit before publishing the local release. The Windows client pin
can be updated independently of the Linux client. Unchanged inputs reuse
the same release under `%LOCALAPPDATA%\WorkstationKit\HomeMcpTunnelWindows\releases`.
Installation requires network access to GitHub and npm.

The installer probes the current user's Store app execution alias
(`%LOCALAPPDATA%\Microsoft\WindowsApps\pwsh.exe`) or the standard
`%ProgramFiles%\PowerShell\7\pwsh.exe` entry point before recording it in
`runtime.json`. Enable the Store alias for the task's Windows user if
needed. Versioned Store package paths are rejected during task registration.

From the reviewed checkout, the synthetic task definition smoke uses the native
ScheduledTasks constructors and intercepts registration before any live task
access. Run it in native PowerShell 7.

```powershell
& .\tests\smoke-home-mcp-tunnel-task-windows.ps1
```

The smoke uses a bounded loopback dev proxy, a temporary profile, and synthetic
values. Expect a single `PASS Windows local proxy...` line after MCP discovery,
a fixture read and a native subprocess environment check.

## 2. Provision and persist

1. In the [personal Platform organization](https://platform.openai.com/settings/organization/tunnels),
   create a distinct tunnel named **HOME Desktop Commander Windows** and
   associate it with the personal ChatGPT workspace. Save its tunnel ID locally.
   Creating a tunnel requires Tunnels **Read** and **Manage**.
2. In the [same organization's API keys](https://platform.openai.com/settings/organization/api-keys),
   create a new restricted runtime key with Tunnels **Read** and **Use** only.
   Use separate credentials from the WSL or office tunnels.
3. In the same Windows account used to install, record the ID and key using the
   prompts below. The key goes into a current-user DPAPI ciphertext file.

   ```powershell
   $state = Join-Path $env:LOCALAPPDATA 'WorkstationKit\HomeMcpTunnelWindows'
   $id = Read-Host 'Windows tunnel ID'
   if ($id -cnotmatch '^tunnel_([a-z0-9]{4}_)?[a-z0-9]{32}$') { throw 'Invalid tunnel ID' }
   $key = Read-Host 'Windows tunnel runtime key' -AsSecureString
   $staged = Join-Path $state ([guid]::NewGuid().ToString() + '.tmp')
   try {
       if (!$key.Length) { throw 'A runtime key is required' }
       @{tunnelId = $id; protectedKey = ConvertFrom-SecureString $key} |
           ConvertTo-Json | Set-Content -LiteralPath $staged
       [IO.File]::Move($staged, (Join-Path $state 'credentials.json'), $true)
   } finally {
       $key.Dispose()
       Remove-Item -LiteralPath $staged -ErrorAction SilentlyContinue
       Remove-Variable key, id
   }
   ```

4. For a foreground check, run the launcher with `-Action Run` and check health
   from a second Windows terminal. End the foreground run with Ctrl+C and confirm
   the health endpoint has stopped responding before starting the scheduled task.

   ```powershell
   & (Join-Path $release 'Home-McpTunnel.ps1') -Action Run
   ```

   To persist across logons, register and start the same installed release.

   ```powershell
   $task = 'WorkstationKit HOME MCP Tunnel Windows'
   & (Join-Path $release 'Home-McpTunnel.ps1') -Action RegisterTask
   Start-ScheduledTask -TaskName $task
   Get-ScheduledTask -TaskName $task
   ```

   A new task runs at logon under the current interactive user with limited
   privileges. Updating the action for an existing task preserves its
   principal, trigger and settings, including an existing Highest run level.
   The default logon trigger has a fixed 60-second delay. The
   task persists StartWhenAvailable, ignores duplicate starts, retries failures
   three times at one-minute intervals, and can run on battery. An on-demand
   start runs without the logon delay. The installed release works independently
   of the checkout. The interactive logon trigger is the startup mechanism for
   this task. Microsoft documents StartWhenAvailable catch-up for time-based
   tasks. [Task Scheduler documentation](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-startwhenavailable).

   Check health, wait for readiness and confirm a successful control-plane poll.

   ```powershell
   Invoke-RestMethod 'http://127.0.0.1:19188/healthz'
   Invoke-RestMethod 'http://127.0.0.1:19188/readyz'
   & (Join-Path $release 'tunnel-client.exe') health --port 19188 --require-control-plane-poll
   if ($LASTEXITCODE -ne 0) { throw 'Windows tunnel health check failed' }
   ```

5. In the [personal ChatGPT workspace](https://chatgpt.com/plugins), choose
   **Add custom MCP server**, name it **HOME Desktop Commander Windows**, select
   connection **Tunnel** and the Windows tunnel ID, and choose **No
   authentication** for Desktop Commander. Review the access warning and create
   the app. Discover tools and run `cmd.exe /d /c ver` and `whoami.exe` through
   the Windows app. Confirm they report the Windows host runtime and your
   intended account. Keep log excerpts free of credentials.

## 3. Restart, upgrade and rollback

Before switching remotely, arrange an independent native Windows operator
session or remote desktop path. The Windows connector being switched will lose
its own connection when the task stops. Leave the existing task running while
staging the new release and running the local smokes. Save the previous release
path and exported task XML locally so its exact settings can be restored.
Keep the XML private because it can contain account names and local paths.

For the v1.5.8 port migration, run the installer and smoke in section 1.
The Windows pin changes the release ID. Keep the previous release and check
the staged address before switching. WSL stays on `127.0.0.1:49187`.

```powershell
$task = 'WorkstationKit HOME MCP Tunnel Windows'
$state = Join-Path $env:LOCALAPPDATA 'WorkstationKit\HomeMcpTunnelWindows'
$previousRelease = (Get-ScheduledTask -TaskName $task -TaskPath '\').Actions.WorkingDirectory
$previousAddr = (Get-Content -Raw -LiteralPath (Join-Path $previousRelease 'runtime.json') | ConvertFrom-Json).healthListenAddr
$candidateAddr = (Get-Content -Raw -LiteralPath (Join-Path $release 'runtime.json') | ConvertFrom-Json).healthListenAddr
if ($candidateAddr -ne '127.0.0.1:19188') { throw 'Unexpected Windows health address' }
$taskBackup = Join-Path $state 'previous-task.xml'
Export-ScheduledTask -TaskName $task -TaskPath '\' | Set-Content -LiteralPath $taskBackup
```

From the independent Windows session, stop the old task with
`Stop-ScheduledTask -TaskName $task` and confirm `http://$previousAddr/readyz`
has stopped responding. Register and start the new release as in section 2.
Check the exported task for `LogonTrigger/Delay = PT1M`,
`Settings/StartWhenAvailable = true`, the expected
interactive user and run level, and the stable PowerShell 7 action.
Verify readiness and the control-plane poll from Windows, then reconnect
through the Windows connector and run a remote command. Desktop Commander
defaults to Windows PowerShell 5.1.

The scheduled PowerShell console may remain visible and stream tunnel INFO.
Minimize it using the window's minimize control. Closing the window can stop
the tunnel and interrupt remote access. Use the existing console and
Task Scheduler history for diagnostics. The dashboard and admin APIs are
disabled by default. Use `http://127.0.0.1:19188/readyz` for readiness and
a literal loopback address or `localhost` for `/health` and its subpaths.
Keep log excerpts private.

To roll back, stop the candidate and confirm health is down. Restore the
saved task definition or register and start the previous release. Run the
health and connector checks again. To restore the saved definition from the
same Windows account:

```powershell
Register-ScheduledTask -TaskName $task -TaskPath '\' -Xml (Get-Content -Raw -LiteralPath $taskBackup) -Force
```

Rollback requires a working executable for the previous release and its
recorded Node path. If the saved task points at a removed Store package,
repair its action after restoring the definition. Then run
`Start-ScheduledTask -TaskName $task -TaskPath '\'` and verify health using
the previous release's recorded address and port in the section 2 checks.
If that port is still excluded, the previous release will fail to bind.

To remove persistence, stop the Windows task and use
`Unregister-ScheduledTask -TaskName $task -Confirm`. Use the same provisioning
prompts to rotate the key, then restart the task and verify health before
revoking the previous key.

### Diagnose a Windows health bind failure

If the task returns to `Ready` with exit code 1, check the foreground launcher
as in section 2. A `WSAEACCES` bind error can indicate an excluded TCP port.
On the affected host, the range 49152–49251 covered the former health port (49188).
Exclusions can change. With the tunnel stopped, check the current ranges and
try an exclusive bind as the task user. The probe releases the socket
immediately and only confirms availability at that moment.

```powershell
netsh interface ipv4 show excludedportrange protocol=tcp
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 19188)
try {
    $listener.ExclusiveAddressUse = $true
    $listener.Start()
    'Loopback bind succeeded'
} finally {
    $listener.Stop()
}
```

### Recover a task after a Store update

Task Scheduler result `0x80070002` can mean a Store update removed the
versioned `Program Files\WindowsApps` executable in the task action. From an
independent native Windows session under the task's account, use an elevated
terminal if the task uses Highest. Save the task XML as shown above and make
sure the task has stopped. From the root of the reviewed checkout:

```powershell
. .\config\windows\home-mcp-tunnel\PowerShellPath.ps1
$powershell = Resolve-TunnelPowerShell
$definition = Get-ScheduledTask -TaskName $task -TaskPath '\'
if ($definition.State -in @('Running', 'Queued') -or
    @($definition.Actions).Count -ne 1 -or !$definition.Actions[0].Execute) {
    throw 'Expected a stopped tunnel task with a single executable action.'
}
$action = $definition.Actions[0]
$action.Execute = $powershell
Set-ScheduledTask -TaskName $task -TaskPath '\' -Action $action
Start-ScheduledTask -TaskName $task -TaskPath '\'
```

This keeps the action arguments and working directory and preserves the
existing principal, trigger and settings. After the readiness, control-plane
and connector checks, stage a new release so future registration uses the
stable path in its runtime metadata. The Dec 9 recovery passed on-demand
startup and health checks after switching to the Store alias. Verify automatic
startup separately after an actual Windows reboot and designated-user logon,
before issuing an on-demand start.

## 4. Remote recovery after a Windows restart

1. Have the designated user log on through the independent Windows session.
   After the logon delay, check the Windows tunnel task, readiness, and
   control-plane poll. If it is idle, start it on demand and check the
   PowerShell console and Task Scheduler history if startup fails.
   Confirm a remote command through the Windows connector before relying on it.
2. From Windows, list the WSL distributions with `wsl.exe --list --verbose`
   and start the registered Core distro with `wsl.exe -d <distro> -- /bin/true`.
   Confirm the WSL tunnel and run a remote command through the WSL connector.
   Use the [WSL tunnel runbook](home-mcp-tunnel.md) if it needs recovery.
3. If the work needs containers, open **Docker Desktop** in the Windows
   session. Wait for its engine to start, then run `docker info` in the
   intended WSL distro to confirm its integration is back.
4. Open **Herdr - Capacity** from the Windows Start menu. Select the existing
   Capacity space on the registered WSL Core and verify the intended terminal
   and provider status. Follow the [Herdr App runbook](herdr-app-windows-wsl.md)
   if the App cannot reach the Core.

## 5. Acceptance record

The operator reported Windows x64 local smoke PASS with PowerShell 7.7.0,
Node.js 26.14.0, npm 11.21.3 and ripgrep 16.0.0. The scheduled task was
`Running`, the OpenAI control-plane poll passed, and the registered
**HOME Desktop Commander Windows** connector discovered 25 tools. A remote
command passed in Windows PowerShell 5.1 on Windows 11 Pro and reported zero
`CONTROL_PLANE_*` child variables. The WSL connector was active concurrently.
Explicit `pwsh.exe` selection failed on that live release because Desktop
Commander could not find it on the server PATH.

A candidate change adding the PowerShell 7 directory to the subprocess PATH
failed the explicit shell smoke on this MSIX installation.

An operator reported that a reboot and designated-user logon with the manually
adjusted task restored health, readiness, and the control-plane poll. The
scheduled PowerShell 7 console remained visible and streamed tunnel INFO.
Silent logon and direct PowerShell 7 selection through Desktop Commander are
on hold. The v1.0.95 release still needs an operator check of the exported task
and a reboot acceptance run. Verify Windows connector availability with WSL
stopped as a separate check.
