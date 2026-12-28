# Main sentinel and exact-revision Local CI

Pull requests run the independent read-only `validate` and `nix-validate`
required checks. The Nix job evaluates the PR merge diff. It examines both
sides of a rename and enables builds for CI workflow changes, Nix definitions
and workstation inputs. Explicit `workflow_dispatch` runs both full jobs,
including the locked profiles, on the selected SHA. Branch protection and
its strict required checks still govern merges.

On push, `main-sentinel` checks out the exact pushed SHA and always runs MCP
governance, action lint and the CI security targets. Only a successful
sentinel can suppress either full job. Each push gets a separate workflow
run so another push cannot cancel its sentinel.

The reuse route is limited to a non-forced push to canonical `main` containing
one verified GitHub web-flow merge commit. The previous main tip must be the
first parent. GitHub must report one associated, merged same-repository PR
with the matching merge SHA, merger, base and second parent. The workflow
and verifier must match the previous main tip. GitHub Actions must report
one successful first-attempt PR run for that head, with both required jobs
successful before the merge. The validation job records the checked-out
synthetic merge SHA in its step name. GitHub's commit API must confirm its
parents and tree match the integrated parents and tree. The PR validation
suite and governance steps must have succeeded.

The sentinel reuses a full Nix build only when the linked Nix job records a
successful locked-profile build. A successful PR job that only classified
paths leaves the main Nix build enabled, except for the narrow docs-only
case below. The sentinel uses the event payload,
local Git and a read-only GitHub token restricted to contents, Actions and
pull requests. It uses no artifacts, local receipts or PR-provided API URLs.

### Docs-only Nix not applicable

After every check above passes, the sentinel may set a separate
`nix_docs_not_applicable=true` output. This output is not `reuse_nix`. No
Nix build ran, and the sentinel does not claim that one passed. It requires all
of the following:

- The PR Nix job's path detection step succeeded.
- Its single `Validate locked flake and both HM profiles` step is reported
  as `skipped`. A missing, failed, cancelled or duplicate step does not qualify.
- A bounded, NUL-delimited
  `git diff --raw --no-renames --no-abbrev -z <before> <merge>` of the actual
  integrated change lists 1 to 64 entries. Every entry is an in-place
  modification (`M`) of an existing regular, non-executable file, with mode
  `100644` on both sides and different blobs.
- Every path is `docs/GIT_WORKFLOW.md` or a `docs/runbooks/<name>.md` file,
  with no subdirectory and a conservative character set.

Any add, delete, rename, type or mode change, symlink, submodule, other path
or empty, oversized, undecodable or unavailable diff keeps main
`nix-validate` enabled. PR titles, bodies and labels play no part.
`validate` routing ignores this output.

The allowlist is deliberately narrower than `docs/`. Nix copies the whole
source tree into the store (`sourceRoot = ../../.` in the Home MCP tunnel
module), so documentation bytes exist in a profile closure as opaque content.
No Nix expression reads, imports or executes a docs path. The copied tree is
used only to run `scripts/install-home-mcp-tunnel.sh`, which reads
`config/home-mcp-tunnel/`. `test_nix_does_not_read_docs_only_allowlist`
guards that property. An in-place Markdown edit therefore changes only a
store hash and cannot change evaluation or build success. Widen the
allowlist only through a reviewed change to the verifier.

Direct pushes, forced updates, squashes, rebases, fork integrations,
workflow or verifier changes, stale checks, ambiguous or unavailable API
evidence and failed sentinels keep full main validation enabled. The first
rollout therefore runs the full PR and main suites. The offline integration
fixture exercises subsequent eligible and fallback routes. A hosted run with
matching evidence is needed to measure savings.

For an immediate full hosted recheck, dispatch `test` on main and verify
the run SHA. To disable reuse persistently, revert the sentinel routing
change through a reviewed PR. Keep both required check names and exact-main
security and governance during rollback.

## Public WorkstationKit validation

Ordinary PRs use [focused local validation](../../CONTRIBUTING.md) and required
GitHub Actions checks. The full Local CI contract in `.project.toml` is available
by explicit opt-in for broader or exact-revision evidence. This is a workflow
policy change. The tracked production paths declare the commands and observe
evidence in Capacity, with no automatic invocation of the full runner.

## Machine capacity preflight

Coordinate one heavy Local CI run per machine across repositories and worktrees.
Before the full gate, check Capacity's Local CI rows for all registered
worktrees, including JEC, DevXKit and WorkstationKit where present. Check any
runner-owned custom evidence directory as well. If the panel is unavailable,
enumerate each registered repository's linked checkouts with
`git worktree list --porcelain` and run `devxkit ci observe --limit 10` in each
checkout as the runner's user. Record the machine, time, coverage and active or
unresolved run IDs. Confirm with the other operator if a relevant checkout or
evidence directory is missing from this inventory.

Defer a heavy run while another is active, waiting on resources or dependencies,
or still has a live child. Resolve cleanup HOLD or unavailable evidence for a
potentially active run before treating the slot as free. Recheck immediately
before starting. Capacity shows worktree-scoped observations and run details.

With DevXKit v1.20.0 or later, opt participating commands into the
[same-user host slot](https://github.com/jesuserro/devxkit/blob/v1.20.0/docs/local-ci.md#same-user-host-slot)
by adding `--machine-slot` to each `devxkit ci run` or `devxkit ci recover`
invocation. The slot coordinates participating repositories, worktrees and
evidence bases for one Unix UID using the same local `/tmp` lock inode and
process namespace. Continue the preflight for other users, WSL environments
and nonparticipating runs, including JEC. Their existing commands can stay
as configured.

- If admission reports **busy**, a participating runner holds the slot.
  Defer until it exits. Use the existing Capacity Local CI view or
  `devxkit ci observe` in the relevant worktree to inspect run evidence.
- If admission reports **cleanup HOLD**, stop and report it. Inspect the
  affected worktree and run evidence as described in the DevXKit contract.
  Keep the marker in place while runner exit or cleanup is uncertain.

## Local full gate

If you opt into full Local CI, run it from a clean, committed candidate
checkout in a visible Capacity terminal.
Use the default evidence location so the Local CI panel can observe the worktree.

```bash
candidate="$(git rev-parse HEAD)"
devxkit ci plan --expected-head "$candidate"
devxkit ci run --expected-head "$candidate"
devxkit ci status
```

For an opted-in full gate, invoke
`devxkit ci run --machine-slot --expected-head "$candidate"` in place of
the run command above.

The tracked contract runs the pinned dev-shell CI suite and MCP governance,
then the candidate-specific secret scan, locked flake and both profile builds,
ACPX presence check, changed-file validation and committed diff whitespace
check. `test-ci` already contains documentation Bats and the CI secret scan.
Changed-file validation and the whitespace check use the candidate's first
parent so a clean checkout still checks the committed change. Run the normal
uncommitted changed-file gate before committing. For a multi-commit proposal,
also review and validate the cumulative base-to-candidate diff.

A local full receipt applies to the recorded clean SHA. The hosted PR checks
and branch protection remain the integration authority.
For Director handoff, record the exact worktree, branch or detached HEAD,
assigned base, candidate SHA and focused check results. When a PR exists, add
its number and exact head and base. Include a full receipt if the full run
was requested. Use the exact-identity verification steps in the
[DevXKit delivery procedure](https://github.com/jesuserro/devxkit/blob/v1.20.0/docs/runbooks/delivery-resume.md).
