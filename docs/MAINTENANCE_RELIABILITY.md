# Maintenance reliability and observability

This contract records the M1–M7 reliability boundary. Validation is synthetic
and non-activating; maintenance, restarts, authentication changes and remote
settings remain separate owner actions.

## Automatic proposal checks and merge gate

Runs for PRs #8 and #9 reproduced the same platform behavior: `pull_request`
runs `46806402322` and `46783184496` ended `action_required` before creating
any jobs, while exact-head manual dispatches `46806402516` and `46783190247`
passed. GitHub's
documented cause is PR creation with the repository `GITHUB_TOKEN`, not a test
failure. A manual dispatch does not satisfy protected PR checks.

Minimal owner action, after reviewing this change:

1. Create/install a repository-scoped GitHub App with only Contents read/write,
   Pull requests read/write, and Issues read/write (needed for the existing PR
   labels). Do not grant administration or a ruleset bypass.
   Each workflow additionally scopes its minted token with `permission-*`
   inputs (updaters: contents, pull requests, issues; merge: contents, pull
   requests), so a broader installation grant is never exercised.
2. Add Actions secrets `WSK_MAINTENANCE_APP_ID` and
   `WSK_MAINTENANCE_APP_PRIVATE_KEY`, plus repository variable
   `WSK_MAINTENANCE_APP_SLUG` (the App slug without `[bot]`).
3. In the existing protected `main` rule, keep `validate` and `nix-validate`
   required with "require branches to be up to date" (strict), force pushes and
   deletion disabled, and no App bypass. Read-only audit on 2026-12-02 found
   these in place, with the checks' source set to "any source" (`app_id: null`)
   and no required reviews. Set each required check's expected source to
   **GitHub Actions** so that no other App with status/check write can satisfy
   it. Do not weaken protection or create synthetic status checks. Because no
   review is required, merging Astral patches relies on the exact-SHA policy
   and required checks alone; add a review rule only if Astral patches should
   also wait for a human.
4. Re-run each updater from reviewed `main`. Close or supersede #8/#9 only after
   their replacement PRs have ordinary green `pull_request` checks. Do not merge
   the pending PRs using their diagnostic dispatch runs.

Missing App configuration fails before proposal publication. Flake-lock PRs stay
review-only. Astral patch auto-merge follows [its exact-SHA policy](ASTRAL_AUTOMERGE.md).

While App provisioning is on hold, an owner can prepare a narrowly scoped
pin update from current `main` using the existing updater commands, verify the
artifact or selected lock revisions, and run
[focused checks](../CONTRIBUTING.md) for the pin change. Record the candidate SHA,
open a normal human-authored PR and wait for both required checks on its current
head before merging. Exact-revision Local CI is available by explicit opt-in.
PR #24 used the human-authored PR route for uv and deferred ty 1.x. PR #25
used it for the three selected flake inputs.
Automated proposal checks and Astral auto-merge still need verification after
the maintenance App is provisioned.

## Version and restart evidence

WinGet verification is exact-package-ID and single-registration only. Strict
numeric versions permit the Oh My Posh three-component manifest/four-component
registration trailing-zero equivalence and a newer stable observed package that
supersedes a target (the recorded Logitech case). An exact literal match with
the offered target is confirmed even when the pre-install version is unknown
(`-IncludeUnknown`). Otherwise unknown, prerelease, downgrade, out-of-range
numeric components, duplicate identity or scope ambiguity remains pending.

Restart assessment is read-only and separate for Windows, WSL and applications:
`RESTART_REQUIRED` needs an explicit marker/message; `RESTART_NOT_REQUIRED` needs
all bounded sources accessible with affirmative negative evidence;
`RESTART_NOT_PROBED` is expected where a running app was deliberately not
inspected; inaccessible or inconclusive evidence is actionable
`RESTART_UNKNOWN`, shown and counted as WARN (never PASS). No script restarts Windows, shuts down WSL, or restarts apps.

## Report semantics and reconciliation

Markdown and derived HTML keep installed observation, approved Git state,
upstream/candidate evidence and this-run state in separate columns. The report
reconciles an exact successful package verification when the broad Windows
inventory misses Cursor, while retaining the reconciliation note. Desktop
Commander preserves its installed baseline version separately from active-unit
verification. Counts remain explicitly distinct: manager events, tool rows,
observed changes and installations are not summed. HTML is escape-first, keyboard
scrollable, status-labelled without colour-only meaning, and uses the Markdown as
its only source.

## Known upstream and compatibility findings

- The `options.json` warning was emitted twice while both Home Manager activation
  packages still built. It originates in the locked Nix/Home Manager option-doc
  evaluation path's store-context handling, not a local maintenance parser.
  Upstream correction remains unresolved; the warning is retained, never rewritten
  as PASS, and a future build failure remains fatal.
- APT phased updates are benign deferred items, not failures. A successful
  certificate package hook may warn while updating the trust bundle; nonzero APT
  exit, repository error or unverifiable installed version still fails. The exact
  upstream certificate-hook cause remains unresolved unless its full local log is
  available.
- User-facing product text is WorkstationKit. Legacy `dotfiles` state directories,
  `DOTFILES_*` compatibility inputs and the Windows mutex name remain unchanged so
  existing reports and consumers continue to resolve. This is deliberate
  compatibility, not a second product identity or an automatic state migration.
