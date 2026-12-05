# Updating the workstation

There is intentionally no broad `make update` command. Nix/Home Manager owns
declarative user-space versions; external exceptions retain their explicit
[tool ownership](TOOL_OWNERSHIP.md). The dated
earlier review governance matrix records
declaration/runtime evidence, rollback, detector coverage and quota/fallback gates.

## User-space updates

Change an input or package declaration, review the `flake.lock` change, then validate both profiles:

```bash
nix flake update <input>
nix flake check --no-build
make workstation-check
make test-pkc
```

Do not activate during automated validation. Activation remains a separate human decision after inspecting the build.

## Bot-created Nix proposals (automatic CI)

Tuesday/Friday `update-flake-lock.yml` advances only `nixpkgs`, `home-manager`
and `nixpkgs-unstable`. Its `chore/update-flake-lock` PR owns only `flake.lock`.
Pi, Herdr and Treehouse pins remain frozen; Treehouse has a separate manual updater.

Daily at 07:00 UTC (or via `workflow_dispatch` on main),
`update-astral-pins.yml` uses the existing `scripts/update_astral_pins.py --write`
against official `astral-sh/{ruff,ty,uv}` GitHub latest stable releases and
asset SHA-256 digests. Its single reusable `chore/update-astral-pins` PR owns
only `nix/pkgs/astral-binaries.nix`; exact versions and SRI hashes appear in
that diff. Drafts, prereleases, invalid/missing digests, downgrades and changed
digests for an already pinned version fail closed. Identical releases are a
NOOP: no new commit or CI dispatch. The proposal branch is deleted after merge
on a subsequent updater run. These workflows never activate Home Manager.
Routine lock PRs remain human-review-only. Eligible Astral `ruff`/`uv`
patch-only PRs may merge through the exact-SHA policy in
[ASTRAL_AUTOMERGE.md](ASTRAL_AUTOMERGE.md); all other proposals HOLD.

Both updaters evaluate with `make nix-check`. The Astral updater records BEFORE
and AFTER requested derivation closures for both Home Manager profiles in its
`astral-requested-closures` artifact and fails if either snapshot is incomplete.
This instantiates derivations without building them; successful evaluation does
not prove a build. Full `test.yml` CI builds both candidate profiles and reports
runtime closure membership on the proposal branch, without activation.

GitHub places PR runs created by the default `GITHUB_TOKEN` in an
approval-required state. The updaters therefore fail closed unless the installed
maintenance GitHub App credentials are present, and pass that installation token
only to `create-pull-request`. This produces ordinary read-only `pull_request`
CI without weakening `test.yml` permissions. See
[maintenance reliability](MAINTENANCE_RELIABILITY.md) for the minimal owner setup
and required-check audit. A manual dispatch is useful diagnosis but is not a
substitute for protected PR checks and cannot authorize auto-merge.

## Version inventory

Use the inventory commands when deciding what needs review. They are read-only
reports, not update mechanisms:

```bash
make versions                         # Linux/WSL tool inventory; Windows section when available
make versions VERSIONS_ARGS=--json    # machine-readable form
make versions-outdated                # APT/WinGet candidates + FirstMate upstream SHA; Nix manual review
make versions-diff                    # compare current inventory with the latest explicit snapshot
make versions-snapshot                # opt-in snapshot under XDG_STATE_HOME
make diagnose-windows-gh              # read-only Windows gh.exe PATH shadow (earlier review)
make nix-drift                         # active CLI versions vs exact origin/main Git lock
```

`make versions-outdated` has a deliberately narrow scope. It reports candidates
from `apt list --upgradable` and, under WSL when PowerShell/WinGet are present,
`winget upgrade`. It also compares the FirstMate checkout/pin with one bounded
`git ls-remote` of upstream main; a new SHA is manual-review, not compatibility
acceptance. It never runs `apt update`, `apt upgrade`, `winget upgrade
<package>`, Home Manager activation, or host cleanup.

Nix/Home Manager entries are pinned/manual-review. Absence from
`make versions-outdated` does not mean Nix packages or flake inputs are current
upstream; review them through `flake.lock` changes, `nix flake check`, and
`make workstation-check`.

