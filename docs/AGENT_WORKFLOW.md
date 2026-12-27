# WorkstationKit agent workflow

## Contract

Read repository instructions and the relevant project or workflow documentation before acting. Work in the assigned checkout, preserve unrelated changes, and respect the one-owner model in [TOOL_OWNERSHIP.md](TOOL_OWNERSHIP.md).
WorkstationKit manages client configuration and launchers. Check
[code intelligence by client](GITNEXUS_OPERATIONAL_POLICY.md#code-intelligence-by-client)
for GitNexus, Serena and Context7. For portable workflows, see the
[DevXKit skills](runbooks/devxkit-consumer.md#devxkit-v12211-workflows) and
[private inventory selection](runbooks/devxkit-consumer.md#private-local-inventory).
Keep upstream changes in the owning repository.
Remove a portable implementation only after verifying adoption and confirming
that no callers still depend on it.

Before changing a function, class, or method, run GitNexus upstream impact analysis. Warn before HIGH or CRITICAL edits. If the index is stale, run `make gitnexus-status` and ask before refreshing. Before committing, run GitNexus changed-scope detection. Use the managed CLI when MCP is unavailable; see [shared agent access](GITNEXUS_OPERATIONAL_POLICY.md#shared-agent-access-v1072). Baseline graph evidence is not exact worktree coverage.

## Implementation and connector routing

Public contributors use one authoritative writer in an isolated checkout
with their chosen harness. Record the exact worktree, branch or detached
HEAD, assigned base and observed HEAD. Preserve the human main checkout and
existing Treehouse worktrees. Run deterministic checks and return the diff
and evidence for audit before any separately authorized publication.

For personal HOME work, route through the connector that owns the target.

| Connector | Use |
| --- | --- |
| [HOME Desktop Commander WSL](runbooks/home-mcp-tunnel.md) | Linux development, WSL worktrees, Git, builds, tests and WSL Core evidence |
| [HOME Desktop Commander Windows](runbooks/home-mcp-tunnel-windows.md) | Native Windows host checks and operator-authorized host work, including Windows Task Scheduler and Herdr App |

Keep credentials, initial provisioning and rotation in the operator's local
session. Use fixed verdicts or bounded metadata for evidence. Avoid reading or
printing credential files, process environments or secret values through either
connector.

## Personal WSK implementation launch

Every implementer on Jesús's personal WSK profiles must launch inside a
verified native Windows Herdr App Capacity task tab on the registered WSL Core.
The Director uses the WSL connector for the implementation workspace and Codex
CLI as the default worker. Use the existing DevXKit 1.19 native App integration.

1. Verify the installed DevXKit version and `devxkit herdr native-launch --help`.
   Use the existing repository Capacity space and exact assigned implementation
   worktree. Dry-run with the App executable, registered machine, space ID,
   folder, task name, and provider argv as a JSON array.
2. Apply the same launch with `--apply --core-socket <registered-core-socket>`
   when authorized. Record the returned machine, space, tab and terminal IDs.
   Verify the App tab in Capacity and its matching live WSL Core terminal with
   `devxkit herdr native-observe`. Confirm the worker's own cwd,
   Git worktree root, Git common dir, branch or detached HEAD, and starting SHA
   against the assignment before edits.
3. Check native provider status separately in the terminal record and Agents
   panel. If the provider has no report, record status as unknown. A DXK
   process-presence row can support liveness. Task completion depends on the
   diff and validation evidence. See [native Agents](runbooks/herdr-native-agents.md).

If native placement or native provider status cannot be verified, stop before
implementation and report HOLD with the missing evidence. Get explicit operator approval for any headless
fallback. Keep one writer and reuse an already verified task tab for
continuation. FirstMate, Pi and Treehouse remain available under explicit
opt-in. Use the existing App layout and launch mechanism without adding
mods, hooks or orchestration.

Agents must not open Cursor IDE unless the user explicitly requests it.
Opting into PKC alone does not authorize an IDE launch; this rule takes
precedence over older visibility procedures, including retained historical
runbooks. If a workflow requires Cursor visibility, leave that gate unmet
until an explicitly requested launch is verified.

## Continue an interrupted implementation

Record the task and approved scope, worktree root and Git common directory,
branch, assigned base and observed HEAD, and the native machine, space, tab and
terminal IDs. Include the exact validation command, revision and result or run
ID, the last completed step, pending checks, and any changed files or uncommitted
work. Keep local receipt paths and terminal metadata in the private handoff.

Before resuming, verify the recorded Git identity and inspect the current diff.
Use `devxkit route status --worktree "$PWD"` to check any existing DevXKit
reservation. Verify the prior writer has exited before transferring ownership.
If a reservation exists, use the DevXKit handoff dry run with the exact HEAD
and the successor's verified PID, then confirm only after checking the result.
A missing reservation leaves ownership unverified. A checkpoint or self-report
does not transfer it.

Continue in the same verified native task tab when possible. For a replacement,
use the native launch procedure above with the operator-selected provider and
verify the new terminal and provider status before edits. Hold on ambiguous
ownership, unexpected HEAD or unexplained changes. Recheck CI evidence for the
recorded SHA before reusing a result. A running validation process remains
subject to the [machine capacity preflight](runbooks/ci-main-sentinel.md#machine-capacity-preflight)
even if its writer has exited.

## Change loop

1. Establish scope and inspect the live tree.
2. Prefer upstream ownership and remove superseded compatibility paths.
3. Add deterministic pytest contracts; use Bats only for real shell/WSL behavior.
4. Run the focused check that owns the changed surface.
5. Run `make agent-validate-changed` and `git diff --check`.
6. For workstation ownership changes, also run `make test-pkc` and `make workstation-check`.
7. Record the exact worktree, branch or detached HEAD, assigned base, candidate
   SHA and validation results. Return changes for Director audit or deliver
   through the authorized PR pipeline. Follow the [GitHub-first policy](../CONTRIBUTING.md)
   for required hosted checks and applicable security and native acceptance.

Never activate Home Manager during validation. Mutable auth, caches, agent sessions, FirstMate state, and Treehouse leases stay local.

## Optional PKC: FirstMate primary and visibility (fail-closed)

This section applies after explicit opt-in to legacy FirstMate/Herdr/Treehouse.

- Prefer Pi as the visible FirstMate primary when healthy.
- Recovery alternate: `pkc-fm-cursor dotfiles` (or
  `pkc-firstmate-visible --project dotfiles --cursor-auto`) in the **same**
  visible Herdr pane after a clean `/quit` and lock release. See
  [OPERATIONS_CHEATSHEET.md](OPERATIONS_CHEATSHEET.md).
- One authoritative worker per Treehouse/worktree. Do not start a second primary
  against a held lock; do not invent Dotfiles watchers, daemons, or failover
  lanes for Codex-quota→Cursor continuation (upstream FirstMate owns that).
- Pull-based Inbox receipts/replies are acceptable evidence; do not claim
  spontaneous ChatGPT push callbacks or automatic quota handoff without proof.
- Read-only health: `pkc-firstmate-health --project <id>` (optional `--task`)
  before inventing recovery; never kill lock PIDs. Keep human `~/dotfiles`
  separate from the FM project clone / Treehouse worktree
  (previous internal record).
- **Writer Treehouse Cursor IDE gate (explicit IDE request required):** after
  FirstMate assigns a writer worktree, run `pkc-cursor-worktree` once
  (launch-at-dispatch) and require
  `cursor_worktree_verified` for that exact path/branch/HEAD before substantive
  edits. There is no native FirstMate IDE-open hook; do not invent a watcher.
  Procedure: the previous internal record.

## Runtime evidence

Before claiming an agent CLI is usable, or that another agent is running or
finished, use the read-only evidence commands instead of inference:
[AGENT_RUNTIME_HEALTH.md](AGENT_RUNTIME_HEALTH.md) (`make agent-runtime-health`,
offline by default; `PROBE=1` is an explicit bounded read) and
[AGENT_OBSERVABILITY.md](AGENT_OBSERVABILITY.md) (`agent-status`, `agent-tail`).
Quick guide: [OPERATIONS_CHEATSHEET.md](OPERATIONS_CHEATSHEET.md#agent-runtime-evidence).
These read-only commands never call a model, log in, refresh tokens or infer success. Explicit `RENEW=1` or the human-invoked maintenance run alone can authorize bounded native Vercel/Neon renewal. A HOLD or `UNKNOWN` stays visible.

## Repository map

Use [AI_REPO_MAP.md](AI_REPO_MAP.md) for intentional zones. The project intentionally has no generated physical tree snapshot because worktree paths and ambient state make it unstable.

## Sensitive surfaces

- Keep encrypted secret inputs local and encrypted (see [SECRETS_EXAMPLES.md](SECRETS_EXAMPLES.md)); never print decrypted values.
- Do not copy GitHub CLI auth stores into declarative configuration.
- Treat Windows/WSL, Docker Desktop, Azure CLI, and GitNexus as explicit host boundaries.
- Do not push, merge, tag, publish, or mutate shared infrastructure without the authority supplied by the task.

## Forge payload shell safety

Markdown in issue/PR/comment bodies is **data**. Backticks, `$()`, quotes, and
multiline fences are normal documentation, not shell syntax. Embedding that text
in an unquoted heredoc (`<<EOF`) or an interpolating shell string can execute
documented commands (observed during the previous internal review
/ the previous internal review).

Preferred publish path (ADOPT existing tools; do not invent a forge client):

1. Write the body with a non-shell writer (`Path.write_text`, editor save, or a
   quoted heredoc `<<'EOF'` when a shell must emit the file).
2. Call `gh-axi` with `--body-file <path>` (create / edit / comment / review /
   merge as applicable), or use a structured forge/API connector when the task
   already owns one.
3. Keep ownership on `gh-axi` / GitHub CLI UX — no custom publishing framework.

Forbidden for arbitrary Markdown payloads:

- unquoted heredocs (`cat <<EOF`, `python - <<EOF`, JSON built via `<<EOF`);
- embedding the body inside double-quoted shell arguments that expand `$()` or
  backticks.

Regression contract: `tests/python/test_forge_payload_shell_safety.py` (via
`make test-pkc`) proves hostile-but-benign Markdown stays literal on the
body-file path and that the unquoted-heredoc hazard class expands.

See [SCRIPT_CONVENTIONS.md](SCRIPT_CONVENTIONS.md), [TESTING.md](TESTING.md), and [VALIDATION_MATRIX.md](VALIDATION_MATRIX.md).
