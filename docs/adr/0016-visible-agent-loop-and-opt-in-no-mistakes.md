# ADR 0016: Visible agent loop and opt-in No Mistakes

**Date:** 2026-10-06
**Status:** Accepted
**Author:** Jesús / Codex

## Context

Dotfiles v1.0.2 introduced PKC launch surfaces for an external Director to hand
work to a FirstMate primary running inside the Captain-visible Herdr session.
The first v1.0.3 dogfood run exposed two gaps: duplicate
`pkc-firstmate-visible` launches could open read-only Pi processes against the
same `FM_HOME`, and durable inbox notes were not a sufficiently explicit prompt
delivery contract for an idle visible primary.

At the same time, No Mistakes remains useful as a packaged validation tool but
is not the default implementation or delivery path for Dotfiles.

## Decision

The active operational loop is:

```text
external Director
  -> upstream FirstMate inbox readiness + note + idempotent announce
  -> FirstMate primary in the Captain-visible Herdr session
  -> Codex implementation worker while viable
  -> Cursor Auto only as continuation/fallback
  -> repo-native deterministic validation
  -> review PR + GitHub CI
  -> Captain merge/tag/release decision
```

`pkc-firstmate-visible` refuses outside `HERDR_ENV=1`, checks upstream
FirstMate readiness, and refuses a held primary lock for the same `FM_HOME`
instead of opening another read-only Pi.

`pkc-firstmate-note` remains a thin wrapper around upstream FirstMate ownership:
it requires `--request-id <stable-id>` and `fm-inbox.sh ready` to report
`can_receive=true`, submits `note --json` using the caller's arguments, and then runs
`announce --json <id>` so retries repair the wake idempotently without creating
duplicate notes or controlling a Herdr terminal.

No Mistakes remains installed and configured for explicit Captain-requested
runs only. The default Dotfiles mechanical gates are repo-native deterministic
checks and GitHub CI.

## Consequences

- Visible Herdr is the operational session boundary; external Directors do not
  create hidden fallback Herdr sessions.
- Duplicate visible primary launches fail early with a clear diagnostic.
- Prompt inbox delivery uses upstream FirstMate primitives instead of a Dotfiles
  queue reimplementation.
- Codex remains the first implementation worker while quota/runway is viable;
  Cursor Auto is documented as fallback/continuation only.
- ADR 0014 is now historical for the DevX/DIL retirement and No Mistakes
  packaging/configuration, but its default delivery-gate decision is superseded.

## Known upstream gap (issue earlier review)

`can_receive=true` means the primary lock is held and wake-consumer supervision
looks healthy. It does **not** assert that a live watcher will mid-cycle surface
a newly announced `check inbox:<id>` row.

Upstream FirstMate arms handling-successor watchers with
`FM_WATCH_HANDLING_SUCCESSOR=1`. Those successors deliberately skip
`resurface_after_downtime`, and the only mid-cycle queue scan in `fm-watch.sh`
is `procevent_surface_queued` (keys `procevent:*` only). So an announced captain
inbox note can sit in `.wake-queue` until an unrelated cycle close — matching
the dogfood symptom in Dotfiles the previous internal review
and upstream [kunchenguid/firstmate#5967](https://github.com/kunchenguid/firstmate/issues/5967).

Dotfiles must not fork a second wake consumer, poll daemon, or external
`fm-watch-arm.sh` driver. Close the gap by adopting an upstream fix (candidate
[an earlier internal review](https://github.com/kunchenguid/firstmate/pull/5981)) and bumping
`config/firstmate-pin` once that fix lands on `kunchenguid/firstmate` main.

## Evidence

- `bash -n scripts/pkc-firstmate-visible.sh scripts/pkc-firstmate-note.sh`
- `pytest tests/python/test_pkc_wave6.py tests/python/test_pkc_toolchain.py`
- `make test-pkc`
- `make agent-validate-changed`
- `make workstation-check`
- GitHub CI on the review PR

## References

- the previous internal review
- the previous internal review
- [Upstream firstmate#5967](https://github.com/kunchenguid/firstmate/issues/5967)
- [Git workflow](../GIT_WORKFLOW.md)
- [PKC toolchain](../PKC_TOOLCHAIN.md)
- [ADR 0014](0014-no-mistakes-delivery-cutover.md)
