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

Use one authoritative writer in an isolated worktree. Record the exact path,
branch (or detached HEAD), assigned base and observed HEAD. Leave the human
main checkout and existing Treehouse worktrees untouched.

For Jesús's personal WSK profiles, every implementer **must launch** in a
verified task tab in the existing native Windows Herdr App Capacity space on
its registered WSL Core. Use DevXKit 1.19's `devxkit herdr native-launch`.
Verify placement and provider status independently. A headless fallback
requires explicit operator approval. Follow the
[launch procedure](docs/AGENT_WORKFLOW.md#personal-wsk-implementation-launch).

Public contributors may use their own harness in an isolated checkout.
FirstMate and Treehouse remain explicit opt-ins. The personal native App
launch uses the existing DevXKit command and requires no new orchestration.

For the operational contract (safety, GitNexus, validation, CI, and Home Manager policy), read [docs/AGENT_WORKFLOW.md](docs/AGENT_WORKFLOW.md). Repo zone map: [docs/AI_REPO_MAP.md](docs/AI_REPO_MAP.md). Personal policy and opt-in PKC guardrails: [config/pkc/AGENTS.md](config/pkc/AGENTS.md). Direct-work and optional PKC procedures: [docs/OPERATIONS_CHEATSHEET.md](docs/OPERATIONS_CHEATSHEET.md).

Runtime evidence (read-only, no model): [docs/AGENT_RUNTIME_HEALTH.md](docs/AGENT_RUNTIME_HEALTH.md) and [docs/AGENT_OBSERVABILITY.md](docs/AGENT_OBSERVABILITY.md); when to use each is in [docs/OPERATIONS_CHEATSHEET.md](docs/OPERATIONS_CHEATSHEET.md#agent-runtime-evidence).

DevXKit is the independent portable operations and skill provider, not a required
orchestrator. Use the canonical `devxkit` CLI and `devxkit-*` skills where useful;
read the [consumer contract](docs/runbooks/devxkit-consumer.md) and
[ownership boundary](docs/TOOL_OWNERSHIP.md). Do not edit the upstream checkout
from this repository or revive retired PKC/DIL orchestration.

## Vault Project Wiki

When a relevant implementation leaves durable knowledge behind, use `docs/VAULT_PROJECT_WIKI_FLOW.md` to decide whether it belongs in `vault/projects/<project>/knowledge/...`.

- Keep the project repo as the source of truth for code and implementation docs
- Use the vault for distilled, reusable project knowledge
- Use WorkstationKit as the transversal operational layer that teaches agents when and how to capture that knowledge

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
