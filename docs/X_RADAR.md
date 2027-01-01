# X radar: on-demand, read-only

An opt-in Cursor workspace for asking a few questions about X through the
official MCP server, `https://api.x.com/mcp`. It lives in its own directory.
It is not in the global MCP manifest, Home Manager or any project, and nothing
runs in the background.

| Item | Owner |
|---|---|
| [Template](examples/x-radar/) | WorkstationKit; contains no credentials |
| X app, Client ID and credits | You, in the X developer console |
| OAuth tokens | Cursor's own local store |

## Set up once

If you already have an authenticated radar workspace, keep using its existing
path and server name. Do not overwrite its MCP config or reauthenticate just to
apply this guide. Install only the workspace rule, if absent.

1. In the X developer console, set your app to a **Public Client** (native app,
   OAuth 2.0 with PKCE, no client secret). Register the exact callback URL that
   Cursor's MCP login uses.
2. From the WorkstationKit checkout, create the workspace:

   ```bash
   radar="$HOME/.local/share/wsk-x-radar/cursor"
   if [ -e "$radar" ]; then
     echo "Already exists, nothing copied: $radar"
   else
     install -d -m 700 "$radar" "$radar/.cursor" "$radar/.cursor/rules"
     install -m 600 docs/examples/x-radar/mcp.json "$radar/.cursor/mcp.json"
     install -m 600 docs/examples/x-radar/x-radar.mdc "$radar/.cursor/rules/x-radar.mdc"
   fi
   ```

3. Edit the private workspace's `.cursor/mcp.json` in your editor. Replace
   `REPLACE_WITH_PUBLIC_CLIENT_ID` with the app's public Client ID. Do not
   add a client secret or commit the workspace. A literal public Client ID
   in this private file matches the proven native configuration.

   ```bash
   "${EDITOR:-nano}" "$radar/.cursor/mcp.json"
   ```

4. Log in using the native CLI. Before approving, check that the consent
   screen asks only for the four scopes below.

   ```bash
   cd "$radar"
   wsk-cursor-agent --check
   wsk-cursor-agent mcp enable x-radar-readonly
   wsk-cursor-agent mcp login x-radar-readonly
   wsk-cursor-agent mcp list
   ```

   The tested callback on this workstation was
   `http://localhost:8787/callback`. Use the callback observed in your own
   native login; never approve a different set of scopes.

| Scope | Why |
|---|---|
| `tweet.read` | Read posts |
| `users.read` | Identify your account and post authors |
| `bookmark.read` | Read your own bookmarks |
| `offline.access` | Refresh the login without a new browser prompt |

Do not add scopes. Do not reuse an `xurl` login here: its OAuth flow requests
broad scopes, including writes.

## Ask a question

Try the free route first. For a public post, oEmbed needs no login or credits:

```bash
curl -fsSG https://publish.twitter.com/oembed \
  --data-urlencode "url=https://x.com/example/status/1234567890" \
  --data-urlencode "omit_script=true"
```

Use the MCP server for your bookmarks, or when oEmbed is not enough:

```bash
cd "$radar"  # or the existing authenticated workspace
wsk-cursor-agent --mode ask --sandbox enabled --trust --model 'default[]' --print \
  'Use only x-radar-readonly. Read at most 5 bookmarks once, summarize privately. No writes or retries.'
```

Then ask for something bounded, for example: "Read my 5 latest bookmarks once.
Summarize each and check its main claim against a primary source."

- Authorize the specific read request and item limit before running it. Do not
  use `--force`, `--yolo`, blanket MCP approval or authorize write scopes.
- Keep to one call and at most 5 items unless you decide otherwise.
- Check claims against primary web sources. Grok's free tier is an optional
  second opinion, not a source.

The pilot read 5 bookmarks and one public post for USD 0.02 in total. Prices can
change, so check the balance in the X developer console.

## Write tools are still listed

The server advertises write tools even to this read-only login. Seeing them does
not mean they are authorized: X should reject writes because the token has no
write scope. That rejection has not been tested. Do not test it by attempting a
write. The workspace rule tells the agent not to call these tools, but it is
guidance, not enforcement. OAuth scopes and the user-authorized read budget govern use.

## From Dot or HEC

Give Dot the question, the item limit and this workspace path. In HEC, open a
separate terminal tab in the workspace and start Cursor there as shown above.
Never start the radar from a project checkout or copy its `mcp.json` into one.

Bring conclusions and public links into a project task as plain text, without
bookmark contents. The project's own agent does not need this MCP server.

## Turn it off

Close Cursor to stop using it. To remove access completely, revoke the app under
connected apps in your X account settings, then delete the workspace. Deleting
the directory alone does not invalidate a token.
