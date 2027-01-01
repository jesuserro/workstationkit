# Documented examples (not live runtime)

Files here are **versioned examples for operators**, not materialised
configuration under `FM_HOME` or Home Manager.

| File | Purpose |
|------|---------|
| [crew-dispatch.example.json](crew-dispatch.example.json) | Illustrative FirstMate `config/crew-dispatch.json` shape for Dotfiles worker preferences (Codex then Cursor Auto). Copy ideas into the local gitignored `$FM_HOME/config/crew-dispatch.json` owned by the FirstMate primary. Contains no credentials and is not live dispatch state. Intentionally omits OpenCode/Big Pickle routes while the previous internal review is unresolved. |
| [x-radar/](x-radar/) | Opt-in Cursor workspace template for read-only X lookups. Replace the placeholder Client ID only in your private local copy. Setup: [X_RADAR.md](../X_RADAR.md). |

Crew dispatch selection semantics belong to upstream FirstMate (`quota-axi` /
`quota-array-dispatch` runway and `spendPriority`). Array order alone is not
fallback. Policy narrative:
[AGENT_WORKFLOW.md](../AGENT_WORKFLOW.md) §2 ·
[OPERATIONS_CHEATSHEET.md](../OPERATIONS_CHEATSHEET.md) §3.1 ·
[PKC_TOOLCHAIN.md](../PKC_TOOLCHAIN.md).
