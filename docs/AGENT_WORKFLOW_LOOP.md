# Agent Workflow Loop

## 1. Purpose

The **Agent Workflow Loop** is the human-oriented name for the WorkstationKit workflow that takes you from a vague idea to durable knowledge: challenge the idea, write a spec in your vault, slice work as GitHub Issues (Markdown only), implement using the repo’s real tests, then capture what matters in the vault or wiki.

The loop is **native to this WorkstationKit setup**: the active contract lives in docs, project instructions, and your `vault` tree. The former shared skill catalog was retired under PKC v1, so these names are workflow phases rather than globally published runtime assets.

**AI agents:** for orchestration, workflow selection, project delegation, and GitHub/CLI policy, read [Agent Workflow for agents](../ai/AGENT_WORKFLOW_FOR_AGENTS.md).

## 2. When to use this workflow

Use it when:

- A feature or change is **not** ready to implement in one shot from chat alone.
- You want **traceable decisions** before a PRD or technical spec.
- You need **vertical GitHub Issues** with clear acceptance criteria, without automating `gh`.
- You will implement in a **project repo** and want tests and CI aligned with that repo’s conventions.

Skip or shorten earlier phases when the scope is trivial (typos, one-line fixes) or a spec already exists and is accepted.

## 3. Mental model

| Layer | Role |
|-------|------|
| **WorkstationKit** | Method: phase names, artifact conventions, and how agents should behave. Nothing here is your project’s source of truth. |
| **vault** | Active knowledge store (private repository); follow its existing organization. The prompt launcher resolves its root with **`AI_PROMPTS_VAULT_ROOT`** (default `vault_trabajo`; see [AI_PROMPTS_SYSTEM.md](AI_PROMPTS_SYSTEM.md)). |
| **GitHub Issues** | Operational tracking: paste-ready Markdown produced in chat or an editor; optional links back to vault paths. |
| **Project repo** | Execution: code, tests, CI, canonical implementation docs. |

Do **not** hardcode personal absolute paths in docs or workflow notes. Use `AI_PROMPTS_VAULT_ROOT` and logical paths such as `projects/<project>/knowledge/...`.

## 4. End-to-end flow

Target pipeline:

```text
idea / chat
  → grill-plan (Grill Report only)
  → to-spec (PRD, contract, implementation spec, or ADR convention)
  → to-issues (Markdown for GitHub, manual paste)
  → test-driven-change (discover local test workflow, then implement)
  → vault / wiki update (implementation notes, decisions, reports, etc.)
```

Entry point: this document plus [Agent Workflow for agents](../ai/AGENT_WORKFLOW_FOR_AGENTS.md).

## 5. Phase 1: Grill the idea

**Phase:** `grill-plan`.

`grill-plan` does **not** output a PRD or GitHub Issue. It runs an interview-style pass: options, tradeoffs, resolved decisions, and risks. The artifact is a **Grill Report**.

Save the report under the vault’s reports tree, for example:

`projects/<project>/knowledge/reports/grill/`

Use the artifact paths in this document as the current path layout.

## 6. Phase 2: Convert decisions into a spec

**Phase:** `to-spec`.

Input: an accepted Grill Report (or equivalent agreed context).

Output types:

- **PRD** or product-facing brief.
- **Contract** (API/data boundaries) — use contract outline.
- **Implementation spec** — technical execution plan.
- **ADR** — do **not** invent a second ADR standard; follow the repo/vault ADR convention and store under `projects/<project>/knowledge/decisions/` when appropriate.

Typical vault folder for specs:

`projects/<project>/knowledge/reports/specs/`

## 7. Phase 3: Generate GitHub Issues Markdown

**Phase:** `to-issues`.

Produces **Markdown blocks** you paste into GitHub’s “New issue” UI. One **vertical** issue per block: goal, scope, out of scope, acceptance criteria, validation, links to the spec path (placeholders like `<spec_path>` until filed).

This phase intentionally does **not** run `gh issue create`.

Optional staging folder in the vault (if you keep drafts there):

`projects/<project>/knowledge/reports/issues/`

## 8. Phase 4: Implement with local test discovery

**Phase:** `test-driven-change`.

Before naming commands, the agent (or you) should read, in order of availability:

1. `AGENTS.md` (or project agent rules)
2. `README.md` / `CONTRIBUTING.md`
3. `Makefile` and related includes
4. `tests/` and test config (`pytest.ini`, `package.json` scripts, etc.)
5. CI config (e.g. `.github/workflows/`)

Then align implementation and validation with what the repo **actually** runs.

## 9. Phase 5: Update vault/wiki knowledge

