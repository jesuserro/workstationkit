# Agent runtime observability (`agent-status`, `agent-tail`)

Two read-only commands for the Director/Desktop Commander path. They answer
"which agents are running here?" and "what has this Codex session said?"
without a model, daemon, signal or prompt. Both are thin delegators published
by Home Manager (`nix/modules/workstation.nix`) that
exec the pinned DevXKit CLI: `devxkit agent status` / `devxkit agent tail` with argv
untouched ([active cutover record](runbooks/devxkit-consumer.md)).
The pinned DevXKit consumer contract owns runtime observability; local installation and activation must be verified on the actual machine.

`make agents-status` (version/path/owner inventory, v1.0.8) is unchanged and
separate; `agent-status` (singular) reports live processes.

## Fail-closed delegation gate

Both wrappers share `scripts/lib/devxkit_delegator.sh` and refuse — with the
remediation command on stderr — when the `devxkit` CLI is missing, its version is
unreadable, or it is older than stable **0.9.15**. The pin selects the
canonical v0.9.15 launch commit. The installed CLI was verified as v0.9.15;
see the [cutover and version policy](runbooks/devxkit-consumer.md).
The refusal exits **3** (the unresolved code below); there is no silent
fallback to a legacy implementation. The single install owner is the
user-level `uv tool` pin; the human upgrade sequence is in the cutover record
above. The gate never refreshes an index, initializes anything or sends
signals.

## `agent-status [--json]`

Lists processes owned by the current user whose **real executable** is Codex,
Claude Code (`claude`/`.claude-wrapped`), `cursor-agent` or OpenCode. Shells,
`timeout`, `env`, `nix` and similar wrappers are never matched by their
command text. Interpreter-hosted agents (e.g. `node …/cursor-agent/…`) match
only when the script path names the agent. Zombies are skipped.

| Field | Meaning |
| --- | --- |
| `identity` | `pid:starttime_ticks`; a reused PID has a different identity |
| `duration_seconds` | now − (boot time + start ticks); null if boot time is unreadable |
| `project` / `repo_root` / `worktree` | nearest validated `.git` dir/`gitdir:` file above the process cwd |
| `mode` | fixed allowlist token only (`app-server`, `exec`, `print`, …), never raw argv |
| `state` | `RUNNING` (process present, not stopped) or `UNKNOWN` (e.g. stopped) |

`RUNNING` never means busy, idle or waiting for input; silence is not
inferred. Environment variables and raw command lines are never read into
output. Raced or unreadable entries are skipped, not guessed.

## `agent-tail codex`

```text
agent-tail codex [--latest | --pid PID | --session ID] [--lines N]
                 [--follow-log] [--no-follow] [--timeout SECONDS] [--cwd DIR] [--codex-home DIR]
```

Source: native Codex JSONL under `$CODEX_HOME/sessions` (default `~/.codex`),
`YYYY/MM/DD/rollout-*-<id>.jsonl`. Only `response_item` / `message` with
`role: assistant` and `output_text` parts are printed (best-effort secret
redaction and ANSI/control stripping). User/developer messages, tool
calls/outputs, reasoning, token/rate events and `session_meta` content are never
emitted. Native `session_meta.id` must match the filename, otherwise the file is
ignored.

Selection:

- **default** — the unique session of the current project/worktree that a live
  Codex process provably holds open; follows it. None → explains and suggests
  `--latest`; several → lists candidates and asks for `--session`.
- **`--latest`** — newest session whose recorded cwd equals the current cwd or
  resolves to the same validated repo root (worktrees are distinct roots).
  Works for terminated sessions; prints history and does **not** follow unless
  a live identity is proven. Identical newest timestamps fail closed.
- **`--session ID`** — exact id or unique prefix (≥ 8 chars).
- **`--follow-log`** (only with `--latest` or `--session ID`; rejected with
  `--pid`, default selection or `--no-follow`) — follows that exact rollout
  file by append, **without claiming any PID** (current Codex appends and
  closes the file, so no process holds it open; 300 real sessions had no open
  fd). Timeout is mandatory: default 120 s, max 3600 s (exit 4). It ends on the
  first `task_complete` appended *after* the history was read (earlier events
  never stop it; the event is reported as a log event, not as success), on
  timeout, or if the file is replaced/truncated (inode/dev check, no
  re-binding). The timeout is checked every poll, so continuous writes cannot
  extend it. A record over 256 KiB is skipped up to its newline; its tail is
  never interpreted. Plain `--latest` is unchanged (historical, no follow).
- **`--pid PID`** — the PID must be a live Codex process of this user *and*
  hold exactly one rollout file open. A PID that merely shares a cwd is
  refused ("cannot prove binding"). **Observed limit:** the Codex 0.170
  `app-server` and the VS Code extension host on this workstation do not keep
  the rollout file open (they append and close), so `--pid`/default follow is
  refused for them; use `--latest --follow-log` / `--session ID --follow-log`.

