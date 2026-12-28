# HOME Desktop Commander WSL (OpenAI Secure MCP Tunnel)

Use this connector for Linux development and WSL worktrees. Route native
Windows host checks through [HOME Desktop Commander Windows](home-mcp-tunnel-windows.md).
Provision and rotate credentials in a local operator terminal. Keep secret
values and credential file contents out of both connectors.

**Home profile only.** A stdio Desktop Commander behind OpenAI's Secure MCP Tunnel gives a
personal ChatGPT workspace a shell on the home WSL host. Pinned versions live only in
`config/home-mcp-tunnel/pins.json`. The host the unit may run on is the profile selector
`services.home-mcp-tunnel.hostName`. Public/pure builds use the inert
`home-host` placeholder; a real HOME generation receives the private selector
described below. This runbook writes the actual value as `<home-host>`.

```text
ChatGPT (personal workspace) ─► OpenAI tunnel service ◄─ outbound poll ─ tunnel-client (pinned)
                                                                          └─ stdio child: Desktop Commander (pinned)
```

The tunnel has no inbound port. tunnel-client polls OpenAI outbound and
supervises the DC stdio child itself (restart on child failure). systemd
supervises tunnel-client. Check readiness at `http://127.0.0.1:49187/readyz`.
Use a literal loopback address or `localhost` for `/health` and its subpaths.
The dashboard and admin APIs are disabled by default.

## Ownership

| Item | Owner |
|---|---|
| Versions, asset name, SHA-256, health address | `config/home-mcp-tunnel/pins.json` (single source) |
| DC npm closure | `config/home-mcp-tunnel/package.json` + `package-lock.json` |
| Runtime install (staged, verified, atomic) | `scripts/install-home-mcp-tunnel.sh` → `~/.local/share/home-mcp-tunnel/releases/` |
| Local non-auth end-to-end smoke | `scripts/smoke-home-mcp-tunnel.py` |
| User unit `home-mcp-tunnel.service` | `nix/modules/home-mcp-tunnel.nix`, enabled only in `nix/hosts/home-wsl.nix` |
| Authorized host selector | **Private** `~/.config/workstation/home-mcp-tunnel-hostname` (0600), passed explicitly to impure HOME evaluation |
| Tunnel ID + runtime key | **Private** `~/.config/home-mcp-tunnel/runtime.env` (0600). Never in git, Nix, journal or chat |

The selector file is the single local owner of the authorized hostname. The
wrapper validates that it is a regular current-user 0600 file, contains one
non-placeholder hostname, and matches the current kernel hostname. It never
prints either value. It passes the selector only to the child Nix process;
office-wsl does not consume it.

The unit is gated by `ConditionHost=<home-host>` and by `ConditionPathExists` on
`runtime.env` and both pinned runtimes. Without credentials it is skipped
(`inactive`, `ConditionResult=no`), not failed. Structural settings are passed
as flags, so `runtime.env` cannot override them.

If a provisioned tunnel has `runtime.env`, Home Manager activation fails before
the write boundary when the public placeholder was used or the selected host
does not match the kernel hostname. This prevents a clean checkout from
silently replacing a working host condition. It does not start, stop, reload or
restart the user manager or tunnel.

tunnel-client passes its environment to the stdio child. The unit therefore
starts DC through `env -u CONTROL_PLANE_API_KEY -u CONTROL_PLANE_TUNNEL_ID`.
As a result, `env` run through DC tools never shows the runtime key. The smoke
test proves this with a sentinel key and a negative control.
DC still runs with full `jesus` privileges and can read files in `$HOME`,
including `runtime.env`. Treat everyone with access to the plugin in the
personal ChatGPT workspace as having a shell on <home-host>.

## 1. Local preparation (no credentials, no service start)

```bash
scripts/install-home-mcp-tunnel.sh          # idempotent; prints two READY paths
python3 -I scripts/smoke-home-mcp-tunnel.py # PASS: readyz/healthz 200, pinned DC, 25 tools, env scrubbed, 4 parallel calls
```

