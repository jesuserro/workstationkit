# ADR 0012: Incremental mise adoption

**Date:** 2026-09-18
**Status:** Superseded by ADR 0015
**Author:** Jesús / Cursor Agent

---

## Context

Dotfiles previously owned portable CLIs through a hybrid stack: APT for OS and
validation baselines, uv for Python project environments, Chezmoi for
configuration materialization, NodeSource/npm for Node and AI CLIs, and Aqua
CLI (passive/opt-in) for a narrow pinned subset (`actionlint`, `osv-scanner`).

mise was previously deferred until a multi-runtime per-project need appeared.
That gate no longer matches the desired direction: we want a simpler user-level
orchestrator for portable CLIs that can consume the Aqua Registry without
requiring the Aqua CLI, while keeping APT/uv/Chezmoi/Node ownership unchanged.

A full cutover in one change would have mixed feasibility proof with PATH/CI
ownership changes. Slice **1A** therefore piloted coexistence; slice **1B**
completed the cutover.

---

## Decision

### 1. Adopt mise as the user-level portable tool orchestrator

mise is **adopted**. Its first owned tools are the former Aqua CLI-managed
subset (`actionlint`, `osv-scanner`).

### 2. What stays the same

- **APT** remains owner of the OS/base/test tooling baseline.
- **uv** remains owner of Python environments and Python project tooling
  (`tools/devx`, pytest, ruff; future ty stays with uv).
- **Chezmoi** remains owner of configuration, wrappers, and materialization.
- **NodeSource/npm** continues to manage Node and AI CLIs for now.
- **devx** diagnoses tools; it does not become a package manager.

### 3. Aqua direction

```text
Aqua CLI        → retired (runtime)
aqua.yaml       → retired
Aqua PATH       → retired

Aqua Registry   → active as mise backend/catalog
mise Aqua backend → active (aqua:<package> in mise.toml)
```

mise embeds Aqua Registry metadata and does **not** require the Aqua CLI binary.

### 4. Slice 1A (pilot — historical)

- Pinned opt-in installer: `make install-mise` (`mise v2026.9.10`).
- Read-only check: `make mise-check`.
- Root `mise.toml` + versioned `mise.lock` for:
  - `aqua:rhysd/actionlint` `1.7.12`
  - `aqua:google/osv-scanner` `2.4.0`
- Coexistence with Aqua CLI + `aqua.yaml` was intentional evidence only.
- No shell activation, no CI cutover in 1A.

### 5. Slice 1B (cutover — completed)

- **mise** is the active owner of `actionlint` / `osv-scanner`.
- Global config via Chezmoi symlink:
  `~/.config/mise/config.toml` → `~/dotfiles/mise.toml`.
- Shell activation was removed by PKC Wave 2; the Home Manager shell deliberately does not depend on mise.
- CI uses `jdx/mise-action@v4` with `install_args: --locked`.
- Aqua CLI runtime (`aqua.yaml`, installers, PATH, Make targets) retired.
- `make mise-install` reconciles tools from the lockfile (`mise install --locked`).
- `make update` reconciles via mise/lock when mise is present; no GitHub latest
  fallback for these two tools.

### 6. Explicit non-goals (still not migrated)

Node, npm, Codex, GitNexus, OpenCode, pnpm, shellcheck, shfmt, yamllint, bats,
gitleaks, Python project envs, and the devx runtime.

---

## Consequences

### Positive

- One owner for the pinned CLIs (`mise`), with Aqua Registry as catalog only.
- Local PATH and CI share the same `mise.toml` / `mise.lock`.
- Operators no longer maintain Aqua CLI + GitHub fallbacks for the same tools.

### Negative

- Operators must install mise (`make install-mise`) before tool reconcile.
- Version bumps require explicit lockfile changes in the repo.

### Neutral

- Historical Aqua CLI / Phase 2–4 language remains in CHANGELOG and older
  releases; active docs describe mise ownership.

---

## References

- [TOOL_OWNERSHIP.md](../TOOL_OWNERSHIP.md)
- [SYSTEM_DEPENDENCIES.md](../SYSTEM_DEPENDENCIES.md)
- Root `mise.toml` / `mise.lock` removed by [ADR 0015](0015-pkc-v1-single-home-manager-workstation.md)
- mise Aqua backend: https://mise.jdx.dev/dev-tools/backends/aqua.html
