# ADR: Git Flow PR Policy

**Date:** 2026-06-07  
**Status:** Superseded by [ADR 0011](0011-main-primary-workflow.md)
**Author:** jesus

---

## Context

The dotfiles repo provides `git feat` and `git rel` helpers for feature branches and releases. Some projects need fast local merges; others need PR-based review, checks, and traceability. A single hardcoded flow does not fit all destination repos.

This ADR records the policy engine that was implemented and later removed. Its
details remain here as historical context; it is not an active contract.

---

## Decision

### 1. Configurable flow per repo

Evolve `git feat` / `git rel` toward a policy-driven model:

- Preserve local merge for fast iteration where configured
- Optional PR creation for mature projects (`FLOW_MODE_TO_*=pr|pr_auto|pr_immediate`)
- Per-destination behavior for `dev` and `main`
- Merge strategy via `MERGE_STRATEGY_TO_DEV` and `MERGE_STRATEGY_TO_MAIN`
- Integration with project-level `make validate` / `make validate-full` when present
- `--dry-run` for non-mutating inspection

Configuration was historically via `.git-flow-policy.env` per project. Examples and
runtime for that file were removed by slice 0B; this ADR retains only the conceptual
record.

### 2. PR mode semantics

| Mode | Behavior |
| --- | --- |
| `pr` | Create PR, leave open for manual review |
| `pr_auto` | Create PR, enable auto-merge with configured strategy; if GitHub reports clean status, merge immediately with the same strategy |
| `pr_immediate` | Create PR, merge immediately with configured strategy |

Merge strategy maps to `gh pr merge` flags: `merge` → `--merge`, `squash` → `--squash`, `rebase` → `--rebase`. Strategy applies only in `pr_auto` and `pr_immediate`.

### 3. Historical implementation status

Implemented:

- `FLOW_MODE_TO_DEV=pr|pr_auto|pr_immediate` in `git feat`
- `FLOW_MODE_TO_MAIN=pr|pr_auto|pr_immediate` in `git rel`
- `MERGE_STRATEGY_TO_DEV` and `MERGE_STRATEGY_TO_MAIN`
- `git feat --dry-run` and `git rel --dry-run`
- Policy parsing, validation hooks, and bats tests with stub `gh`

---

## Consequences

### Positive

- Each project can choose local or PR-based integration per destination branch
- Manual, auto-merge, and immediate-merge variants share one policy model
- Legacy local defaults preserved when no policy file exists

### Negative

- `pr_immediate` fails when GitHub branch protection or checks block merge; no polling or retry loop is implemented

### Neutral

- The runtime, examples, operational documentation, and tests were removed by slice 0B
- ADR 0011 is the current workflow authority

---

## References

- Superseding decision: [ADR 0011](0011-main-primary-workflow.md)
- Historical implementation paths are intentionally retained only in this ADR
