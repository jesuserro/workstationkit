# Continuous self-improvement — friction budget and GitHub wave discipline

Canonical deeper policy for FirstMate/Dotfiles workers. Concise guardrails live
in [`config/pkc/AGENTS.md`](../config/pkc/AGENTS.md); this document holds
examples, GitHub semantics, and upstream-first decision order.

Related operating contract: [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md).

## Principle

Every real run is also evidence about the harness.

Workers and FirstMate should notice bugs, policy/config drift, repeated manual
steps, unnecessary token/tool cost, orchestration friction, weak observability,
brittle tests, architecture smells, stale libraries/tools, and opportunities to
adopt a better upstream capability — then improve **proportionately**.

Do **not** recreate a custom orchestration framework, telemetry cockpit, router,
or watcher just to implement this policy.

## Friction budget

### Cheap + local + low risk → fix inline

A worker/FirstMate may fix a friction in the same task when **all** are true:

- directly encountered while completing the authorized task;
- correction is small, well-understood, and reversible;
- does not materially broaden product behavior;
- deterministic validation exists or can be added cheaply;
- no sensitive/destructive authority is crossed.

Record the fix explicitly in the current issue/PR and Captain report. Do not hide
opportunistic changes.

### Larger / cross-cutting / uncertain → issue and continue

Do **not** derail the current task.

Create or update a GitHub issue with observed evidence, why it matters, proposed
owner/layer, suggested wave/milestone, dependencies, and acceptance criteria when
known. Link it from the current issue/PR/report and continue the original task
unless the friction is a correctness/safety blocker.

Before opening a new issue, **search** for an existing canonical issue.

### Blocking defect → stop / escalate

If safe completion is not possible, stop and escalate rather than work around it
invisibly.

## Dogfood examples (v0.13)

These real observations show that continuous improvement is **classification**,
not “fix everything now”.

### Cheap / local / direct

- the previous internal review found Dotfiles
  `origin/HEAD` still pointing at retired `origin/dev`.
- It directly blocked Treehouse setup, was small/reversible, and was corrected
  before the worker started.
- Archetype for an inline low-cost friction fix.

### Same task, but do not hide scope drift

- the previous internal review initially regenerated
  a generated physical tree from a Treehouse checkout. Wave 6 removed that
  ambient-state snapshot; agents use the intentional repository map and Git.
- The generated absolute root and ambient checkout inventory changed even though
  the arsenal-docs work did not intend repository-structure work.
- The PR removed the accidental diff; systemic generator/worktree instability is
  tracked in the previous internal review.
- Archetype for “revert incidental churn, file the systemic issue elsewhere”.

### Local configuration drift with a cheap future fix

- the previous internal review traced repeated Herdr
  restart-binding warnings to the primary workspace labeled `FirstMate` while
  FirstMate's canonical exact label is `firstmate`.
- Worker execution stayed healthy; restart-presentation recovery degraded.
- Fix is an official Herdr workspace rename plus a fresh-spawn proof — not editing
  persisted session JSON.

### Tool ownership debt belongs to the migration wave

- FirstMate contribution observation needs `gh api --paginate --slurp`.
- Ubuntu `gh 2.45.0` lacks it; Nix 26.05 supplies a newer `gh` with the flag.
- Not a reason to patch FirstMate. Evidence for
  the previous internal review (GitHub CLI → Home
  Manager/Nix).

### Upstream bug/gap: do not rebuild locally

- Cursor primary supervision exposed watcher/actionable-wake behavior matching
  open upstream FirstMate issue `kunchenguid/firstmate#2028`.
- Do not create a Dotfiles watcher subsystem; track/adopt upstream.
- Visible-loop inbox handoff after `pkc-firstmate-note` announce can stay
  pending on a healthy handling-successor watcher — upstream
  `kunchenguid/firstmate#5967` (candidate fix PR
  `kunchenguid/firstmate#5981`). Dotfiles the previous internal review
  owns the dogfood evidence and pin-bump follow-up; do not add a PKC wake
  consumer, poller, or external `fm-watch-arm.sh` driver.
- Historical OpenCode/Big Pickle readiness failed in isolated and FirstMate-style
  launch paths; the previous internal review owns
  that evidence. Go GLM-5.3/Flash now pass isolated headless inference through
  OpenCode and Pi (the previous internal review).
  This does not establish native FirstMate acceptance or Big Pickle readiness;
  effective routing stays gated.

## GitHub operating semantics

Use GitHub as durable project state:

| Artifact | Meaning |
|----------|---------|
| **Issue** | Non-trivial unit of product/infra/cleanup work |
| **Milestone / wave** | Coherent implementation checkpoint |
| **PR** | Implementation/delivery evidence for an issue |
| **tag + GitHub Release** | Completed semantic checkpoint worth preserving |

