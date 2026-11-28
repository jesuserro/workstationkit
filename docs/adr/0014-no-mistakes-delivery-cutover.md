# ADR 0014: No Mistakes delivery cutover

**Date:** 2026-10-04  
**Status:** Superseded by ADR 0016 for default delivery semantics; retained for No Mistakes packaging/configuration and DevX/DIL retirement history
**Author:** Jesús / Codex

**Status update — 2026-10-06:** ADR 0016 makes No Mistakes opt-in only. The
active Dotfiles delivery path is repo-native deterministic validation, review
PR, and GitHub CI unless the Captain explicitly asks for a No Mistakes run.

## Context

FirstMate, Herdr, and Treehouse now provide supervision, runtime visibility, and
implementation isolation. Dotfiles still carried a second DevX/DIL delivery
path: project agent configuration, Delivery Pack handoffs, a GitHub callback
workflow, cockpit reconciliation, and a privileged Codex DIL profile. Keeping
those surfaces active would make delivery ownership ambiguous.

No Mistakes v1.84.0 is already installed reproducibly by Home Manager and owns a
native disposable-worktree pipeline covering intent, review, test,
documentation, lint, guarded push, pull request creation, and CI monitoring.

## Decision

Dotfiles adopted No Mistakes as its only active local delivery gate in v1.0.2:

```text
FirstMate / one authoritative worker
  -> Treehouse source worktree
  -> committed feature branch
  -> No Mistakes disposable delivery worktree
  -> Review -> Test -> Document -> Lint -> Push -> PR -> GitHub CI
  -> Captain merge decision
```

`.no-mistakes.yaml` is the repository policy. It uses the upstream agent list
`[cursor]` (native ACP alias: `cursor-agent acp` through Home Manager–owned
`acpx` 0.19.4), maps Test and Lint through the locked `nix develop`
environment to `make test-pkc` and
`make bats-docs && make agent-validate-changed`. The Document step receives
repository-specific ownership guidance. Full Home Manager builds remain in
path-scoped independent GitHub CI and are not repeated by every local run.

`acpx` is packaged with the same `mk-npm-cli.nix` pattern as the axi CLIs
(fixed npm tarball hash, vendored `package-lock.json`, `npmDepsHash`, Node
wrapper). Do not enable `disable_project_settings` while `agent: cursor` is
selected: upstream refuses unverified ACP aliases under that boundary.

Code-executing No Mistakes settings remain trusted-default-branch only;
`allow_repo_commands` stays false. Consequently, the bootstrap PR that first
adds `.no-mistakes.yaml` is gated with upstream defaults because `main` has no
trusted copy yet. Once merged, later branches use the committed deterministic
command mapping. This is an upstream supply-chain boundary, not a local wrapper
or bypass.

ADR 0016 supersedes the default-gate part of this decision. `.no-mistakes.yaml`
and the packaged No Mistakes binary remain as the opt-in policy/tool for
explicit Captain-requested runs.

The DevX/DIL delivery configuration, callback lane, cockpit/bridge
reconciliation, DIL Codex profile, and operational handoff templates are
removed. Git history, changelog entries, and historical ADRs retain the record.
Wave 6 (ADR 0015) subsequently removed the residual workstation DevX layer.

### Options considered

1. Keep DIL as a fallback. Rejected because it preserves two authoritative
   delivery paths and overlapping lifecycle ownership.
2. Recreate DIL behavior around No Mistakes. Rejected because upstream already
   owns the gate, worktree, PR, and CI lifecycle.
3. Adopt native No Mistakes and remove overlapping active surfaces. Chosen.

## Consequences

### Positive

- One delivery owner after implementation in this historical cutover: No Mistakes.
- Independent GitHub CI and explicit Captain merge authority remain intact.
- Treehouse and No Mistakes each own one distinct worktree boundary.
- Local checks stay targeted instead of replaying the expensive Nix CI gate.

### Negative

- The bootstrap PR cannot consume its own trusted code-executing repository
  settings; the first post-merge branch is the proof of that exact mapping.
- Bootstrap dogfood still depends on machine-local `cursor-agent` plus an
  activated or otherwise PATH-visible `acpx` until Home Manager applies the
  new generation on each workstation.

### Neutral

- `main` remains the only integration branch.
- GitHub Actions remains the remote source of CI evidence.
- Merge, tag, release, and destructive authority remain human-only.

## References

- the previous internal review
- [No Mistakes v1.84.0 repo configuration](https://github.com/kunchenguid/no-mistakes/blob/v1.84.0/docs/src/content/docs/reference/repo-config.md)
- [Agent workflow](../AGENT_WORKFLOW.md)
- [Git workflow](../GIT_WORKFLOW.md)
- [PKC toolchain](../PKC_TOOLCHAIN.md)
- [ADR 0011](0011-main-primary-workflow.md)
- [ADR 0016](0016-visible-agent-loop-and-opt-in-no-mistakes.md)
