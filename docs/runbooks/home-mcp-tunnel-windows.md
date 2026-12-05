# HOME Desktop Commander Windows

Run this tunnel on the personal HOME Windows x64 host under your normal Windows
account. It uses its own OpenAI tunnel, ChatGPT app, credential store and
loopback health address (`127.0.0.1:49188`). Desktop Commander has the same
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
the [published release SHA-256](https://github.com/openai/tunnel-client/releases/expanded_assets/v0.0.21)
recorded in `config/windows/home-mcp-tunnel/pins.json`, and checks the executable
version and commit before publishing the local release. The Windows client pin
can be updated independently of the Linux client. Unchanged inputs reuse
the same release under `%LOCALAPPDATA%\WorkstationKit\HomeMcpTunnelWindows\releases`.
Installation requires network access to GitHub and npm.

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

   Task Scheduler runs it at logon under the current interactive user with
   limited privileges and retries failures. Start is safe to repeat while it
   is running. The installed release works independently of the checkout.
   Wait for readiness and confirm a successful control-plane poll.

   ```powershell
   Invoke-RestMethod 'http://127.0.0.1:49188/readyz'
   & (Join-Path $release 'tunnel-client.exe') health --port 49188 --require-control-plane-poll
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

For an update, install and smoke the new release first. Record the previous
scheduled task action and save its release path. Stop the task using
`Stop-ScheduledTask -TaskName $task` and confirm health has stopped
responding. Register the new release and start it using the commands above.
Verify readiness, a control-plane poll and a remote command through the Windows
connector. Desktop Commander defaults to Windows PowerShell 5.1. The installer
and scheduled-task launcher themselves run in native PowerShell 7. Explicit
PowerShell 7 selection in Desktop Commander is not required for this baseline.

To roll back, stop the task, confirm health has stopped responding, then
register and start the previous release and repeat the health and connector
checks. Rollback requires the previous release's recorded PowerShell and Node
paths to still exist. After a package upgrade that moves either executable,
stage a release from the current native PowerShell and Node before switching
the task. Keep the prior paths available if executable-level rollback is
required.

To remove persistence, stop the Windows task and use
`Unregister-ScheduledTask -TaskName $task -Confirm`. Use the same provisioning
prompts to rotate the key, then restart the task and verify health before
revoking the previous key.

## 4. Acceptance record

The operator reported Windows x64 local smoke PASS with PowerShell 7.7.0,
Node.js 26.14.0, npm 11.21.3 and ripgrep 16.0.0. The scheduled task was
`Running`, the OpenAI control-plane poll passed, and the registered
**HOME Desktop Commander Windows** connector discovered 25 tools. A remote
command passed in Windows PowerShell 5.1 on Windows 11 Pro and reported zero
`CONTROL_PLANE_*` child variables. The WSL connector was active concurrently.
Explicit `pwsh.exe` selection failed on that live release because Desktop
Commander could not find it on the server PATH.

A candidate change adding the PowerShell 7 directory to the subprocess PATH
did not pass the explicit shell smoke on this MSIX installation. The known-good
runtime is retained unchanged; explicit PowerShell 7 selection is deferred.
An operator must separately verify Windows connector availability with WSL
stopped, and after a Windows reboot and the designated user's logon. Check
the task state, control-plane poll and remote command in each case. The task
runs at logon under the designated Windows account.
