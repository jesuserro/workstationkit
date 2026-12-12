<!-- gitnexus:start -->
## GitNexus: manual local registration

This is generic manual guidance, not a generated index or freshness claim.
A maintainer must explicitly authorize registration for this checkout and select
its local repository alias. Do not import another checkout's index metadata.
Run `make gitnexus-status` and compare the indexed commit with assigned worktree HEAD.
Use `gitnexus impact <symbol> --repo <registered-alias> --direction upstream`
before symbol edits and `gitnexus detect-changes --repo <registered-alias> --scope all`
before commits. A stale or incomplete result is not a verified LOW risk result;
inspect callers and run focused tests. Never refresh without human authorization.
See docs/GITNEXUS_OPERATIONAL_POLICY.md for the CLI fallback and local policy.
<!-- gitnexus:end -->

## WorkstationKit agent contract

Follow [AGENTS.md](AGENTS.md) for the canonical repository workflow, including
the DevXKit consumer boundary. Do not duplicate its policies here.

## Public contributor orientation

WorkstationKit targets WSL x86_64-linux. Read README.md, docs/AGENT_WORKFLOW.md,
docs/TOOL_OWNERSHIP.md and CONTRIBUTING.md before edits. Work in an isolated
checkout with one writer. Keep native auth, encrypted input and runtime state
outside Git; use synthetic fixtures. Do not activate, publish, push, merge or
change another repository without maintainer authority. Frozen PKC is compatibility
only; portable agent operations belong to DevXKit.

Follow the GitHub-first validation policy in CONTRIBUTING.md. Run focused local
checks before an ordinary PR. GitNexus registration is local:
verify repository path, alias and indexed commit before impact queries. Required
per-symbol upstream impact and pre-commit changed-scope checks still apply. Stale
or incomplete results are unverified; inspect callers and run focused tests.
MUST run impact analysis before editing any symbol.
Registration and refresh require explicit human authorization; never create a
competing index or edit generated blocks as ordinary source.
