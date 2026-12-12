# Operations cheatsheet

## Default direct implementation

Use one isolated worktree and one writer. On Jesús's personal WSK profiles,
launch each implementer in a verified native Windows Herdr App Capacity task
tab through DevXKit 1.19. Verify placement and agent status separately. A
headless fallback requires explicit operator approval. Route Linux development
through HOME Desktop Commander WSL and host checks through HOME Desktop
Commander Windows. See [launch and routing](AGENT_WORKFLOW.md#implementation-and-connector-routing).

Public contributors may use their own isolated harness. The legacy FirstMate
startup, handoff, recovery and Cursor worktree visibility procedures below
apply to explicit PKC opt-ins.

## Agent runtime evidence

`agent-status` / `agent-tail` and `gnx-mcp-status` / `gnx-mcp-dedupe` delegate
to the pinned DevXKit CLI ([pinned consumer cutover](runbooks/devxkit-consumer.md))
and fail closed with the human pin-upgrade command when `devxkit` is missing or
older than the minimum stable release 1.1.0. Everything else keeps its current
owner; see [AGENT_OBSERVABILITY.md](AGENT_OBSERVABILITY.md).

Ordinary diagnostics are read-only; explicit `RENEW=1` alone permits native renewal. No model, login, signal or inferred success. Details:
[AGENT_RUNTIME_HEALTH.md](AGENT_RUNTIME_HEALTH.md),
[AGENT_OBSERVABILITY.md](AGENT_OBSERVABILITY.md).

| Question | Command |
| --- | --- |
| Read historical Claude or OpenCode assistant text | `agent-tail claude --latest` / `agent-tail opencode --latest` (exact cwd; no live/PID claim) |
| Which agents are running now? | `agent-status` (`--json` for scripts) |
| What did this Codex session say? | `agent-tail codex --latest` (historical unless a live identity is proven) |
| Follow a log that is still being written | `agent-tail codex --latest --follow-log --timeout 60` (bounded; no process claimed) |
| Tail a known process | `agent-tail codex --pid PID` is evidence only; it fails closed without the rollout file held open |
| Are CLIs installed/authenticated? | `make agent-runtime-health` (offline default) |
| Verify identity with bounded read-only requests | `make agent-runtime-health PROBE=1` (explicit; never a model call) |
| Renew eligible expired Vercel/Neon sessions | `make agent-runtime-health RENEW=1` (explicit mutation of native session; no login/model) |
| Versions/owners inventory | `make agents-status` (different tool: not live processes, not auth) |

`agent-status` RUNNING is not busy/idle/success; "finished observed" is not an
exit code or task success. HOLD/UNKNOWN in runtime health is a diagnostic, not
a fault to hide: do not auto-login, change Vercel scope, or activate Home
Manager to clear it.

## GitNexus across agents

Use `devxkit gitnexus status --all` for the managed repository inventory and
`devxkit gitnexus refresh --all --dry-run` to preview without changing indexes.
An explicit refusal (exit 3) is not a request to switch branches or bypass safety.
See the [consumer contract](runbooks/devxkit-consumer.md). Use the
canonical GitNexus CLI for read-only graph work if MCP is unavailable. See [shared access and exact worktree caveats](GITNEXUS_OPERATIONAL_POLICY.md#shared-agent-access-v1072). After human synchronization of canonical main, `make gitnexus-refresh-if-stale` is the explicit conditional refresh gate.

## Validate

Follow the [contributor policy](../CONTRIBUTING.md) and select the
[focused checks](VALIDATION_MATRIX.md) for your changes. For an explicit full
run, use the [Local CI procedure](runbooks/ci-main-sentinel.md#local-full-gate).

## Build for human activation

```bash
# HOME requires the private 0600 selector from docs/NIX_HOME_MANAGER.md.
make home-build NIX_HOME_PROFILE=jesus@home-wsl
# inspect ./result/activate; run it only at the human mutation gate
```

The HOME selected build validates and transports the selector without printing
it. `make home-build-all`, `make workstation-check`, CI, and office builds stay
pure and keep public artifacts free of the private hostname.

## Visible FirstMate in Herdr

```bash
# Run this inside the Herdr pane you are watching.
pkc-firstmate-visible

# Cursor Auto primary recovery — one command (sets scoped FM_HOME safely):
pkc-fm-cursor dotfiles
# equivalent: pkc-firstmate-visible --project dotfiles --cursor-auto

# External Director / Desktop Commander handoff after the primary is live:
pkc-firstmate-note --request-id <stable-id> -- "<handoff>"

# Pull native receipts/replies for a handoff, without claiming push callback:
pkc-firstmate-note --wait-reply 60 --request-id <stable-id> -- "<handoff>"
```

`pkc-firstmate-visible` refuses a duplicate primary for the same `FM_HOME`.
Default remains Pi; `--cursor-auto` execs interactive `cursor-agent --yolo
--sandbox disabled --approve-mcps --trust --model auto` from the verified `FIRSTMATE_SRC` checkout. Scoped recovery uses
`--project <id>` (or `pkc-fm-cursor <id>`) so `FM_HOME` becomes
`${XDG_STATE_HOME:-$HOME/.local/state}/firstmate/<id>`. Empty, slash, `..`,
invalid ids, and missing scoped homes are rejected; there is **no** silent
fallback to unscoped `~/.local/state/firstmate`. Routine recovery does **not**
require exporting `FM_HOME`.

`pkc-firstmate-note` checks upstream readiness, queues the note, and repairs the
wake idempotently through upstream FirstMate inbox commands. `--wait-reply`
uses upstream `fm-inbox.sh receipts` for bounded pull-based receipt/reply
retrieval; it succeeds only after an actual matching reply, while handled/ACK
state is exposed separately. Receipt output is filtered to the returned
note/request so unrelated inbox IDs and note bodies are not surfaced. Structured
`phase` / `verdict` / `claims` (earlier review) distinguish announced vs consumed vs
replied and never claim ChatGPT push. Optional `--repair-announce` issues at
most one native re-announce while waiting. It is not a spontaneous ChatGPT
callback. An external Director must not create a hidden Herdr session as a
fallback. If FirstMate cannot receive inbox notes, recover/start the primary in
the visible Herdr pane first. `can_receive=true` does not by itself force
mid-cycle inbox consumption; historic gaps belong to upstream FirstMate (see
issue earlier review / firstmate#5967 / an earlier internal review), not a Dotfiles watcher fork.
Runbook: the previous internal record.

### Read-only health (consumer)

```bash
pkc-firstmate-health --project dotfiles
pkc-firstmate-health --project dotfiles --task <task-id> --json --check
```

Classifies lock + live PID, wake/`can_receive`, receipt counts, crew state vs
false-stale status-log tails, and human checkout vs FM project-clone identity.
Never kills PIDs, never runs teardown/wake-drain, never starts a primary. Prefer
`fm-crew-state` / this wrapper over `tail -1` of `.status`. Runbook:
the previous internal record.

## FirstMate primary recovery (human mnemonic)

For authorized Director first-job startup or idle-owner repair in an existing
visible pane, use the on-demand bootstrap protocol.
It requires exact pane/terminal/home ownership and keeps subsequent work on
native notes and receipts. Production acceptance remains supervisor-owned.

When Pi is unavailable and you need a Cursor Auto FirstMate primary in the
**same** visible Herdr tab:

1. In the visible Herdr FM tab: `/quit` the old primary (never kill the process
   or delete locks).
2. Confirm the scoped lock released
   (`FM_HOME=… fm-inbox.sh ready` → lock not `held`).
3. Start Cursor Auto in that same visible tab with the scoped project home:
   `pkc-fm-cursor dotfiles`. Then inspect the existing task/Treehouse — do not
   spawn a second worker on the same branch.

**What persists vs per-machine:** Dotfiles pins/config are reproducible across
devices. Live tasks, Inbox receipts, credentials, Herdr sessions, Treehouse
leases, and `FM_HOME` state stay local to this machine. Pi can share a ChatGPT
subscription with other Pi sessions; Codex has its own quota window. Do **not**
fall back to API keys without explicit Captain approval. Do **not** replace a
live primary or start a hidden Herdr session. See [README.md](../README.md) and
[PKC_TOOLCHAIN.md](PKC_TOOLCHAIN.md).

## Visible Cursor Worktree Gate

**Launch-at-dispatch (explicit):** FirstMate/Treehouse assign the writer
worktree; they do **not** open Cursor IDE automatically. After spawn records
`worktree=<path>`, run one bounded launch, then require verification before
substantive edits. Full procedure:
the previous internal record.

```bash
# After spawn / Treehouse assignment (once; avoid concurrent remote installs):
pkc-cursor-worktree --branch <branch> --head <sha> --wait-seconds 18 -- /absolute/wsl/worktree
# Before substantive writer edits:
pkc-cursor-worktree --verify-only --branch <branch> --head <sha> -- /absolute/wsl/worktree
```

`pkc-cursor-worktree` opens Cursor on the exact git worktree root and verifies
`cursor --status` reports the matching WSL folder URI or shell directory
(`vscode-remote://wsl+…`). It is a bounded launcher/check for human-inspectable
Source Control diffs, not a Cursor Agent worker supervisor. Branch, HEAD, or
sibling-slot mismatches fail closed. Do not invent a Dotfiles watcher for this.

## Secrets and MCP

```bash
make secrets-check
make secrets-check-ci
make ai-mcp-governance
make ai-mcp-generate APPLY=1
```

The Age identity lives at `~/.config/sops/age/keys.txt`. Never print or commit decrypted values.

## Explicit host boundaries

```bash
make bootstrap-os DRY_RUN=1
make versions
make versions-outdated
make versions-diff
make versions-snapshot
make diagnose-windows-gh
make update-windows
make excalidraw-status
make github-identity-check
make gitnexus-status
```

There is no general update wrapper and no automatic Home Manager activation.
`make versions-snapshot` is the only versions command that writes state, and it
writes under XDG state outside the repo. Duplicate/stale tools are reported for
manual review only; do not uninstall from these reports inside an agent run.

## Herdr administrator profile and trusted launches

See the acceptance runbook for the Windows
Terminal stable profile preview, scoped agent permission flags, interactive Zsh
comments, and guarded Docker backup cleanup. Windows settings and Home Manager
activation remain Director acceptance steps.
