---
name: pkc-firstmate-recovery
description: Recover a visible FirstMate primary in Herdr when Pi is unavailable; prefer Cursor Auto with scoped FM_HOME. Use when the Captain needs primary recovery, lock refuse, or Codex→Cursor manual handoff without a second primary.
---

# PKC FirstMate recovery (Dotfiles-local)

Repo-local skill for this Dotfiles workstation only. Not a portable cross-project
catalog entry. Never overwrite upstream FirstMate `AGENTS.md` or the human
checkout's untracked `/home/jesus/dotfiles/.agents/`.

This skill covers opt-in FirstMate primary recovery. On Jesús's personal WSK
profiles, every implementation worker must launch through DevXKit 1.19
`devxkit herdr native-launch` in a verified native Windows Herdr App Capacity
task tab on the registered WSL Core. Verify placement and provider status
separately. Headless fallback requires explicit operator approval. See the
[implementation launch procedure](../../../docs/AGENT_WORKFLOW.md#personal-wsk-implementation-launch).

## Decision tree

```text
Need FirstMate primary?
├─ Pi healthy? → pkc-firstmate-visible  (default)
├─ Pi unavailable / Cursor Auto recovery?
│  ├─ Live lock held for this FM_HOME? → STOP (use existing primary or /quit)
│  ├─ Not in visible Herdr (HERDR_ENV≠1)? → STOP (open Herdr tab first)
│  └─ Else → pkc-fm-cursor dotfiles
└─ Need automatic Codex-quota handoff? → BLOCK upstream FirstMate (not here)
```

## Native checks (before launch)

```bash
# Scoped readiness (example project home)
FM_HOME="${XDG_STATE_HOME:-$HOME/.local/state}/firstmate/dotfiles" \
  "$FIRSTMATE_SRC/bin/fm-inbox.sh" ready
# Expect: lock.state != held before starting a new primary
```

## Short commands

```bash
# 1-command recovery (sets scoped FM_HOME; no routine export):
pkc-fm-cursor dotfiles
# equivalent: pkc-firstmate-visible --project dotfiles --cursor-auto
```

Human mnemonic: `/quit` old primary → verify lock released → start Cursor Auto
in the same visible Herdr tab → inspect existing Treehouse. Details:
[docs/OPERATIONS_CHEATSHEET.md](../../../docs/OPERATIONS_CHEATSHEET.md).

## Side-effect bounds (STOP / GO)

| Action | Allowed? |
|---|---|
| Start primary in visible Herdr after lock free | GO |
| Second primary while lock held | STOP |
| Kill process / delete locks | STOP |
| Hidden Herdr session / watcher / failover daemon | STOP |
| Claim automatic quota handoff or ChatGPT push | STOP unless proven this run |
| Activate Home Manager / merge / push / close previous review | STOP without Captain PASS |

## Related

- Wrapper: `scripts/pkc-firstmate-visible.sh`
- Inbox handoff: `pkc-firstmate-note`
- Policy: `config/pkc/AGENTS.md`