Snapshots are explicit. Ordinary `make versions` and `make versions-diff` do
not write state. `make versions-snapshot` writes JSON outside the repository at
`${XDG_STATE_HOME:-~/.local/state}/dotfiles/versions-inventory/` using atomic
replace, so the repo stays clean.

PATH conflict reporting compares executable identity, not just command names.
Repeated directories, symlinks, and hardlinks to the same executable are
suppressed; genuinely distinct targets remain listed in PATH priority order
with their canonical paths and a `safe-overlap` / `dangerous-shadow` /
`review` classification (earlier review). The check remains read-only and runs no extra
version probes. Legitimate Nix + APT parallels (for example WSL `gh`) stay
visible; they are not Windows version shadowing and must not be auto-removed.
Cursor agent session PATH prepends that mask Home Manager `node`/`rg` are
classified as `dangerous-shadow`/`session-injected` without deleting agent
binaries. Windows `gh.exe` multi-install shadowing is classified separately by
`make diagnose-windows-gh` / the `windows_gh_shadow` inventory field — see
[docs/runbooks/windows-gh-shadow.md](runbooks/windows-gh-shadow.md)
and the previous internal record.

## Windows tunnel runtime prerequisites

The operator provisions native PowerShell 7, Node.js LTS with its bundled npm,
and ripgrep for HOME Desktop Commander Windows. The existing WinGet stage in
`make maintenance-run` covers the installed WinGet packages. Use
`make versions` and the maintenance report to review the registered PowerShell
package and the Windows command versions observed from inventory. npm follows
Node.js as a bundled runtime. Inventory PATH can differ from Task Scheduler's
PATH, so verify the staged tunnel separately before an operator restart.
Follow the [Windows tunnel runbook](runbooks/home-mcp-tunnel-windows.md) when
an upgrade moves the executable used by the task, such as a new MSIX path.

## PowerShell MSI/MSIX hold

A PowerShell 7.6 MSI install is pinned: the WinGet candidate 7.7+ is MSIX-only, so
`winget upgrade --id Microsoft.PowerShell --exact` is not attempted and the updater reports
`HOLD/SKIPPED` (reason `pinned-msi-76-msix-migration-hold`) instead of updating. Migrating to the
MSIX package is an optional manual vendor step
(<https://learn.microsoft.com/powershell/scripting/install/install-powershell-on-windows>); watch the
release-notes stream for the supported path.

`make nix-drift` is also read-only. It resolves committed `origin/main` (not a
dirty worktree), evaluates `ty`, `uv`, `ruff`, `codex`, and `opencode` from its
exact `nixpkgs-unstable` revision, and labels differences from the executable
on PATH. It uses `/nix/var/nix/profiles/default/bin/nix` when Nix is absent
from a Desktop Commander PATH. It does not claim which lock produced the
active Home Manager generation because that provenance is not recorded.

## Explicit external updates

```bash
make update-windows                 # Windows/WinGet host boundary
make excalidraw-status              # Docker-hosted Excalidraw
make excalidraw-update
```

After every Docker Desktop upgrade, run `make docker-wsl-doctor` and
`zsh -lic exit` inside each intended distro. A verified Windows application
version does not prove the daemon or WSL integration is healthy. See the
Docker WSL regression check and maintenance evidence
for human remediation, completion ownership and safe Pandoc MSI 1603 diagnosis.

GitNexus has its own pinned/runtime policy; inspect it with `make gitnexus-status`. Never refresh a stale index automatically.

## Not an update mechanism

Local package managers, ad-hoc curl installers, and global language tool managers must not duplicate tools already declared by Nix. Host bootstrap scripts may install only the documented host exceptions.

## Mantenimiento manual integral

El comando **make maintenance-run** ejecuta APT, sincroniza Nix/Home Manager
con el lock exacto ya aprobado en Git main tras validarlo, y ejecuta
WinGet/WSL, únicamente cuando lo invoca el usuario. Nunca actualiza el lock.
No hay cron ni tarea programada a las 05:00. Antes de actualizar, usa
**make maintenance-dry-run**, **make maintenance-status** y el reimpreso de solo
lectura **make maintenance-report**. Véase
[Manual maintenance](MANUAL_MAINTENANCE.md) para detalles y registros.

FirstMate es un checkout externo con pin SHA. Se informa del upstream, pero
no se sustituye automáticamente mientras no haya pruebas de compatibilidad.