Bounds: ≤ 300 rollout files scanned newest-first, no symlinked directories or
files, real path must stay inside the sessions root, ≤ 256 KiB per JSON line
(longer lines skipped), history read from at most the last 8 MiB, unterminated
trailing lines buffered until complete, output lines capped at 2000 chars,
`--lines` 1..1000.

Live binding (default/`--pid`) requires the process's open fd to be the same
inode and device as the rollout file, plus `pid:starttime` identity re-checked
on every poll. Follow: polls the file (0.5 s), re-checks `pid:starttime` every poll, stops if
the log is replaced or truncated (no automatic re-binding). When the process is
gone it drains the log and reports "observed process … no longer present;
exit status unknown, and this does not by itself mean the task completed". It
never claims an exit code (not obtainable for a non-child PID) or task success
from silence or exit. Only explicit `task_started`/`task_complete` log events
are echoed, labelled as log events; a `codex app-server` may keep running
after `task_complete`, so that event does not end the follow. `--timeout`
bounds follow time (exit 4).

Exit codes: `0` ok / finished observed, `2` usage, `3` unresolved, ambiguous or
unproven binding, `4` follow timeout, `130` interrupted. Never reads stdin,
needs no TTY, sends no signals, spawns no processes. Diagnostics go to stderr
prefixed `[agent-tail]`; stdout is assistant text only.

## `agent-tail claude` (historical only, v1.0.71)

```text
agent-tail claude (--latest | --session UUID) [--lines N] [--cwd DIR] [--claude-home DIR]
```

Source: `$CLAUDE_CONFIG_DIR` (default `~/.claude`)`/projects/<cwd with every
non-alphanumeric char → "-">/<uuid>.jsonl`. Verified by key names only on the
host: records have `type`, `isSidechain`, `cwd`, `sessionId`,
`message.{role,content[]}` with part types `text`/`thinking`/`tool_use`/
`tool_result`. Only main-thread (`isSidechain: false`) `type: assistant`
records' `text` parts are printed (redacted/sanitized as for Codex);
user records, thinking, tool use/results, sidechains, `<synthetic>` and
metadata never are. Fail closed unless: the project directory equals the
**exact** realpath of `--cwd` (no repo/subdir fuzzy match), the file is a
regular non-symlink file owned by the current user, and the first record
carrying `cwd`+`sessionId` matches the exact cwd and the filename UUID.
`--session` needs the full UUID (no prefix); `--latest` fails on identical
mtimes. `--pid`, `--follow-log` and the default (live) selection are refused:
no exact liveness evidence exists. Same bounds as Codex (≤ 300 files, 256 KiB
lines, last 8 MiB, `--lines` 1..1000).

## `agent-tail opencode` (historical only, v1.0.71)

```text
agent-tail opencode (--latest | --session ses_ID) [--lines N] [--cwd DIR] [--opencode-db FILE]
```

Source: `$XDG_DATA_HOME/opencode/opencode.db` (default
`~/.local/share/opencode/opencode.db`), SQLite opened with URI `mode=ro` plus
`PRAGMA query_only=ON`. Tables used (schema verified on the host):
`session(id, directory, parent_id, time_updated)`,
`message(id, session_id, time_created, data JSON{role})`,
`part(id, message_id, session_id, time_created, data JSON{type,text})`.
Fail closed unless the DB is a regular non-symlink file owned by the current
user (≤ 16 GiB), `session.directory` equals the **exact** realpath of `--cwd`,
`parent_id IS NULL` (main sessions; sub-agent sessions are never shown), and
the id matches `ses_[A-Za-z0-9]{10,64}` (`--session` needs the full id).
Parts are joined on the same `session_id`; only `message.role = assistant`
with `part.type = text` is printed (sanitized/redacted). Tool parts/results,
user text, reasoning, model and metadata are never selected. Bounds: ≤ 2000
rows, text ≤ 256 KiB per part (larger parts are skipped), total ≤ 8 MiB, 5 s query deadline. `--latest` fails on
identical `time_updated`. `--pid`, `--follow-log` and live selection are
refused. No signals are sent.

Supported agent kinds for `tail`: `codex` (live/historical), `claude` and
`opencode` (historical). **Cursor is not supported and fails closed (exit 2)**:
its transcripts (`role`/`message.content` keys) carry no exact cwd/session
metadata in their rows, so no strong mapping to a project exists; no support is
faked.


## Evidence and limits

- Delegation contract: `tests/python/test_devxkit_delegators.py` uses a fake
  `devxkit` on PATH to prove the gate fails closed on missing/old/unreadable
  versions, preserves argv, output and every exit code (`0/2/3/4/130`), and
  never falls back to a legacy implementation.
- Process/tail behavior is owned upstream by DevXKit. Historical v1.0.75
  adoption evidence used a clean standalone DevX v0.9.10 package, which
  produced identical `status --json` output (additive
  `process_inspection` key only) and identical text output on this host.
- Real structure was inspected as key names/counts only (no message text), and
  the commands were run read-only on the host.
- Generation 47 and DevXKit v0.9.15 were verified by the Director, including
  status JSON and tail help; this does not prove every live tail or harness
  skill discovery mode.
  A future stable release may pass the version gate but still requires a
  separately verified adoption record.