The installer pins DC with `npm ci --ignore-scripts`. The skipped upstream
postinstall only sends install telemetry and downloads ripgrep. DC falls back
to the Nix-profile `rg` on the unit PATH. For tunnel-client, the installer
downloads `SHA256SUMS.txt` and the exact pinned `tunnel-client-v<version>-linux-amd64.zip`
over HTTPS. It requires the published digest to equal the digest pinned in
`pins.json`, then checks it with `sha256sum`. It verifies
`tunnel-client --version` against the pinned git SHA before the `mv` into
place.

The smoke test uses `tunnel-client dev proxy`, an in-memory loopback control
plane, with a throwaway HOME. It reads no credentials and touches neither the
live DC configuration nor OpenAI.

**Parallel tool calls are supported.** The pinned tunnel-client serves up to 10
concurrent MCP tool requests on one initialized session, so agents may run
several subprocesses at once. The smoke test sends 4 concurrent read-only
`start_process` calls with distinct request ids after `initialize` and
`tools/list`, and requires every call to succeed without credential leaks.
One transient `CONFLICT: MCP server is not initialized` was previously seen
from ChatGPT during a `Promise.all`; a subsequent live check passed 16/16 calls
over 4 rounds. This does not establish a cause or guarantee live reliability.
On that error, retry a failed **read-only or otherwise safe-to-repeat** call
once. Check whether a mutating call completed before repeating it. If the
failure recurs, use sequential read-only calls to diagnose session readiness
and collect timestamps, request IDs and sanitized journal excerpts for an
issue. Sequential diagnosis is a temporary fallback, not a concurrency limit.
Do not restart the service as a workaround.

**Cursor IDE.** On home-wsl, Home Manager owns `~/.local/bin/cursor`
(`bin/cursor-wsl`). It locates Windows Cursor through the Windows user's
`%LOCALAPPDATA%`, sets `WSL_DISTRO_NAME` when the service environment lacks
it, and keeps `cursor agent ...` routed to `~/.local/bin/agent`. office-wsl is
unchanged.

## 2. Operator provisioning (human; personal accounts only)

Never reuse anything from an office tunnel, office host, or any office
organization or workspace.

1. **Private host selector.** In an independent local terminal, type the
   authorized hostname explicitly; do not derive or guess it in repository
   code. The validator compares it to the current host without printing it:

   ```bash
   umask 077
   install -d -m 700 ~/.config/workstation
   read -rsp 'Authorized HOME tunnel hostname: ' home_mcp_host; echo
   printf '%s\n' "$home_mcp_host" > ~/.config/workstation/home-mcp-tunnel-hostname
   unset home_mcp_host
   chmod 600 ~/.config/workstation/home-mcp-tunnel-hostname
   python3 scripts/home_mcp_host_selector.py --check
   ```

2. **Platform organization.** At <https://platform.openai.com/settings/organization/tunnels>,
   confirm the organization switcher shows the **personal** organization.
   Create a tunnel named `HOME Desktop Commander WSL` (description:
   `<home-host> WSL2 stdio Desktop Commander`) and associate it with the
   **personal ChatGPT workspace**. Copy the `tunnel_id` (`tunnel_…`).
   Creating it requires Tunnels **Read** + **Manage**.
3. **Runtime key.** At <https://platform.openai.com/settings/organization/api-keys>,
   in the same personal organization, create a **restricted** key
   `home-mcp-tunnel-runtime` with only Tunnels **Read** + **Use**
   and nothing else. Do not use an admin key. Do not paste the key anywhere
   except the hidden prompt below.
4. **Private environment file** (on <home-host>). Run this in `bash`; zsh
   `read -p` means something else. Input stays hidden, and `printf` is a shell
   builtin, so the key never appears in a process argv:

   ```bash
   bash --noprofile --norc
   umask 077
   install -d -m 700 ~/.config/home-mcp-tunnel
   read -rp 'Tunnel ID: ' tid
   read -rsp 'Runtime API key (hidden): ' key; echo
   printf 'CONTROL_PLANE_TUNNEL_ID=%s\nCONTROL_PLANE_API_KEY=%s\n' "$tid" "$key" \
     > ~/.config/home-mcp-tunnel/runtime.env
   unset tid key
   chmod 600 ~/.config/home-mcp-tunnel/runtime.env
   exit
   ```

   Check the format without printing any values:

   ```bash
   f=~/.config/home-mcp-tunnel/runtime.env
   stat -c '%a %U' "$f"   # expect: 600 jesus
   grep -Eq '^CONTROL_PLANE_TUNNEL_ID=tunnel_([a-z0-9]{4}_)?[a-z0-9]{32}$' "$f" && echo tunnel-id-ok
   grep -Eq '^CONTROL_PLANE_API_KEY=.{20,}$' "$f" && echo key-present
   ```

