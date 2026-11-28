# Astral merge policy — roadmap v1.0.51

Status: **report only; every result is HOLD**. Supports read-only evidence collection in the current private repository; visibility alone cannot authorize merging. There is no merge step, write
permission, repository-variable override, manual enable flag, PAT, or GitHub
App credential. This implements the fail-closed rollout allowed by v51.
No Home Manager activation is involved. v50 remains the sole proposal writer.

## Candidate policy

`.github/workflows/astral-automerge.yml` observes successful completions of
`test` on exactly `chore/update-astral-pins`. The read-only Python collector
queries the GitHub API, using the default token, then calls a pure predicate.
The report distinguishes content/CI patch candidates from rejected evidence;
**content_ci_candidate is never authorization to merge**.

- Only an open, non-draft `github-actions[bot]` PR within the exact
  `jesuserro/workstationkit` repository, targeting `main`, on the exact updater branch.
- Exactly one modified file: `nix/pkgs/astral-binaries.nix`. All bytes outside
  the canonical version and hash values must match the current base. A base
  behind `main`, a renamed file, an ambiguous pin, or unknown structure holds.
- Only increasing patch versions of `ruff` and/or `uv` within the same major
  and minor version, including their existing 0.x series. A patch denotes the
  version-component policy; it is not a claim upstream guarantees compatibility.
  Every change to `ty` holds, including 0.0.x/0.x, as do minor/major upgrades,
  downgrades, prereleases, unchanged-version hash changes, unchanged hashes on
  new versions, mixed safe/unsafe changes, and no-op proposals.
- A successful bot-dispatched first attempt of the exact `test.yml` workflow,
  with current PR head = triggering event SHA = fresh API run SHA. Bot reruns
  and human dispatches hold. Require complete `validate` and `nix-validate`
  jobs with their full validation, build and closure-report steps successful.
  Only the push-only `main-sentinel` may be skipped. Missing, truncated,
  unknown, failed, skipped or stale evidence holds. Candidate CI definition
  must equal the base definition. PR base/head movement during collection holds.
- Re-query `api.github.com/repos/astral-sh/{tool}/releases/tags/{version}` for
  each changed eligible tool on every report. Require a stable, non-draft tag
  with exactly one uploaded MUSL asset at the expected official download URL
  and a GitHub SHA-256 digest equal to the candidate canonical SRI hash.
  A missing or changed official digest holds. No checksum from the PR, cached
  artifact, downloaded script, or PR description is trusted.

All other Nix/workflow changes, `flake.lock`, infrastructure CLIs, and Cloudflare
`cf` beta are outside this policy. Labels and PR titles grant no authority.
API errors and partial responses produce HOLD, never a positive merge output.

## Why automatic merging stays disabled

v50 dispatches `test.yml` on a mutable branch but does not attach an authenticated
binding from the tested head SHA to a particular **scheduled** updater run.
Its updater also supports manual dispatch. The bot identity and branch name
cannot distinguish these sources. A nearby successful scheduled run is not
proof. v51 deliberately does not infer provenance from timestamps, labels,
PR bodies, or the presence of a successful run. Schedule provenance remains
unproven for every candidate, and therefore every result is HOLD.

Repository protection settings and live GitHub behavior have not been proven
by offline tests. This local implementation neither changes those settings nor
claims an end-to-end merge demonstration. Enabling merging requires a separate
reviewed change with verifiable schedule-to-head provenance, live negative-case
evidence, protection verification, and a final fresh evidence check.

## Trust boundary and future repository requirements

The `workflow_run` workflow and Python code execute from the default-branch
event SHA (`github.sha`), never the PR SHA. Candidate pin and workflow files
are fetched as API data only; no PR checkout, imports, builds, artifacts,
caches, shell interpolation, or candidate code execution occurs in this job.
The API client uses GET only and refuses redirects. All API-derived output is
reduced to fixed report messages. Permissions are `contents: read`,
`actions: read`, and `pull-requests: read`; checkout does not persist credentials.

Before a future reviewed implementation can merge:

1. Protect `main` with required exact-head `validate` and `nix-validate` checks
   from GitHub Actions, current-base validation, and enforced PR review rules.
   Protect policy/workflow changes with human review (for example CODEOWNERS).
   Do not give the bot or default token a protection/ruleset bypass. Disable
   force pushes and deletion. Required checks must not accept a name spoof
   from an unrelated workflow or app. Any unverified protection configuration
   must keep the policy in HOLD.
2. Enable squash merges and grant only a separate, narrowly guarded merge job
   the necessary default-token permissions. Never use `--admin`, a PAT, a
   bypass actor, or a manual override. Unsatisfied review/protection rules
   must leave the PR unmerged.
3. Revalidate provenance, full independent CI, current base/head, allowed paths,
   and fresh release digests immediately before calling external GitHub CLI:
   `gh pr merge <number> --squash --match-head-commit <tested-sha>`.
   Do not queue an auto-merge for a later SHA or rely on an earlier report.
   Account for release metadata movement between verification and merge;
   immutable release evidence or an explicitly reviewed fail-closed strategy
   must be proven before enabling the write path.

GitHub references: [workflow_run trust and default-branch semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run),
[workflow run API](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run),
[official release asset digest field](https://docs.github.com/en/rest/releases/assets#get-a-release-asset).

## Validation

Offline policy/API fixtures run in `make test-pkc` (and thus full CI). Focused:

```sh
nix develop --command python3 -m pytest tests/python/test_astral_automerge.py -q
ruff check scripts/astral_automerge.py tests/python/test_astral_automerge.py
actionlint .github/workflows/astral-automerge.yml
make agent-validate-changed
```

The tests prove the report-only boundary and adversarial detection; they do
not prove GitHub production branch protection, schedule provenance, atomic
release verification, or a successful automatic merge.
