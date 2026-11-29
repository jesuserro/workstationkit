# PKC v1 toolchain

The v1 workstation makes the Kun Chen style PKC stack available reproducibly
while keeping upstream ownership intact. Wave 3 established the toolchain;
Wave 6 makes Nix/Home Manager its single user-space owner.

**Implementation default:** ChatGPT Director → Desktop Commander → Codex CLI
in a Codex native managed worktree. Direct work requires no Pi, FirstMate,
Herdr, Treehouse, Cursor IDE visibility, or manual PKC setup. Preserve human
main and existing Treehouse worktrees; keep one authoritative writer per task.
See [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) for safety, GitNexus, tests, and CI.

FirstMate/Herdr/Treehouse is **optional, explicit opt-in** for genuinely
multi-agent or persistent cases. Its runtime roles, readiness, primary recovery,
visibility gates, and manual setup below apply only to that opted-in workflow;
they are not prerequisites for direct Codex work. Package ownership and pins
remain unchanged. No new orchestration.

### PIN-FROZEN (maintenance policy)

Until an explicit reviewed unfreeze, FirstMate (`config/firstmate-pin`), Herdr,
Treehouse, and nonessential PKC pins are **PIN-FROZEN**: no upstream refresh and
no pin promotion from manual maintenance. The FirstMate maintenance stage emits
`FROZEN` with the pinned SHA and does not `ls-remote`. Real pin/checkout
problems still surface as `WARN`. Do not disable or remove agents, MCP servers,
installed tools, or active processes to satisfy the freeze—especially live
Serena/GitNexus MCP used by Codex. Scheduled lock/release proposal jobs are
unchanged; humans simply do not promote frozen pins while the policy holds.

