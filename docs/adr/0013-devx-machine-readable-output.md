# ADR: Devx Machine-Readable Output Contract

**Date:** 2026-09-18  
**Status:** Superseded by ADR 0015
**Author:** jesus  

---

## Context

`devx` already exposes several `--json` surfaces (skills, agent usage, pr-report,
playwright resolve/doctor). Each area serialized independently (`json.dumps`,
option help text, parameter names). That duplication risked drift: mixed human
prefixes on stdout, inconsistent Unicode/`indent` behavior, and duplicated
usage event serializers.

We need a stable contract for **existing** machine-readable outputs without
forcing a universal envelope or adding `--json` to every command.

---

## Decision

### 1. JSON stdout is exclusive

When a command supports `--json`, **stdout** must be exactly one valid JSON
document (pretty-printed with indent 2, `ensure_ascii=False`, single trailing
newline). Do not mix `OK`/`WARN`/`INFO`, Rich markup, or ANSI into stdout.

### 2. Operational errors stay on stderr + exit code

Failures not represented inside the payload continue to use stderr and a
non-zero exit code. This slice does **not** require a universal JSON error
envelope.

### 3. Naming and determinism

Public keys use `snake_case` unless an external contract requires otherwise.
Do not inject generation timestamps solely to wrap JSON. Timestamps appear only
when they are real domain data.

### 4. Privacy

Public JSON must never expose secrets, API keys, prompts, sensitive backend
results, `raw_usage`, or full agent stdout/stderr.

### 5. Compatibility

Existing public shapes are contracts. Prefer additive changes. Do **not** wrap
domain payloads in a global `{schema_version, data}` envelope in this ADR.

Each domain keeps its own stable shape (e.g. skills `{"skills": [...]}`, usage
`{"events": [...], "monetary_cost": null}`).

### 6. Shared renderer

CLI public JSON rendering goes through `devx.output.render_json` (or
`echo_json`). Domain modules still build their own `dict` payloads; the helper
does not auto-serialize dataclasses/Path.

### 7. Scope of `--json`

New `--json` surfaces are out of scope unless a later ADR/slice explicitly adds
them. `devx project doctor --json` was added by issue earlier review (nested Python/uv
ownership + capabilities payload, `schema_version` 1). Other candidates such as
`agent doctor` / `playwright run` remain deferred.

---

## Consequences

### Positive

- One place for indent / Unicode / trailing newline conventions
- Clear agent guidance: parse stdout as JSON; read stderr for ops errors
- Usage history/export can share one event serializer

### Negative

- No schema version field yet; evolution relies on additive keys and tests
- Domains must remember to call the shared renderer (not auto-enforced)

### Neutral

- `json.dumps` remains valid for persistence, parsing fixtures, and non-CLI
  serialization

---

## References

- Implementation: jesuserro/devx (`src/devx/output.py` /
  `devx.output.render_json`); formerly vendored at Dotfiles
  `tools/devx/...` (removed; see ADR 0014)
- Validation: jesuserro/devx product CI
  (`test_json_output_contract.py`, `test_output.py`); Dotfiles
  `make devx-check` is pin/installer-only (see ADR 0014)
- Related: ADR [0003](0003-skills-architecture.md) (skills discovery),
  Playwright doctor JSON (slice 3A)