## 3. Activation

1. After the Director's gate and merge, build and activate the reviewed
   home-wsl generation from an independent local terminal (not through the
   tunnel itself). Keep the previous generation for rollback. The wrapper is
   required because pure evaluation intentionally sees only the public
   placeholder:

   A non-login WSL shell opened from Windows can omit Nix from PATH.
   In the independent shell, set PATH and check the tools before building.
   Stop if any check fails.

   ```bash
   export PATH="$HOME/.nix-profile/bin:/nix/var/nix/profiles/default/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
   for tool in nix make python3 node npm curl unzip sha256sum cmp jq systemctl; do
     command -v "$tool" || exit 1
   done
   nix --version || exit 1
   systemctl --user show home-mcp-tunnel.service -p ActiveState || exit 1
   make home-build NIX_HOME_PROFILE=jesus@home-wsl || exit 1
   ./result/activate
   ```

   The explicit `make maintenance-run` path uses the same private file and
   wrapper after cloning approved `origin/main`; it blocks before any build or
   activation if the selector is missing, invalid, the placeholder, or for a
   different host. It builds office-wsl separately without the selector.
2. Start the new unit. Conditions are evaluated at start time, and the unit
   also starts automatically at later logins:

   ```bash
   systemctl --user start home-mcp-tunnel.service
   systemctl --user status home-mcp-tunnel.service --no-pager
   ```

3. Status tests:

   ```bash
   curl -fsS http://127.0.0.1:49187/healthz
   curl -fsS http://127.0.0.1:49187/readyz
   curl -fsS 'http://127.0.0.1:49187/health/control-plane'
   curl -fsS 'http://127.0.0.1:49187/health/mcp'     # may say not_observed until first discovery
   tc="$(jq -r .tunnelClient.version config/home-mcp-tunnel/pins.json)"
   ~/.local/share/home-mcp-tunnel/releases/tunnel-client-$tc/tunnel-client health \
     --port 49187 --require-control-plane-poll
   journalctl --user -u home-mcp-tunnel.service -n 50 --no-pager
   # Leak check for the real key, read via process substitution (never argv/output); expect 0
   journalctl --user -u home-mcp-tunnel.service --no-pager \
     | grep -cFf <(sed -n 's/^CONTROL_PLANE_API_KEY=//p' ~/.config/home-mcp-tunnel/runtime.env)
   ```

   Info-level logs contain the tunnel
   ID and request IDs only. Never enable `--log.http-raw-unsafe`.
   Stdio tunnels support exactly one client per tunnel ID. Never run a manual
   `tunnel-client run` with this ID while the unit is active.

## 4. ChatGPT plugin

While the unit is ready, go to <https://chatgpt.com/plugins> in the
**personal workspace**: **+** → **Add custom MCP server** → name
`HOME Desktop Commander WSL` → Connection **Tunnel** → select the tunnel
created above (or paste its `tunnel_id`) → Authentication **No authentication**
(DC has no OAuth; the unit runs `--mcp.oauth-discovery=disabled`) → review
the risk warning → **I understand and want to continue** → **Create as a
plugin**. If the tunnel is missing, the tunnel is probably not associated with
this workspace, or the creator lacks Tunnels **Read** + **Use**.

## 5. Verification

Through the **HOME Desktop Commander WSL** plugin, show:

- `hostname` → `<home-host>` (never an office host)
- `whoami` → `jesus`; `get_config` reports the DC version pinned in `pins.json`
- read a file, list a directory, and run a short `start_process`
- `env | grep -c CONTROL_PLANE` → `0`
- `systemctl --user is-active home-mcp-tunnel.service` → `active`; separately
  inspect `systemctl --user show home-mcp-tunnel.service -p NRestarts`

For a concise sequential diagnostic, call `hostname`, then `get_config`, then
`read_file`, each as its own call. For a concurrent-call failure, follow the
bounded retry guidance in section 1; the isolated smoke checks four parallel
calls but does not exercise the live ChatGPT/OpenAI route.