- Link follow-up friction to the issue/milestone where it belongs.
- Avoid creating an issue for a trivial same-scope fix that is already
  transparently recorded in the active issue/PR.
- FirstMate task names / Herdr labels should carry meaningful issue/task identity
  when one exists.
- This task contract does **not** authorize tags, releases, or merges unless a
  brief explicitly delegates them.

## Upstream-first decision order

For a discovered capability gap, prefer:

```text
configure existing upstream feature
> update upstream dependency
> contribute/report upstream
> small local adapter
> custom subsystem
```

Do not silently recreate FirstMate, Herdr, Treehouse, No Mistakes, or other
upstream responsibilities inside Dotfiles or DevXKit.

## Worker roles vs routing

Stable **roles** belong in `config/pkc/AGENTS.md`. Concrete harness/model/quota
routing belongs to FirstMate's native local dispatch (`FM_HOME` `crew-dispatch`,
`quota-axi` / `quota-array-dispatch`). See [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)
§2 and [examples/crew-dispatch.example.json](examples/crew-dispatch.example.json)
(example only; not live config).

OpenCode Go has verified opt-in headless connectivity for GLM-5.3/Flash
(the previous internal review); ephemeral credential
binding in the [smoke tool](OPENCODE.md) does not configure native FirstMate
authentication. Go live routing still requires native acceptance. Big Pickle
remains unaccepted under the previous internal review.

## PKC learning: visible Director handoff and reusable skill boundaries (2026-10-09/10)

Decision record: the previous internal review. Distinguish persistent decisions from mutable session memory: Git carries **approved policy, docs, skill sources, and evidence links**; Pi/FirstMate/Herdr/Treehouse own their runtime state. Agents must not silently rewrite their own global policy or publish changes.

### Verified dogfood observation

- The Director reached WSL through Desktop Commander and found a Pi primary visible in Herdr (idle means **awaiting activity**, not process absent).
- A check against generic `FM_HOME=~/.local/state/firstmate` incorrectly showed a stale owner. The **actual running primary** used `FM_HOME=~/.local/state/firstmate/dotfiles` and reported `can_receive=true`. Always discover the actual primary's home/lock and workspace; never guess a global home.
- `pkc-firstmate-note` recorded and announced an idempotent smoke note successfully, but the immediate receipt remained **unacknowledged**. A stored/announced note is not evidence that FM consumed it. Track the previous internal review and [upstream FirstMate earlier review](https://github.com/kunchenguid/firstmate/issues/5967); adopt an upstream fix when compatible, not a hidden watcher or secondary supervisor.
- The Director's ability to **read back receipts on demand** is distinct from FirstMate proactively initiating a new ChatGPT turn. Test and name the actual supported delivery mechanism; otherwise report that return automation is unavailable.

### Scope/ownership lessons

- Dotfiles / PKC owns reproducible Nix/Home Manager setup, pins, user policy and integration config **only**; the old Dotfiles skill catalog was retired (see superseded [ADR 0003](adr/0003-skills-architecture.md)).
- Project-specific skills stay Git-versioned under each repository's `.agents/skills/`; reusable skills may be sourced from a standalone product (e.g. DevXKit) and installed at `~/.agents/skills/` for harnesses that support it. Do not add global skills to Dotfiles merely because they run on Linux.
- DevXKit may own opt-in CLI operations, validations and portable skill packaging, **not** agent supervision, quota switching, or FirstMate/Pi/Herdr state. Use native FM quota signals and safe relaunch if proven; Codex 5-hour quota <5% → Cursor Auto continuation remains a **desired, unverified** automatic end-to-end behavior until dogfood demonstrates it.
- Example portable skill candidates: PostgreSQL metadata read-only inspection, scoped Obsidian vault discovery, isolated ephemeral Docker test environments, and Playwright smoke/evidence capture. These are **candidates, not installed capabilities**. Reuse existing CLI/MCP/tools and keep project credentials, schemas, endpoints, and destructive actions out of shared skill definitions.
- Observable work: one active writing worker per task, visible Herdr pane and correctly opened Cursor IDE treehouse; one job by default, at most three with explicit authorization. A headless worker with no inspectable window is not an acceptable normal implementation path.
- Human acceptance is a separate, explicit HEAD-bound gate after Director audit and appropriate staging; no merge, activation, release, or cleanup before PASS.

### Durable improvement loop

Record the observed behavior with source/version/time, classify a gap by its upstream owner, reuse existing issues, and only after acceptance change the smallest canonical source. Dogfood the project-local skill and the same transferable workflow on a second repository/profile; **do not conflate a documented design with a shipped capability**.
