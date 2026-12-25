# Git workflow

`main` is the only primary branch in Dotfiles. Work happens on short-lived
feature branches and returns through repo-native deterministic validation, a
review PR, and independent GitHub CI:

```text
main -> feature branch -> repo-native checks -> PR -> GitHub CI -> main
```

The Captain retains merge authority. Workers do not push directly to `origin`,
merge, tag, or release unless the governing task explicitly delegates that
operation.

## Repository-native merge

After the exact pull request required checks (`validate` and `nix-validate`)
succeed on the PR head SHA, prefer a GitHub two-parent merge commit:

```bash
gh pr merge N --merge --match-head-commit SHA
```

`scripts/ci_main_integration.py` reuses prior PR validation only for one
verified GitHub web-flow merge commit. Squash and rebase integrations keep
full main `validate` and `nix-validate` enabled. Keep every fail-closed
check: the required PR jobs, branch protection, exact `--match-head-commit`,
and the existing sentinel verifier. Do not rewrite that verifier to accept
squash or rebase. See
[Main sentinel and exact-revision Local CI](runbooks/ci-main-sentinel.md).

Recorded hosted evidence:

- Pull request #75 merged as a two-parent GitHub merge commit. Main run
  [`51632799062`](https://github.com/jesuserro/workstationkit/actions/runs/51632799062)
  completed `main-sentinel` in 39 seconds and skipped `validate` and
  `nix-validate` after the sentinel verified the reuse conditions.
- Pull request #76 was squash-merged. Main run
  [`51845852344`](https://github.com/jesuserro/workstationkit/actions/runs/51845852344)
  kept the sentinel and reran both required jobs (`validate` about 6
  minutes, `nix-validate` about 7 minutes).

From v1.5.11, the sentinel can also mark main Nix as not applicable
(`nix_docs_not_applicable`). It does this only after all reuse checks pass,
when the PR profile build was explicitly skipped and the integrated diff only
edits allowlisted Markdown in place (`docs/GIT_WORKFLOW.md`,
`docs/runbooks/*.md`). This is separate from `reuse_nix`: no build ran.
Replaying #77's integrated diff (`673d217..eea1fec`) locally classifies it as
eligible. That is a local classification, not a hosted run.

A skipped main job is not independent proof that those tests passed on
`main`. Reuse is allowed only when the sentinel confirms the earlier PR
evidence.

## Agent delivery

FirstMate assigns one authoritative worker in a Treehouse worktree. The worker
implements, runs targeted repository checks, commits the feature branch, pushes
that branch, and opens a review PR when the task's delivery mode allows it.
Use [focused local checks and required GitHub Actions checks](../CONTRIBUTING.md)
for ordinary PRs.

```bash
git checkout -b feature/<name>
# implement and run focused checks for the changed surfaces
make agent-validate-changed
git diff --check
# commit before publishing
git push -u origin HEAD
# write the PR body to a file first (quoted heredoc or non-shell writer), then:
gh-axi pr create --title "…" --body-file pr-body.md
```

Treat the PR/issue body as data: use `--body-file` (or a structured API). Do not
pipe arbitrary Markdown through an unquoted shell heredoc. See
[AGENT_WORKFLOW.md](AGENT_WORKFLOW.md#forge-payload-shell-safety).

No Mistakes remains installed and packaged, but it is opt-in only. Run it only
when the Captain explicitly asks for a No Mistakes pass. When it is explicitly
started, drive every returned gate with `no-mistakes axi respond`; do not edit
the run worktree or hand-fix findings while a run is active.

Within one supervised run, an explicit architectural decision is sticky. A
reviewer may reopen it only with new functional evidence; if an equivalent
finding family returns after consolidation without such evidence, reject or
skip it and write no new code.

The opt-in No Mistakes policy is [`.no-mistakes.yaml`](../.no-mistakes.yaml):
Cursor is the configured delivery agent (`acpx` + `cursor-agent`); Test runs
`make test-pkc`; Lint runs `make bats-docs && make agent-validate-changed`;
Document follows the repository documentation ownership guidance. GitHub Actions
remains an independent gate. Path-scoped Nix validation stays remote and is not
pulled into every local run.

No Mistakes v1.84.0 deliberately reads code-executing repository settings from
the trusted default branch. The bootstrap PR that introduces the file therefore
runs with upstream defaults; after merge, subsequent feature branches use the
committed mapping. Do not set `allow_repo_commands: true` to bypass that trust
boundary.

## Worktree ownership

- Treehouse owns the source worktree in which the authoritative worker edits.
- No Mistakes owns a separate disposable delivery worktree under its local data
  directory only for an explicit Captain-requested No Mistakes run.
- `no-mistakes init` canonicalizes linked Git worktrees to the repository's main
  checkout identity for registration; that does not authorize a worker to edit
  the primary checkout or administer the Treehouse pool.

## Manual recovery boundary

Use the `branch_sync.next_action` returned by `no-mistakes axi status` after a
terminal run. Do not improvise reset, rebase, force-push, worktree removal, or a
second delivery path. A direct `origin` push is an exceptional human-authorized
recovery, not a compatibility fallback.

## Comparison and maintenance helpers

The following independent aliases remain available. Their implicit comparison
base is `main`; pass an explicit branch where supported to override it.

| Alias | Purpose | Default base |
|-------|---------|--------------|
| `git prettylog [base]` | Detailed commits added by the current branch | `main` |
| `git diffstat [base]` | Diff statistics for the current branch | `main` |
| `git branch-changelog [--base branch]` | Generate a branch changelog | `main` |
| `git prettysince [base]` | Commits added since a base | `main` |
| `git prettyuntil [base]` | Commits present on a base but missing locally | `main` |
| `git clean-branches` | Remove merged `codex/` and `archive/` branches | `main` |
| `git cleanBranches`, `git gclean` | Remove merged local branches while protecting primary branches | current checkout |

`git clean-branches` can delete local and remote branches. Inspect its output and
use it deliberately. It protects `main` and `master`; `dev` has no special role.

Detailed helper references live beside their scripts:

- [`scripts/git_branch_changelog.md`](../scripts/git_branch_changelog.md)
- [`scripts/git_diffstat.md`](../scripts/git_diffstat.md)
- [`scripts/git_clean_branches.md`](../scripts/git_clean_branches.md)

Historical delivery designs remain in Git history, changelogs, releases, and
ADRs such as [ADR 0011](adr/0011-main-primary-workflow.md). They are not active
fallbacks.
