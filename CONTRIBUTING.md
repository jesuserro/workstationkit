# Contributing

Read [AGENTS.md](AGENTS.md), [workflow](docs/AGENT_WORKFLOW.md) and
[ownership](docs/TOOL_OWNERSHIP.md). Use one isolated checkout and one writer.
WorkstationKit owns workstation configuration; portable agent operations belong
to DevXKit. Frozen legacy PKC is compatibility only.

Submit only material you may publish under Apache-2.0. Identify copied or
adapted code, source revision, license and retained notices. Disclose substantive
AI assistance and review its output. Dependencies retain their own terms.
Use synthetic fixtures and reserved example domains. Keep private operational
records, credentials, encrypted production files and local state out of Git.

Public WorkstationKit uses GitHub-first validation. Before an ordinary PR, review
the assigned base-to-candidate diff, run `git diff --check` and
`nix develop --command make agent-validate-changed` on WSL x86_64-linux, and
run the [focused checks](docs/VALIDATION_MATRIX.md) for the surfaces you change.
Keep mandatory security evidence for the affected surface, including the
candidate export scan (`make secrets-check-candidate ROOT="$PWD"`) when checking
a public export. Collect applicable host or native acceptance evidence on the
target host under its existing authorization rules.

Record the exact worktree, branch or detached HEAD, assigned base, candidate
SHA and check results. Once published, verify the ordinary PR number, current
head and base, and both required GitHub Actions checks before merge. Full
Local CI is opt-in. See [Main sentinel and Local CI](docs/runbooks/ci-main-sentinel.md).
GitNexus impact checks precede symbol edits; verify index freshness and inspect
direct callers when coverage is incomplete. Registration/refresh needs human
authority. Explain behavior, validation and limitations in the pull request.
PR checks use read-only permissions. Only the canonical main branch may run
write-capable updaters; forks must review their own policy before enabling them.

Publication, remote settings and host activation require separate maintainer
authority. Report vulnerabilities through [SECURITY.md](SECURITY.md).
