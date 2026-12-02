# Astral exact-SHA merge policy

Only scheduled, App-authored patch updates of `ruff` and/or `uv` may reach
`MERGE_READY`. Everything else is `HOLD`. Home Manager activation, tags and
releases are outside this workflow.

The updater writes the scheduled workflow run ID and event into the candidate
commit. The default-branch `workflow_run` policy accepts only an ordinary
`pull_request` run for that exact head and verifies all of the following again:

- one open same-repository PR on `chore/update-astral-pins`, authored and
  committed by the configured maintenance App;
- a first-attempt successful scheduled updater run on the PR base SHA, bound to
  the head by exact commit trailers. GitHub attributes `schedule` runs to the
  user who last edited the cron line, so its `actor` and `triggering_actor` must
  both be the repository owner (`User`), not `github-actions[bot]`;
- exactly one changed file, `nix/pkgs/astral-binaries.nix`, with trusted updater
  and CI workflow bytes unchanged from the base;
- complete exact-head `validate` and `nix-validate` jobs and required steps;
- increasing patch-only `ruff`/`uv` versions, never `ty`, prereleases,
  downgrades, same-version hash changes or mixed unsafe changes;
- fresh official stable release metadata, the exact MUSL asset URL and digest;
- an up-to-date base and a final unchanged PR base/head observation.

Only after `MERGE_READY` does the workflow mint a short-lived installation
token, scoped to `contents: write` and `pull-requests: write` only, and call:

```text
gh pr merge <number> --squash --match-head-commit <tested-sha>
```

The command has no admin/bypass flag. Existing protected-main rules and exact
required checks remain authoritative; an unmet review or protection rule must
reject the merge. The repository owner must audit those live settings before
enabling the App secrets. Pending historical PRs created with `GITHUB_TOKEN`
cannot qualify because their author, commit provenance and CI event differ.

The policy runs from the reviewed default branch, checks candidates as API data,
never checks out or executes candidate code, refuses redirects, caps list sizes
and rechecks movement. API errors, missing credentials/variables, truncated jobs,
unknown protection or inconsistent evidence HOLD or fail the workflow.

Focused validation:

```sh
nix develop --command python3 -m pytest tests/python/test_astral_automerge.py -q
actionlint .github/workflows/astral-automerge.yml
```
