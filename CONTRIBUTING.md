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

Run the locked, non-activating gates on WSL x86_64-linux:

```bash
nix develop --command make test-ci
nix develop --command make bats-docs ai-mcp-governance secrets-check-ci
nix develop --command make secrets-check-candidate ROOT="$PWD"
make workstation-check
nix develop --command make agent-validate-changed
git diff --check
```

For the DevXKit exact-revision gate and hosted routing, see [Main sentinel and Local CI](docs/runbooks/ci-main-sentinel.md).

`test-ci` includes `test-pkc`, workflow/shell lint, types and secret scanning.
GitNexus impact checks precede symbol edits; verify index freshness and inspect
direct callers when coverage is incomplete. Registration/refresh needs human
authority. Explain behavior, validation and limitations in the pull request.
PR checks use read-only permissions. Only the canonical main branch may run
write-capable updaters; forks must review their own policy before enabling them.

Publication, remote settings and host activation require separate maintainer
authority. Report vulnerabilities through [SECURITY.md](SECURITY.md).
