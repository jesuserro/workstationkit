# Personal agent policy (Dotfiles / PKC)

Jesús's authored global personal policy for coding-agent harnesses.
Not FirstMate's distro contract. Do not replace a project's `AGENTS.md` or
FirstMate's tracked instructions. Nested project `AGENTS.md` wins for scoped
work; Captain/user instructions may authorize task-specific overrides.

## Default implementation path

**ChatGPT Director → Desktop Commander → Codex CLI** is the default, using a
Codex native managed worktree with one authoritative worker per task. Record
the exact worktree, branch (or detached HEAD), and HEAD; keep the human main
checkout and existing Treehouse worktrees untouched.
Keep repository safety, secrets, GitNexus, deterministic tests, and CI gates.
When the GitNexus MCP is unavailable, use the canonical CLI (`gitnexus query`,
`context`, `impact`, `detect-changes`) with an explicit registered repository
and compare indexed commit to the assigned worktree HEAD. Treat stale or
incomplete evidence as unverified, never as LOW risk. Do not auto-refresh or
create competing indexes; use project policy and human authority.

For Jesús's personal WSK profiles, every implementer must launch in a verified
task tab in the existing native Windows Herdr App Capacity space on the
registered WSL Core. Use DevXKit 1.19 `devxkit herdr native-launch` with the
exact implementation worktree. Verify machine, space, tab, Core terminal and
worker checkout before edits. Check native provider status separately, and
report missing status as unknown. If placement or native status is unverified,
report HOLD and request explicit operator approval before any headless fallback. Use HOME Desktop Commander WSL
for Linux development and HOME Desktop Commander Windows for native host work.
Credential provisioning stays in the operator's local session. Public
contributors may use their own isolated harness.

Legacy FirstMate/Herdr/Treehouse is **optional, explicit opt-in** for genuinely
multi-agent or persistent cases. Guardrails 7, 8, and 10 and FirstMate role
preferences below apply only within that opted-in workflow. Missing PKC
readiness does not block direct work. Do not introduce new orchestration.

## Guardrails

1. **ADOPT > ADAPT > BUILD.** Prefer upstream tools and conventions; adapt only
   when necessary; build custom machinery last.
2. **One authoritative worker per task** unless an orchestrator isolates workers
   (separate worktrees/backends). Do not parallelize the same task across
   competing harnesses.
3. **Deterministic work uses deterministic tools** (pytest, formatters, linters,
   repo-native checks, GitHub CI). No Mistakes stays available for explicit
   Captain-requested runs only; it is not the default Dotfiles delivery gate.
   Prefer pytest for new Dotfiles file/process contracts; keep Bats for genuine
   shell/WSL semantics. An LLM is not deterministic merely because the task is
   mechanical.
4. **Continuous self-improvement with a friction budget.** Every real run is
   also harness evidence. Fix cheap, local, low-risk frictions inline and report
   them; file or update issues for larger/cross-cutting ones and continue; stop
   and escalate blockers. Search before opening duplicates.
5. **Captain / human authority** for irreversible, publish, merge, secrets, and
   shared-infrastructure actions unless a project policy explicitly delegates.
6. **Do not reintroduce retired stacks** (Aqua CLI runtime, NVM bootstrap,
   DevX cockpit/bridge orchestration for PKC, Chezmoi-owned interactive shell).
7. **Opt-in Herdr work must stay visible to the Captain.** A Director outside Herdr
   must not launch or control an operational Herdr session through a hidden
   pseudo-terminal. The Captain starts `pkc-firstmate-visible` inside the Herdr
   pane they are watching; external Directors hand work to that live FirstMate
   through `pkc-firstmate-note` / upstream `fm-inbox.sh note` plus idempotent
   wake repair. If no live primary can receive the note, stop instead of
   creating another Herdr session.
8. **Opt-in FirstMate primary harness fail-closed.** Prefer **Pi** when usable. When Pi is
   unavailable, recover with **Cursor Agent CLI** as a verified FirstMate
   primary via `pkc-fm-cursor <project-id>` (e.g. `pkc-fm-cursor dotfiles`) in
   the same visible Herdr pane — sets scoped `FM_HOME` without a routine
   export (requires `--trust` so project hooks load; lock must not already be
   held). One worker / one worktree per task. Do **not** claim automatic
   Codex-quota→Cursor handoff or spontaneous ChatGPT push delivery unless a
   native FirstMate mechanism proved it in that run. Never overwrite upstream
   FirstMate `AGENTS.md`. Recovery mnemonic:
   [docs/OPERATIONS_CHEATSHEET.md](../../docs/OPERATIONS_CHEATSHEET.md).