Frozen Herdr compatibility plugins follow a **default-off registry contract**
(issue #5): `nicosuave.memex` and `persiyanov.reviewr` stay registered at
their pinned SHAs for compatibility, but **disabled** in the Herdr 0.9.5
plugin registry so their startup/event hooks never execute. The root policy
flags (Memex `index_on_startup=false`, reviewr `auto_open=false`) remain in
place as defense-in-depth for any manual re-enable. `make
herdr-plugins-check` verifies that state; `make herdr-plugins-reconcile`
restores it **fail-closed**: both registrations must already exist at the
pinned SHAs before any write — a missing entry, a pin mismatch, an ambiguous
state or an unreadable registry aborts with zero mutations, because frozen
reconcile never installs, fetches, links or updates (Herdr 0.9.5
re-registration resets `enabled=true`, so an automatic install path would
itself violate the freeze). Existing enabled entries are frozen through the
server-mediated `herdr plugin disable`; already-disabled entries are left
alone so a fully frozen machine reconciles offline. Re-enabling a frozen
plugin is a manual operator decision, never a WSK action. Operator steps
and audit evidence:
[runbooks/herdr-frozen-plugins.md](runbooks/herdr-frozen-plugins.md).

## Canonical roles

| Role | Owner | Notes |
|------|-------|-------|
| FirstMate | external pinned checkout | Distro/supervisor; not packaged as an app |
| Pi | Home Manager via narrowly pinned `nixpkgs-pi` (`pi-coding-agent` 1.0.0) | Preferred primary harness |
| Herdr | Home Manager via official packaging flake `herdrdev/herdr-nix` (prebuilt stable release binaries) | Visible session runtime |
| Treehouse | Home Manager via upstream flake `kunchenguid/treehouse` | Worktree owner |
| Memex | Home Manager via pinned GitHub release binary + `programs.memex` | Local agent-history search; daemon/embeddings/MCP off in v1.0.26 |
| herdr-reviewr / Memex Herdr plugins | Dotfiles pin + `herdr plugin install --ref` | Versions in `config/herdr-plugins-pin`; Herdr owns config/state |
| Claude Code (official) | Home Manager via locked `nixpkgs-unstable` and a narrow unfree allowlist | Optional native Claude Pro implementation harness; **FM dispatch not enabled** |
| No Mistakes | Home Manager via pinned v1.84.0 binary | Delivery validation, guarded push/PR, CI monitor |
| Codex | Home Manager via locked `nixpkgs-unstable` | Implementation while quota/runway is feasible |
| Cursor Agent | External vendor installation (`~/.local/bin/cursor-agent`) | Native recovery/continuation; not duplicated in Nix |

DIL/DevX cockpit/bridge plumbing is retired and is not a PKC fallback.

Current dated runtime/declaration, update/rollback and quota evidence lives in
the earlier review governance matrix.
The historical pin checkpoints below retain their original dates; `flake.lock`
and evaluated packages remain authoritative for the checked-out revision.

## Pins (reproducible)

Recorded in the repository:

| Component | Pin | Where |
|-----------|-----|-------|
| Pi | `pi-coding-agent` **1.0.0** | `flake.nix` input `nixpkgs-pi.url = github:NixOS/nixpkgs/master` + semantic assert `version == "1.0.0"`; exact rev only in `flake.lock`; primary channel stays `nixos-26.05` |
| Herdr | **0.9.5** at the 2026-10-24 checkpoint, via `herdrdev/herdr-nix` | Official stable binary packaging; exact authoritative revision in `flake.lock`; later upgrades via reviewed routine PRs |
| Treehouse | tagged stable release (`v3.1.5` at 2026-10-25) | `flake.nix` input `treehouse` + `flake.lock`; scheduled reviewed release PR only |
| Claude Code | `nixpkgs-unstable` locked `claude-code` | Explicit allowlist for this proprietary package only, `DISABLE_UPDATES=1`; auth remains native and private. See Claude Code Pro runbook |
| FirstMate | exact commit in `config/firstmate-pin` | external checkout only (not a flake input) |
| no-mistakes | **v1.84.0** Linux amd64 release binary | `nix/pkgs/no-mistakes.nix` (FM floor ≥ 1.46.0) |
| Memex | **0.31.1** Linux x86_64 release binary | `nix/pkgs/memex.nix` + `nix/modules/memex.nix`; upstream flake source build avoided (no cache / rust-overlay). Ops: dotfiles-342-memex-reviewr.md |
| Herdr plugins (Memex + reviewr) | exact SHAs in `config/herdr-plugins-pin` | `make herdr-plugins-reconcile` / `herdr-plugins-check`; frozen default-off: both registered but **disabled** in the Herdr 0.9.5 registry, `auto_open=false`, Memex `index_on_startup=false`; reconcile is fail-closed (no fetch, no install) |
| acpx | **0.19.4** npm tarball + vendored lock | `nix/pkgs/axi/acpx.nix` via `mk-npm-cli.nix`; ACP bridge for No Mistakes native `cursor` alias; not in FirstMate `COMMON_TOOLS` |
| gh-axi | **0.1.35** npm tarball + vendored lock | `nix/pkgs/axi/gh-axi.nix` (FM floor ≥ 0.1.29) |
| chrome-devtools-axi | **0.1.38** npm tarball + vendored lock | `nix/pkgs/axi/chrome-devtools-axi.nix` |
| tasks-axi | **0.2.6** npm tarball + vendored lock | `nix/pkgs/axi/tasks-axi.nix` (FM floor ≥ 0.2.6) |
| quota-axi | **0.1.56** npm tarball + vendored lock | `nix/pkgs/axi/quota-axi.nix` (FM floor ≥ 0.1.51) |
| lavish-axi | deferred (presentation-only) | not packaged in Wave 3 |

Primary `nixpkgs` remains `nixos-26.05` for Home Manager and shared packages.
`nixpkgs-pi` is a **narrow** second input used only to provide a current-enough
`pi-coding-agent` for the pinned FirstMate revision (Pi APIs across 0.84.x–1.0.x).
Do not install Pi via global npm for this path. Do not bump Pi merely because
FirstMate has a 1.0.1 compatibility test — advance `flake.lock` only when the
selected nixpkgs revision packages the desired version and smoke stays green.

### Freshness strategy (earlier review)

| Component | Strategy |
|-----------|----------|
| nixpkgs / home-manager | Moving release refs; scheduled `update-flake-lock` runs `nix flake update nixpkgs home-manager` then validates + opens a PR |
| nixpkgs-pi | Moving `master` ref; lock owns exact rev; **manual/reviewed only** (workflow must not advance it). Semantic guard in `flake.nix`: `pi-coding-agent.version == "1.0.0"` |
| Herdr | Official `herdr-nix` moving input packages stable release binaries; Tuesday/Friday lock PR + builds; review FirstMate compatibility before merge/activation, never auto-merge |
| Treehouse | Explicit stable release tag in `flake.nix`; `update-treehouse.yml` proposes tag + Treehouse-only lock node, validates both profiles and opens a reviewed PR. No auto-merge or runtime `treehouse update` |
| FirstMate | Keep `config/firstmate-pin` + `make firstmate-reconcile`. A flake/`flake = false` input would pull into the Nix store and blur the mutable `FIRSTMATE_SRC` / `FM_HOME` / project-trust boundary; evidence does not show that conversion is safer |
| no-mistakes / axi CLIs | Custom pinned packages today (version + hash / generated npm lock). Upstream pnpm locks and `fetchPnpmDeps`/`pnpmConfigHook` need a separate packaging evaluation; do not turn the v1 cutover into multi-package packaging research |

FirstMate has no stable release tags. Dotfiles pins an exact SHA and reconciles
a local clone; it does not vendor FirstMate sources into this repository.

Scheduled freshness: `.github/workflows/update-treehouse.yml` separately checks upstream stable Treehouse releases on Tuesday/Friday and opens a reviewed PR (tag + only Treehouse lock node, CI and both Home Manager builds). **No auto-merge or runtime self-update.**

Scheduled freshness: `.github/workflows/update-flake-lock.yml` updates **only**
`nixpkgs`, `home-manager`, `nixpkgs-unstable` and `herdr-nix`, runs `make nix-check` + both HM profile builds on
that revision, then opens a reviewable PR (no auto-merge). It does **not** claim
to advance all flake inputs. Bot lock-only PRs run full independent CI via explicit workflow_dispatch
from the validated lock updater; ordinary code PRs still trigger pull_request
validation. No approval prompt and no auto-merge. Daily human flow: [UPDATE.md](UPDATE.md).

### Manual Pi bump

`nixpkgs-pi` is a special compatibility input. To advance it intentionally:

1. Update the lock for that input only: `nix flake update nixpkgs-pi`
2. Inspect the resulting package version (must stay compatible with FirstMate):
   `nix eval --impure --raw --expr '(builtins.getFlake (toString ./.)).inputs.nixpkgs-pi.legacyPackages.x86_64-linux.pi-coding-agent.version'`
3. If the version is still `1.0.0`, leave the semantic assert in `flake.nix` unchanged.
   If a newer Pi version is desired, deliberately edit the assert (and docs) in the same PR.
4. Run `make nix-check`, `make home-build` for both profiles, and a real FirstMate/Pi
   smoke before merge. Do not bump Pi merely for FirstMate's 1.0.1 compatibility coverage.

## Local path boundary

| Path | Purpose | Tracked? |
|------|---------|----------|
| `~/.local/share/firstmate-src` (`FIRSTMATE_SRC`) | Pinned FirstMate code root | No |
| `~/.local/state/firstmate` (`FM_HOME`) | Mutable operational home (`state/`, `data/`, `config/`, `projects/`) | No |
| Pi credentials / sessions under `~/.pi/` | Harness auth state | No |
| Herdr session state under `~/.config/herdr/` | Runtime state | No |
| Treehouse leases under `~/.treehouse/` | Worktree pool state | No |
| No Mistakes state under `~/.no-mistakes/` | Gate repos, disposable run worktrees, logs and DB | No |

Home Manager declares `FM_HOME`, `FIRSTMATE_SRC`, and preferred `FM_BACKEND=herdr`
in `nix/modules/pkc.nix`. Those environment values apply after a human activates
a generation; bootstrap commands below also work from a built `result/` without
activation.

### Visible Herdr contract for an external Director

When the Director runs outside Herdr (for example ChatGPT in Chrome using Desktop
Commander), it must not launch a second hidden Herdr client/session to drive
FirstMate. The Captain opens or attaches Herdr. With explicit authorization the
Director can use the on-demand first-job bootstrap
in an existing visible pane, with exact terminal/home/PID guards and an opt-in
native cold start. Otherwise the Captain starts the primary in the pane they
are watching:

```bash
pkc-firstmate-visible
# Cursor Auto recovery (same visible pane; scoped project home in one command):
pkc-fm-cursor dotfiles
# equivalent: pkc-firstmate-visible --project dotfiles --cursor-auto
```

That launcher refuses unless `HERDR_ENV=1`, changes to the pinned FirstMate
checkout, selects `FM_BACKEND=herdr`, checks upstream FirstMate readiness, and
refuses when the same `FM_HOME` already has a held primary lock so it does not
open a second primary. Default remains Pi. With `--cursor-auto` it execs
interactive `cursor-agent --yolo --sandbox disabled --approve-mcps --trust --model auto` from verified `FIRSTMATE_SRC`
(project hooks require `--trust`). `--project <id>` (and `pkc-fm-cursor <id>`)
sets `FM_HOME` to `${XDG_STATE_HOME:-$HOME/.local/state}/firstmate/<id>` and
rejects empty/slash/`..`/invalid ids and missing scoped homes — never a silent
fallback to unscoped `~/.local/state/firstmate`. Routine recovery does not
require exporting `FM_HOME`.

Afterwards an external Director hands work to that primary through FirstMate's
own durable out-of-band inbox, not through Herdr terminal control:

```bash
pkc-firstmate-note --request-id <stable-id> -- "<handoff>"
```

`pkc-firstmate-note` delegates to upstream `fm-inbox.sh`: it requires
`--request-id <stable-id>`, checks `ready`, refuses unless `can_receive=true`,
submits `note --json` with the caller's arguments, and runs
`announce --json <id>` as an idempotent wake repair. With `--with-receipts` or
`--wait-reply <seconds>`, it reads upstream `receipts --all-pending
--all-handled --all-replies` so the Director can pull durable acknowledgement
and reply state without inventing a callback channel. The wrapper filters
receipts to the exact returned note/request; `--wait-reply` requires an actual
matching reply and returns nonzero on timeout even if the note was merely
handled or acknowledged. When the primary is not receivable, do not create
another Herdr session; ask the Captain to start or recover the visible primary.

`can_receive=true` is a readiness gate (lock held + wake-consumer healthy), not
a guarantee that the live watcher mid-cycle surfaces the new `inbox:*` check.
Consumption (`fm-wake-drain` + `fm-inbox.sh drain --ack`) stays upstream-owned.
Until [firstmate#5967](https://github.com/kunchenguid/firstmate/issues/5967) is
fixed on the pinned SHA, a handling-successor watcher may leave an announced
note pending until an unrelated cycle close (see Dotfiles
the previous internal review and ADR 0016). Do not
work around that in PKC with a second orchestration plane.

Read-only consumer health (no daemon, no teardown, no PID kills):

```bash
pkc-firstmate-health --project dotfiles [--task <id>] [--json] [--check]
```

See the previous internal record.

Visible work must also be inspectable in Cursor on the exact Treehouse root.
Upstream FirstMate has no reliable native assignment hook that opens Cursor IDE
(WSL Remote) on a new writer Treehouse — `fm-cursor-lib` owns Cursor **Agent**
resolution only. Dotfiles therefore uses an **explicit launch-at-dispatch**
step with the existing launcher (see
the previous internal record);
do not add a Dotfiles polling daemon or second controller.

```bash
# Once after spawn records the exact Treehouse root:
pkc-cursor-worktree --branch <branch> --head <sha> --wait-seconds 18 -- /absolute/wsl/worktree
# Gate before substantive edits:
pkc-cursor-worktree --verify-only --branch <branch> --head <sha> -- /absolute/wsl/worktree
```

The launcher resolves the git top-level, optionally verifies branch and HEAD,
opens Cursor when not in `--verify-only` mode, and checks `cursor --status` for
the matching WSL folder URI or shell directory. It fails closed on sibling-slot,
branch, or HEAD mismatch and does not launch or supervise a Cursor Agent worker.

## Reconcile FirstMate

After `config/firstmate-pin` records the desired SHA:

```bash
make firstmate-reconcile
make firstmate-check
```

`scripts/reconcile-firstmate.sh` clones or fast-forwards the checkout to the pin
and creates the empty FM_HOME layout. It never launches a crew.

## Build without activating

```bash
make nix-check
make home-build NIX_HOME_PROFILE=jesus@home-wsl
make home-build NIX_HOME_PROFILE=jesus@office-wsl
```

The selected HOME build requires the private host selector documented in
`NIX_HOME_MANAGER.md`; it passes that value only to impure HOME evaluation.
The office build is pure. Use `make home-build-all` for the pure two-profile
proof when no activation candidate is needed.

Prove Pi from the build result (no Home Manager switch):

```bash
./result/home-path/bin/pi --version
```

Herdr and Treehouse land beside it:

```bash
./result/home-path/bin/herdr --version
./result/home-path/bin/treehouse --version
```

## Human gate (Phase A stop)

Bootstrap stops before these human-only steps:

1. Launch Pi from the built result and authenticate ChatGPT Plus/Pro:

   ```bash
   ./result/home-path/bin/pi
   # inside Pi:
   /login
   ```

   Select ChatGPT Plus/Pro (OpenAI Codex) and finish the browser OAuth flow.
   Do not create API keys or new subscriptions when that subscription suffices.

2. Launch Pi once from the pinned FirstMate checkout and approve project trust:

   ```bash
   export FM_HOME="${XDG_STATE_HOME:-$HOME/.local/state}/firstmate"
   cd "${XDG_DATA_HOME:-$HOME/.local/share}/firstmate-src"
   /path/to/result/home-path/bin/pi
   ```

   Approve the project trust prompt so tracked `.pi/extensions/*.ts` may load.

Do not launch an operational FirstMate crew in Phase A. Herdr has no separate
subscription gate; visual attach is optional acceptance only.

## Universal toolchain (Phase B)

Upstream FirstMate `COMMON_TOOLS` requires `node`, `git`, `gh`, `no-mistakes`,
`gh-axi`, `chrome-devtools-axi`, `tasks-axi`, and `quota-axi`. Herdr backend
additionally requires `herdr` + `treehouse`. `acpx` is not a FirstMate common
tool; it is only needed if No Mistakes should run its native `cursor` alias.

Phase B ownership in Dotfiles (both `jesus@home-wsl` and `jesus@office-wsl`):

- **Nix/Home Manager owned:** Pi, Herdr, Treehouse, Node.js, `no-mistakes`,
  `acpx`, and the four required axi CLIs via pinned derivations under
  `nix/pkgs/` (no global npm, no `curl|sh`).
- **Opt-in No Mistakes tool:** `no-mistakes` v1.84.0 remains packaged and
  available for an explicit Captain-requested run. It uses
  [`.no-mistakes.yaml`](../.no-mistakes.yaml) for the Cursor agent policy
  (`agent: [cursor]` via `acpx` + `cursor-agent`) and targeted Test/Lint
  commands. It does not own the default Dotfiles implementation or delivery
  path; repo-native deterministic checks and GitHub CI are the default
  mechanical gates.
- **Trust boundary:** code-executing repository settings are read from the
  trusted default branch. The bootstrap PR uses upstream defaults; later
  branches use the committed mapping without enabling `allow_repo_commands`.
- **Intentionally deferred:** `lavish-axi` (`PRESENTATION_UNAVAILABLE` is
  acceptable). Non-visual work proceeds with plain-text decisions/reports.

Detect-only check with a built result PATH (no HM activation):

```bash
export PATH="$PWD/result/home-path/bin:$PATH"
export FM_HOME="${XDG_STATE_HOME:-$HOME/.local/state}/firstmate"
export FIRSTMATE_SRC="${XDG_DATA_HOME:-$HOME/.local/share}/firstmate-src"
export FM_BACKEND=herdr
FM_BOOTSTRAP_DETECT_ONLY=1 FM_BOOTSTRAP_NETWORK=skip \
  "$FIRSTMATE_SRC/bin/fm-bootstrap.sh"
```

Required `MISSING:` lines for the tools above must be absent.
`PRESENTATION_UNAVAILABLE: lavish-axi` is expected until a later wave.

## Agent skills and reusable developer harness (design aligned 2026-10-10)

**Three distinct layers, not a second agent orchestrator:**

| Layer | Canonical source / consumer | Responsibility |
|---|---|---|
| Personal policy | `config/pkc/AGENTS.md` → Home Manager → `~/.pi/agent/AGENTS.md` and `~/.codex/AGENTS.md` | Short, cross-project guardrails; no repository secrets or large workflow catalog |
| Project skills | `<project>/.agents/skills/<skill-id>/SKILL.md` in that project's Git | Domain-aware procedures, project-specific ADRs, config, tests and acceptance; examples: `jesuserro.com/.agents/skills/content-authority/SKILL.md` |
| Portable skills | Versioned **outside Dotfiles**, installed only when explicitly requested at `~/.agents/skills/<skill-id>/SKILL.md` | Cross-project workflows calling existing tooling; shared Linux filesystem location is a **discovery destination**, not the source of truth |
| Developer operations | Standalone `jesuserro/devxkit` **where a genuine reusable CLI is needed**, otherwise upstream native CLI/MCP | Python tools, diagnostics, validation, project bootstrap and portable skills distribution; not dispatch/watcher/lifecycle |
| Runtime orchestration (opt-in PKC only) | FirstMate with Pi, Herdr, Treehouse and workers | Execution, quotas, session events, worker relaunch, workspace ownership, receipts |

Pi and Cursor currently document native discovery of both `.agents/skills/` and `~/.agents/skills/`. Use the portable Agent Skills folder convention (`SKILL.md` plus optional `scripts/`, `references/`); **test discovery in each pinned harness** before assuming other agents see the same skills. Cursor's user-level skills are not automatically available to remote/cloud workers. Project rules and personal policy do not imply skill installation.

**No new Dotfiles global skill catalog.** [ADR 0003](adr/0003-skills-architecture.md) is superseded; the former `ai/assets/skills/` / Chezmoi-symlink design is historical. Home Manager publishes the personal policy and authorized workstation tools, not a second shared skill registry. Avoid unreviewed copies/symlinks into every agent directory.

DevXKit v1.1.0 is an **independent, opt-in product**, not the active PKC/DIL supervisor. Its packaged `devxkit-*` skills support `devxkit skills install --dry-run`, `devxkit skills install` (default target `~/.agents/skills`) and `devxkit skills export <path>`. Availability is not evidence of installation or native discovery. The [consumer contract](runbooks/devxkit-consumer.md) pins the canonical commit and defines the v1.1.0 installation baseline; future upgrades remain separately authorized gates. Source pin and distribution compatibility are separate from Home Manager.

For the optional issue-to-Draft-PR workflow, reuse the independent distribution's `devxkit-agent-flow` skill. Verify explicit installation and native harness discovery separately; do not copy skills into Dotfiles or treat availability as permission to publish. The [direct workflow](AGENT_WORKFLOW.md) remains usable without DevXKit.

### Candidate transversal skills, not yet provisioned

| Candidate | Delegation/tool boundary | Non-negotiable constraints |
|---|---|---|
| PostgreSQL metadata scan | Skill invokes authorized `psql` / PostgreSQL catalog queries or existing database connector | **Read-only by default**, per-project profiles, no password/schema snapshot baked into shared files, no mutation without scoped approval |
| Obsidian vault read/discovery | Skill selects paths, searches and references using supported local filesystem/tool access | Scope vault and files, do not bulk-export private notes or assume access on another device |
| Ephemeral Docker test environment | Skill invokes project-native Docker/Compose helpers | Explicit project names, isolated ports/volumes, disposable test data, predictable cleanup; no production Docker/DB side effects |
| Playwright browser smoke | Skill invokes Playwright and repo-specific preview/validation scripts | Explicit URL/worktree/HEAD, inspectable artifacts, privacy-safe logs, lifecycle cleanup; no duplicate Playwright framework |

These are **capability specifications to inventory**, not a mandate to implement four new scripts or services. Put generic contracts in a portable skill; keep project-specific commands, database endpoints, schemas, docker compose definitions and acceptance in project skills/configuration. A skill may use DevXKit's CLI if useful, but the absence of DevXKit must not break unrelated FirstMate/Herdr/Pi responsibilities.

### Reproducibility and current bridge status

- Dotfiles builds the workstation on `jesus@home-wsl` and `jesus@office-wsl`; project skills come from each repository; portable user skills are installed from their independently versioned source **as an explicit follow-up**. Merely building a Home Manager profile does not guarantee optional portable skills are present.
- Each device keeps authentication, Pi/Herdr runtime sessions, FirstMate state, Treehouse leases and Inbox receipts local and untracked. Multiple devices can share **configuration**, not automatically share active jobs/sessions; route by device → project → exact `FM_HOME` → treehouse.
- Real 2026-10-09 smoke: Director → Desktop Commander → WSL → `pkc-firstmate-note` successfully saved and announced a note to `FM_HOME=~/.local/state/firstmate/dotfiles` with `can_receive=true`; immediate receipt remained unacknowledged. Distinguish **delivered → consumed → accepted → implemented**. The generic `~/.local/state/firstmate` home gave a **false stale-lock diagnostic** for the separately scoped running primary. See the previous internal review and upstream [FirstMate earlier review](https://github.com/kunchenguid/firstmate/issues/5967).
- Real 2026-10-10 earlier review dogfood: FirstMate launched one Codex worker in a Treehouse worktree, the worker failed closed until Cursor was verifiably open on the exact worktree, and `cursor --status` then proved `dotfiles [WSL: Ubuntu]` with the expected `--folder-uri`. Iterations added `pkc-cursor-worktree` for deterministic exact-path launch/verification and hardened `pkc-firstmate-note --wait-reply` so it filters receipts and waits for a real matching reply instead of treating ACK-only handling as success. Evidence and the local PASS/REJECT checklist live in the previous internal record.
- Native Cursor primary recovery (same day): supervised **manual** Codex→Cursor Auto relaunch into the same Treehouse/branch; single unattended idle note `1791617342-qerN4l` replied `CURSOR_FM_AUTO_WAKE_OK` under the Cursor Auto primary; quota **20%** one-shot native event observed. **NOT PROVEN:** recurrent quota rearm / automatic quota-trigger handoff; captain advisory bands 20%/15%/5% are guidance only, not executable auto policy. Upstream [FirstMate earlier review](https://github.com/kunchenguid/firstmate/issues/5967) / https://github.com/kunchenguid/firstmate/pull/5981 remain open for idle wake. Device config is reproducible; live tasks/credentials stay local-only.
- Desired earlier review behavior **PARTIAL/BLOCKED** (no full-autonomy claim): spontaneous push reply to the ChatGPT Director is unproven; automatic idle Pi wake remains upstream FirstMate-owned (earlier review / an earlier internal review); event→checkpoint→safe relaunch and terminal quota rearm are **NOT IMPLEMENTED** as a native FirstMate contract Dotfiles can pin. Cursor IDE visibility is proven for this job as a fail-closed gate with FirstMate steering, not as a universal automatic-open guarantee. Prefer native FirstMate / Pi / Herdr / Treehouse mechanisms; put gaps upstream, never in a new PKC watcher or DevX orchestrator. Maintain explicit human acceptance before any publication.

See the previous internal review for decisions and acceptance, [continuous improvement](CONTINUOUS_SELF_IMPROVEMENT.md) for dogfood evidence, and [tool ownership](TOOL_OWNERSHIP.md) for the authoritative boundary.

## Personal agent policy (AGENTS.md)

Upstream discovery (verified for Wave 3):

| Harness | Global personal policy location |
|---------|----------------------------------|
| Pi | `~/.pi/agent/AGENTS.md` (also `AGENTS.override.md` / `CLAUDE.md`) |
| Codex | `~/.codex/AGENTS.md` (or `AGENTS.override.md` under `CODEX_HOME`) |
| Cursor | project rules / user rules — no separate global `AGENTS.md` materialization |
| FirstMate | tracked `AGENTS.md` in the pinned checkout — do not fork/copy into Dotfiles |

**One authored source:** `config/pkc/AGENTS.md`. Home Manager materializes it to
`~/.pi/agent/AGENTS.md` and `~/.codex/AGENTS.md` only. For pre-activation smoke,
symlink the same source into those two paths; do not duplicate content.

Worker and primary preferences for opt-in PKC only (direct Codex work bypasses FirstMate dispatch):

- **Primary:** Pi when its provider is healthy. Continuity: preferred clean Pi
  `exit`/stop → verify Pi primary and FirstMate watcher are gone → same
  `FM_HOME` under interactive Cursor Agent (`--trust`, model `auto`). If the
  provider is too exhausted to process `exit`, externally terminate only the
  primary Pi process, re-verify, then launch Cursor. Competing primaries are
  forbidden. Upstream verifies Cursor as a primary but does not automate that
  failover.
- **Routing probe (read-only, observed):** ordinary implementation vs live
  default `crew-dispatch` array — Codex fails runway feasibility (~80s
  `usableRunwaySeconds`); Cursor stays eligible with unmeasurable
  `spendPriority`/runway (`spend_limit`); native `quota-array-dispatch`
  escalates rather than auto-selecting Cursor on unproven feasibility; no
  invented percentage floor.
- **Implementation workers:** Codex while quota/runway is usable, then Cursor
  Auto. Pi remains available as a deliberately selected worker. One authoritative
  worker; no competing restarts.
- **OpenCode / Big Pickle:** installed and FirstMate-adapter-supported, but not
  ready / out of automatic routing until
  the previous internal review proves the native
  FirstMate launch. the previous internal review
  proves isolated Go headless responses for GLM-5.3/Flash with OpenCode and Pi;
  the [runbook](OPENCODE.md) keeps native credential binding, FirstMate
  acceptance and effective routing gated. Zen auth alone is insufficient.
- **Mechanical validation:** repo-native deterministic tools (pytest,
  formatters, linters, focused Make targets) and GitHub CI by default; No
  Mistakes only when explicitly requested, never implicitly.
- **Dispatch:** upstream FirstMate `config/crew-dispatch.json` + `quota-axi` /
  `quota-array-dispatch` only. Versioned shape example (not live FM_HOME
  config): [examples/crew-dispatch.example.json](examples/crew-dispatch.example.json).
  Concise role wording: [`config/pkc/AGENTS.md`](../config/pkc/AGENTS.md).
  Friction budget / GitHub wave discipline / upstream-first:
  [CONTINUOUS_SELF_IMPROVEMENT.md](CONTINUOUS_SELF_IMPROVEMENT.md).

Canonical narrative: [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) §2.

## Ownership updates

See [TOOL_OWNERSHIP.md](TOOL_OWNERSHIP.md). Pi, Herdr, Treehouse, `no-mistakes`,
and required axi CLIs are Home Manager / flake-owned. FirstMate remains an
external reconcile target owned by `config/firstmate-pin` +
`scripts/reconcile-firstmate.sh`.


Manual workstation maintenance (earlier review): make maintenance-run inspects the
FirstMate pin, checkout SHA and upstream. It does not replace a running
primary or bypass Pi/Herdr compatibility validation; see
[MANUAL_MAINTENANCE.md](MANUAL_MAINTENANCE.md).