After meaningful work, capture distilled knowledge where it belongs:

- **Wiki-style notes** (patterns, incidents, implementation notes): see [Vault Project Wiki Flow](VAULT_PROJECT_WIKI_FLOW.md).
- **Workflow artifacts** (optional): short notes under `projects/<project>/knowledge/reports/tdd-notes/` or architecture summaries under `reports/architecture-reviews/` when useful.

Keep the project repo as the **implementation** source of truth; the vault holds **reusable** context that should survive refactors.

## 10. Where artifacts live

Under `vault` (logical paths after `${AI_PROMPTS_VAULT_ROOT}`). These are optional
examples: follow existing vault organization without creating a folder scaffold.
A legacy vault is frozen and must not receive writes or bulk migrations.

| Path | Use |
|------|-----|
| `projects/<project>/knowledge/reports/grill/` | Grill Reports |
| `projects/<project>/knowledge/reports/specs/` | PRDs, contracts, implementation specs |
| `projects/<project>/knowledge/reports/issues/` | Optional drafts of issue bodies |
| `projects/<project>/knowledge/reports/architecture-reviews/` | Read-only review outputs |
| `projects/<project>/knowledge/reports/tdd-notes/` | Durable test-strategy or friction notes |
| `projects/<project>/knowledge/decisions/` | ADRs and decision records |
| `projects/<project>/knowledge/wiki/` | Optional wiki-style pages |

A `_template` project tree can mirror this layout for new projects. WorkstationKit ships the **convention**; your vault holds the **files**.

## 11. Recommended human prompts

Copy and adapt these when talking to an agent:

- “Use **grill-plan** on this idea before we implement it.”
- “Convert this Grill Report into an **implementation spec** using **to-spec**.”
- “Convert this spec into **vertical GitHub Issues Markdown** using **to-issues**.”
- “Use **test-driven-change** for this issue; **first discover** the repo test workflow from AGENTS.md, Makefile, and CI.”
- “Review the architecture in read-only mode and save any useful output under `projects/<project>/knowledge/reports/architecture-reviews/`.”
- “Follow the vault issue-bridging path conventions for drafts under `projects/<project>/knowledge/reports/`.”

## 12. What is intentionally not automated yet

- **No `gh issue create`** from these phases by default.
- **No global `/grill` command** is published; validate the manual loop before expanding the command surface.
- **No publication changes** are required for this workflow: WorkstationKit documents the convention here and does not publish a shared skill catalog.

## 13. Example: from idea to issue (generic)

**Idea:** Add an isolated fixture environment for integration tests so local runs do not hit shared infrastructure.

**Grill (`grill-plan`):** Grill Report lists constraints (runtime, data volume), rejects “always hit staging API,” chooses “docker-compose profile + seeded DB,” records risks (flaky ports, CI time).

**Spec (`to-spec`):** Implementation spec under `reports/specs/` with setup steps, teardown, and acceptance checks.

**Issues (`to-issues`):** One vertical issue: “Add compose profile and seed script for isolated integration fixtures,” with scope, out of scope, acceptance criteria, and validation commands to be filled after test discovery.

**Implementation (`test-driven-change`):** Read `Makefile` and CI; add the smallest failing test that proves isolation; implement; run the real project test command.

**Closure:** Short implementation note or wiki update in the vault; link to the merged PR in the project repo.

No domain-specific tables or pipelines—only structure you can reuse.

## 14. Checklist

- [ ] Set or confirm `AI_PROMPTS_VAULT_ROOT` points at your vault root.
- [ ] Choose `<project>` slug matching `projects/<project>/` in the vault.
- [ ] Complete Grill Report before locking a spec.
- [ ] Pick spec type (PRD / contract / implementation spec / ADR) explicitly.
- [ ] Generate issue Markdown; paste into GitHub manually.
- [ ] Discover test commands from the repo before implementing.
- [ ] Perform architecture reviews read-only unless edits are explicitly requested.
- [ ] Update vault/wiki only when knowledge is worth keeping.

## See also

- [AI_PROMPTS_SYSTEM.md](AI_PROMPTS_SYSTEM.md) — vault resolution and `ai-prompt`.
- [VAULT_PROJECT_WIKI_FLOW.md](VAULT_PROJECT_WIKI_FLOW.md) — when and where wiki notes live.
- [Agent Workflow for agents](../ai/AGENT_WORKFLOW_FOR_AGENTS.md) — matrix, delegation, safety rules for IA.
- Retired skill architecture note: [SKILLS_ARCHITECTURE.md](../ai/SKILLS_ARCHITECTURE.md).