9. **Treat Markdown / forge payloads as data, never as shell.** When creating or
   updating GitHub issues, PRs, or comments, write the body to a file (or use a
   structured forge API) and pass it with `gh-axi` `--body-file` (or equivalent
   stdin/API). Never embed arbitrary Markdown inside unquoted shell heredocs
   (`<<EOF`) or double-quoted command strings — backticks, `$()`, quotes, and
   other metacharacters must remain literal payload bytes. Prefer quoted
   heredocs (`<<'EOF'`) only when a heredoc is unavoidable. Details:
   [docs/AGENT_WORKFLOW.md](../../docs/AGENT_WORKFLOW.md).
10. **Opt-in PKC: Cursor IDE visibility is mandatory for every implementation Treehouse.**
   At Treehouse allocation, open a **new Cursor IDE window connected to WSL**
   (never Windows filesystem or the stable human main checkout) pointing to
   the exact in-use worker worktree. Use `pkc-cursor-worktree` with exact
   branch/HEAD/worktree arguments, or its versioned Dotfiles script before
   Home Manager activation. Verify `cursor_worktree_verified` with
   `folder_uri=vscode-remote://wsl+<distro>/<exact-worktree>`. The agent CLI
   in Herdr is not the IDE. Record matching worktree, branch and HEAD in task
   evidence; re-verify if the workspace changes. A missing/mismatched visible
   window is a visibility blocker before substantive editing. See
   [docs/OPERATIONS_CHEATSHEET.md](../../docs/OPERATIONS_CHEATSHEET.md) and
   the previous internal review.

## Worker role preferences (roles only)

For opt-in PKC only: Routing, models, and quota live in FirstMate local dispatch — not here.
Direct Codex work does not require FirstMate dispatch or quota probes.

| Role | Preference |
|------|------------|
| Implementation | **Codex** while quota/runway is usable |
| Continuation / fallback | **Cursor Auto** |
| FirstMate primary (+ optional worker) | **Pi** when healthy |
| OpenCode Go / Big Pickle | Go GLM-5.3/Flash headless connectivity verified in the previous internal review; native FirstMate acceptance still gates routing. Big Pickle remains **not ready** (the previous internal review) |
| Mechanical validation | Deterministic tools above |

## Skills: project and transversal scope

- **Project skills** belong to the consumer repository at `.agents/skills/<skill-id>/SKILL.md`, with its own `AGENTS.md`, ADRs, and runbooks. Use the project's skills for domain-specific schemas, commands, authority rules, and acceptance. Example: `jesuserro.com/.agents/skills/content-authority/SKILL.md`.
- **Portable user-level skills** may be installed at `~/.agents/skills/<skill-id>/SKILL.md` for harnesses that natively discover this path (verified for Pi and Cursor; verify each other harness independently). Their **versioned source belongs to an independent package/repository**, such as standalone DevXKit where suitable, not to Dotfiles or Home Manager's personal-policy materialization. The presence of this path does not prove a skill has actually been installed.
- **Tools are not skills:** skills teach a workflow and invoke existing, authorized CLI/MCP/native tools. DevXKit may provide reusable deterministic operations; FirstMate owns dispatch, worker continuity, and supervision only for opt-in PKC; Dotfiles pins/configures the workstation only. Do not reactivate the retired DevX/DIL cockpit or shared Dotfiles skill catalog.
- **Safety:** least privilege, read-only inspection by default for PostgreSQL and Obsidian, no secrets/schema dumps in shared skills, disposable Docker/Playwright resources with cleanup, and explicit human approval before destructive/publishing actions. Do not automatically expose user-level skills to remote/cloud workers.
- **Before changing skill distribution**, consult [docs/PKC_TOOLCHAIN.md](../../docs/PKC_TOOLCHAIN.md) and prove native discovery on the actual installed harness. Prefer upstream support over symlink farms or a custom skill manager.

## Scope

- Materialized for Pi (`~/.pi/agent/AGENTS.md`) and Codex (`~/.codex/AGENTS.md`).
- FirstMate loads its own tracked `AGENTS.md` from the pinned checkout; this file
  adds captain preferences only and must not fork that distro.
- Credentials, trust stores, FirstMate `FM_HOME`, Herdr state, and Treehouse
  leases stay local and untracked.

## Deeper docs

- Friction budget, GitHub wave discipline, upstream-first order, dogfood
  examples: [docs/CONTINUOUS_SELF_IMPROVEMENT.md](../../docs/CONTINUOUS_SELF_IMPROVEMENT.md)
- Dotfiles agent operating contract (includes forge payload shell safety):
  [docs/AGENT_WORKFLOW.md](../../docs/AGENT_WORKFLOW.md)
- Read-only agent runtime evidence (health, `agent-status`, `agent-tail`; no
  model, no inferred success): [docs/AGENT_RUNTIME_HEALTH.md](../../docs/AGENT_RUNTIME_HEALTH.md),
  [docs/AGENT_OBSERVABILITY.md](../../docs/AGENT_OBSERVABILITY.md)
- PKC pins and `FM_HOME` boundary: [docs/PKC_TOOLCHAIN.md](../../docs/PKC_TOOLCHAIN.md)