## Diagnosis and recovery decisions

Never stop or restart `home-mcp-tunnel.service` through its own DC tunnel.
Any required lifecycle action belongs in an independent local terminal under
operator authority. Do not start a second client or add another health service.

Start with read-only checks (no credential contents):

```bash
systemctl --user show home-mcp-tunnel.service \
  -p LoadState -p ActiveState -p SubState -p Result -p NRestarts -p ConditionResult
systemctl is-active user@$(id -u).service
loginctl show-user jesus -p State -p Linger
curl --max-time 5 -fsS -o /dev/null -w 'readyz HTTP %{http_code}\n' \
  http://127.0.0.1:49187/readyz
```

- **User manager unavailable:** a WSL message such as
  `Failed to start the systemd user session for jesus`, or a failed
  `systemctl --user`, does not
  establish that DC crashed. From an independent WSL terminal, inspect
  `systemctl status user@$(id -u).service --no-pager` and a bounded local
  `journalctl -b -u user@$(id -u).service -n 50 --no-pager`. Retry the read-only
  checks after the session becomes available. Do not change linger, restart
  WSL, activate Home Manager, or restart a healthy tunnel to diagnose this.
  If the system-level `user@UID.service` is confirmed inactive and the bus and
  runtime directory are absent, an authorized human administrator may start
  that exact unit from the independent terminal, then repeat the read-only
  checks. This is a runtime recovery, not evidence of why the manager was
  absent, and it does not authorize `loginctl enable-linger`, WSL shutdown, or
  a tunnel restart.
- **Manager active, tunnel active, readyz 200:** leave it running. If the
  plugin still fails, compare control-plane/MCP health with a read-only plugin
  call; local readiness alone does not prove the ChatGPT route works.
- **Manager active, unit inactive or failed:** inspect `ConditionResult`,
  `Result`, pinned runtime presence and private-file permissions, then the
  bounded service journal from section 3. A skipped condition differs from a
  crash. Fix only the demonstrated prerequisite; an operator may then start
  the unit from the independent terminal.
- **Unit active, readiness fails:** inspect the control-plane/MCP health
  endpoints and bounded service journal before selecting recovery. Record
  actual errors and retry outcomes, not a guessed cause. Review logs locally
  and redact credentials and private identifiers before sharing; never print
  `runtime.env` or enable raw HTTP logging.

`NRestarts=0` counts systemd automatic service restarts in the current unit
lifecycle. It proves neither zero host reboots nor uninterrupted plugin
availability; tunnel-client child recovery is a separate layer. See the
bounded Roadmap B audit for measured evidence.

## Rollback

All stop/restart and activation steps below require an independent local
terminal; never execute them through the active tunnel itself.

- **Tunnel only:** run `systemctl --user stop home-mcp-tunnel.service`, then
  `mv ~/.config/home-mcp-tunnel/runtime.env ~/.config/home-mcp-tunnel/runtime.env.off`.
  The condition then keeps the unit inactive across logins. Do not use
  `systemctl disable`, because Home Manager owns the link. Delete or disable
  the plugin in ChatGPT. Revoke the runtime key in Platform if exposure is
  suspected.
- **Key rotation:** create a new restricted key, rewrite `runtime.env` with
  the hidden prompt, run `systemctl --user restart home-mcp-tunnel.service`,
  then revoke the old key.
- **Upgrade:** update `pins.json`, `package.json` and the lock in a reviewed
  change (see *Upstream version watch*), then run the installer. It installs
  new versioned directories alongside the old ones. A Desktop Commander
  release is named by its version plus the npm lock digest
  (`desktop-commander-<version>-lock-<digest>`), so a transitive-only lock
  change installs a new release; an existing one is reused only when its
  `package.json` and lock are byte-identical to the source. Run the smoke test,
  activate from an independent terminal, and keep the old directories until
  verified. To roll back, switch to the previous Home Manager generation; its
  unit still points at the old versioned directories.

Automatic maintenance recovery is narrower: it reactivates the previous
generation only when that generation contains exactly the same validated
`ConditionHost`. A missing, placeholder, or different condition refuses
automatic recovery without printing values and requires human inspection.
