# GitNexus operational policy

GitNexus is a retained upstream-runtime exception because nixpkgs does not currently package it. Home Manager supplies Node.js and publishes the MCP launcher; `scripts/install-gitnexus.sh` installs the upstream CLI into the user npm prefix and maintains `~/.local/bin/gitnexus`.

## Agent-safe inspection

```bash
make gitnexus-status
scripts/gnx-mcp-status.sh    # thin DevXKit delegator: fails closed exit 1
scripts/gnx-mcp-dedupe.sh    # suggestions only; never kills; same delegation
```

The two `gnx-mcp-*` scripts exec the pinned DevXKit CLI (≥1.1.0,
[pinned consumer cutover](runbooks/devxkit-consumer.md)); with an older or
missing `devxkit` they refuse with the human pin-upgrade command instead of
running a legacy copy.

Agents may use indexed read-only queries when path alignment is healthy. A stale index is not permission to refresh it. Use `rg` and focused tests if the bounded task can continue.

Do not use `npx gitnexus` as the default agent path. Destructive subcommands are prohibited unless the task carries explicit human authority.

NO EVIDENCE ≠ LOW RISK. No inferir riesgo LOW por falta de evidencia: zero resolved callers or incomplete coverage means `coverage insufficient / unavailable`, not safety.

## Shared agent access (v1.0.72)

