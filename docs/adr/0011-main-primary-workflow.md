# ADR 0011: Main-primary workflow

**Date:** 2026-09-18
**Status:** Accepted; delivery mechanics superseded by ADR 0016
**Author:** Jesús / Codex

## Context

Dotfiles already integrates feature PRs into `main`, but `.project.toml` selected
`dev`. `devx agent doctor` failed when that obsolete branch was absent, while
active guides still prescribed the former integration path.

## Decision

`main` remains the only primary branch of dotfiles: features start from `main`
and PRs return to `main`. That branch invariant is still current.

ADR 0016 supersedes the DevX/DIL delivery mechanics that this ADR once
described. Historically, `devx agent` used `base_branch = "main"`, and the
Implementer validated, pushed, opened a Draft PR, published evidence for its
exact HEAD, triggered CI once through PR opening, and stopped while the
Director owned subsequent review and merge decisions. That procedure is no
longer active.

Current delivery ownership and gate procedure live in
[ADR 0016](0016-visible-agent-loop-and-opt-in-no-mistakes.md). ADR 0014 remains
historical for the DevX/DIL retirement and opt-in No Mistakes package/config.

The former integration model (pre-main-primary helpers), including its scripts,
aliases, policy examples, tests, and troubleshooting skill, was already removed
by Slice 0B.

Alternatives considered at the time: keeping the old policy would have
preserved contradictory workflows; rewriting the helpers would have created a
second abstraction beside `devx agent`.

## Consequences

- Positive (historical): the main-primary decision removed the obsolete `dev`
  integration branch so local readiness no longer depended on it.
- Negative (historical): users of the removed aliases had to use Git and
  GitHub directly.
- Neutral: changelogs, releases, and ADR 0008 retain their historical meaning.
  Former DevX slice preparation and reuse guidance is superseded; current
  delivery procedure lives in ADR 0016.

## References

- [Agent workflow](../AGENT_WORKFLOW.md)
- [Git workflow](../GIT_WORKFLOW.md)
- [ADR 0008](0008-git-flow-pr-policy.md): historical record superseded by this decision.
- [ADR 0014](0014-no-mistakes-delivery-cutover.md): historical No Mistakes cutover record.
- [ADR 0016](0016-visible-agent-loop-and-opt-in-no-mistakes.md): current delivery owner and gate.