The managed manifest declares the same local launcher for Codex, Cursor and
OpenCode (including Go). Claude Code can use the canonical CLI or the
[local opt-in](#claude-code-local-opt-in). ChatGPT Director can execute the
same CLI through Desktop Commander. The CLI works without an agent login.

In an assigned Dotfiles worktree:

```bash
git rev-parse HEAD
gitnexus status --repo "$WORKSTATIONKIT_ROOT" --json
gitnexus query "runtime health" --repo dotfiles
gitnexus context collect --repo dotfiles --file scripts/agent_runtime_health.py
gitnexus impact collect --repo dotfiles --file scripts/agent_runtime_health.py --direction upstream
gitnexus detect-changes --repo dotfiles --scope all
```

Check the actual registered repository path and indexed commit against the
assigned checkout. An index of canonical main is useful as baseline context
in a sibling worktree, but is not evidence that new changes are indexed.
Record stale warnings, missing symbols, unresolved calls and coverage limits;
use `rg`, direct code inspection and deterministic tests to compensate.
Do not infer LOW risk from an unavailable or stale result, even if the native
tool prints LOW. Do not copy or rebuild the index per agent/worktree without
explicit authorization. Report native MCP declaration separately from a
successful client call; a shared launcher handshake proves the launcher, not
that every client session loaded it.

Use the same sequence in other registered repositories with their actual
alias/path and symbol file, not the hardcoded Dotfiles example. Prefer
precise queries, context, impact and changed scope over raw whole-graph dumps.

## Code intelligence by client

Use GitNexus for indexed relationships, Serena for symbols and references,
and Context7 for library documentation. Check the client in the intended
checkout. A declaration establishes configuration. A tool listing establishes
discovery. Verify a read-only call before relying on a server for the task.

- **Codex** — Run `codex mcp list` and check the session's available tools.
- **Cursor Agent** — Run `cursor-agent mcp list-tools serena` or
  `cursor-agent mcp list-tools context7`. Both configured routes returned
  tools with writable offline caches. Check GitNexus separately with
  `cursor-agent mcp list-tools gitnexus`.
- **OpenCode 2.6.7** — Run `opencode mcp list --standalone` in an isolated
  test project. In a fresh profile, `opencode mcp add` wrote the same
  `mcp.servers` structure as WorkstationKit. `opencode debug config --standalone`
  read it, but the standalone list reported `No MCP servers configured` and
  `GET /api/mcp` returned an empty list. The same discovery discrepancy was
  first recorded on OpenCode 2.4.1; a flat `mcp` map also yielded no servers
  on that earlier version. Until discovery works, use the
  [GitNexus CLI](#shared-agent-access-v1072), `rg` for source references and
  local dependency documentation in the shell. Retest the native layout on a
  future version before changing the generator.
  See [OpenCode MCP servers](https://opencode.ai/docs/mcp-servers/).

### Claude Code local opt-in

From the trusted project root, check `claude mcp list` and choose only the
needed command below. These [local registrations](https://code.claude.com/docs/en/mcp)
apply to this project for the current user. GitNexus can reach other registered
indexes. Serena selects the project from the working directory. Context7 sends
documentation queries to its service. Keep private data out of queries.

```bash
claude mcp add --scope local --transport stdio gitnexus -- "$HOME/.local/bin/mcp-gitnexus-launcher"
claude mcp add --scope local --transport stdio serena -- uvx --offline --from serena-agent==1.7.0 \
  serena start-mcp-server --project-from-cwd --context claude-code
claude mcp add --scope local --transport stdio context7 -- npx --offline -y @upstash/context7-mcp@4.9.20
```

Use the installed WSL launchers and existing caches. The Context7 example
selects the observed cached version for this local registration. Check the
local version before use. If a package is missing, use the shell fallback.
Check the selected entry with `claude mcp get NAME` and its connection with
`claude mcp list`. Undo a registration from the same project with
`claude mcp remove --scope local NAME`.

## Per-index busy guard (v1.0.73)

The explicit conditional refresh checks exact holders of the target database,
sidecars and staging files via `lsof`, and known repo-scoped writer targets.
Incomplete inspection fails closed. A live MCP server can access any
registered repo: CWD is not evidence of index ownership or staleness. Process
ancestry is an inferred client label only. No raw command arguments or
termination suggestions based solely on CWD.

The installed GitNexus 1.6.12 implements a per-index native writer lock
(`dist/storage/index-lock.js`) and POSIX full-rebuild staging/atomic rename
(`dist/core/run-analyze.js`); read pools detect replaced DB identity
(`dist/core/lbug/pool-adapter.js`). The conditional command therefore requests
a staged full rebuild **only on detected drift**. It refuses existing recovery
sidecars and still refuses observed holders. A preflight is a snapshot, not
a reader lock. Native failures remain failures; never remove a DB or lock to
bypass them. This is verified against the installed Linux runtime, not a
guarantee for arbitrary future GitNexus versions.

The opt-in post-commit hook only records a pending reminder; it never checks
or changes the index. Use the explicit staged command after human review.
Do not start a watcher or auto-terminate clients.

## Human-only mutation

Index analysis, pending-refresh recovery, wiki generation, cleaning, deletion of `.gitnexus/lbug`, and process termination require explicit human approval:

```bash
scripts/gnx-analyze-here.sh --skip-agents-md
scripts/gnx-refresh-pending.sh
```

Installing hooks opts into pending reminders only, not automatic refresh.
Every non-skipped commit writes `gitnexus-refresh-pending` in that worktree's
actual Git directory (including linked worktrees), with the commit and reason
`manual-refresh-required`. Marker failure warns without failing the commit.
The hook never launches GitNexus, waits for holders, kills processes, removes
locks or refreshes indexes. `DOTFILES_SKIP_HOOKS=1` and
`DOTFILES_SKIP_GITNEXUS=1` skip the reminder. Recovery through
`gnx-refresh-pending` remains an explicit human-authorized mutation; a pending
marker grants no authority to an agent.

Dotfiles analysis adds `--skip-skills` so GitNexus never generates runtime agent skill directories inside the checkout. PKC does not publish the retired shared Dotfiles skill catalog into agent runtimes.

## Explicit conditional refresh (v1.0.70)

After a human fast-forward of the canonical Dotfiles main checkout:

```bash
make gitnexus-refresh-if-stale
```

This is an explicit human mutation gate, not a background timer or a new
permission for agents. The command refuses linked worktrees, dirty checkouts,
non-main branches, and a HEAD different from the locally fetched origin/main.
It skips a current commit and analyzer, rebuilds only on missing index, commit
drift, branch drift or native analyzer drift, refuses busy or ambiguous index
state, and bounds the refresh to 180 seconds. It never kills an existing MCP,
cleans locks, regenerates skills or rewrites AGENTS.md. A result is REFRESHED
only after validating the exact main commit in the new metadata. Do not fetch
or switch branches on behalf of this command.

Index counts, durations and completeness are local evidence. Do not infer absence
of callers from a truncated graph. Refresh only on explicit human authority.
