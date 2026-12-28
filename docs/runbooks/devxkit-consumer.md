# DevXKit consumer contract

[DevXKit](https://github.com/jesuserro/devxkit) is an independent Apache-2.0 product for portable
delivery, context, agent observability, GitNexus operations and reusable skills. WorkstationKit
installs and configures it locally; it owns no second portable implementation and no
orchestration protocol. Do not edit the upstream checkout from this repository.

## Single pin and minimum version

- The only executable pin authority is `scripts/lib/devxkit_delegator.sh`. It holds two
  distinct values; tests read them from the helper and there is no second pin file or installer:
  - **Recommended install pin** (`DEVXKIT_CUTOVER_COMMIT`): the exact commit the delegator prints
    for the single `uv tool` owner. It is advice for (re)installation, never enforced.
  - **Minimum accepted version** (`DEVXKIT_CUTOVER_VERSION`): the compatibility floor the gate
    enforces for the basic wrappers. Updating the recommended pin does not raise it.
- The gate requires `devxkit --version` to print `devxkit MAJOR.MINOR.PATCH` with a stable
  version at or above the minimum. Missing, older, malformed, pre-release or failing responses
  are refused (exit 3 for agent wrappers, 1 for the GitNexus diagnostics); after delegation,
  argv, output and exit codes belong to DevXKit.
- The installation owner is the user-level `uv tool` environment. Install or upgrade only under
  operator authority, from the exact reviewed revision printed by the delegator:

  ```sh
  uv tool install --force "devxkit @ git+https://github.com/jesuserro/devxkit.git@<pinned-commit>"
  devxkit --version
  devxkit skills install --dry-run
  ```

  A later upgrade updates the pin and its tests together, is validated in isolation, then
  switches the same `uv tool` owner. Apply `devxkit skills install` only after a conflict-free
  preview.

| Value | Current | Meaning |
| --- | --- | --- |
| Recommended install pin | `c0272e86d11e2d7020176f566c29ec53ded5f9c5` | DevXKit PR #106 merge commit for v1.22.15. [Main sentinel run 52130743740](https://github.com/jesuserro/devxkit/actions/runs/52130743740) passed. |
| Minimum accepted version | `1.1.0` | Legacy compatibility floor for `agent-status`/`agent-tail` and the GitNexus diagnostics; other machines are not required to go above it. |

The v1.1.0 release commit `d46edb087a25cc73ced3ac9755b860274c4a6239` (tag `v1.1.0`) was the
previous install pin and still defines the minimum. The v1.0.1 baseline
(`da65ccd6128baaa08f919898e77c8819141f2515`) and the v0.9.15 launch baseline remain historical
rollout context, not accepted executable minimums.

## Active surfaces

- Home Manager publishes thin `agent-status`/`agent-tail` wrappers and the GitNexus diagnostic
  scripts; all source the same delegator and refuse below the minimum (no legacy fallback).
  `DEVXKIT_DOTFILES_ROOT` and `DEVX_DOTFILES_ROOT` are unset before exec so a compatibility
  override cannot point DevXKit back at these wrappers.
- The home profile alone publishes `config/devxkit/repos.toml` to `~/.config/devxkit/repos.toml`
  with `force = false`: an existing local file wins and activation fails closed instead of
  overwriting it. The office profile publishes no inventory. Private or professional
  repositories belong only in the machine-local file.
- The inventory self entry is `workstationkit` at `~/workstationkit`. DevXKit's own variable
  names (`DEVXKIT_REPOS_FILE`, `DEVXKIT_DOTFILES_ROOT`, `DEVXKIT_WORKSPACE_DOGFOOD`) are upstream
  public contract; canonical values win over legacy aliases without merging authorities.
  `DOTFILES_ROOT` remains an external compatibility input (see `docs/WORKSTATION_CUTOVER.md`).
- WorkstationKit owns no portable skill catalog; Home Manager publishes personal policy only.

## Read-only diagnosis

```sh
devxkit catalog text
devxkit agent status
devxkit gitnexus status --all
devxkit gitnexus refresh --all --dry-run
make agent-runtime-health
```

A stale GitNexus index is not permission to refresh it: refresh is an explicit human action.

## Public inventory

`config/devxkit/repos.toml` declares exactly four public repositories, each on `main` with
upstream `refs/remotes/origin/main`: `workstationkit` (`~/workstationkit`), `devxkit`
(`~/devxkit`), `obsigen` (`~/proyectos/obsigen`) and `sacra73` (`~/proyectos/sacra73`).
`tests/python/test_devxkit_consumer_inventory.py` pins that exact set. Because Home Manager
never overwrites an existing local file, a machine that already has one adds new public entries
by hand (or the operator moves it aside before a reviewed activation); never commit private
paths to make the two match.

### Private local inventory

Keep a complete user-owned TOML file outside Git and the Home Manager
target. Start from the public template and add local entries there. Keep
the file private and review public updates separately. DevXKit selects one
inventory, with `--inventory` taking precedence over `DEVXKIT_REPOS_FILE`
and the default `~/.config/devxkit/repos.toml`.

```bash
devxkit gitnexus status --all --inventory "$HOME/.config/devxkit/private.toml"
DEVXKIT_REPOS_FILE="$HOME/.config/devxkit/private.toml" devxkit gitnexus status --all
```

Use either form to check the selected inventory after activation. Keep
private paths and status output local. See [client checks and CLI fallback](../GITNEXUS_OPERATIONAL_POLICY.md#code-intelligence-by-client).

## Authorized GitNexus refresh after a canonical main sync

Operator procedure, run only with explicit human authorization for the named repositories:

1. Fast-forward the canonical primary checkout to the merged `origin/main` (clean, on `main`,
   HEAD equal to the local `refs/remotes/origin/main`). Do not fetch or switch on its behalf.
2. Preview: `devxkit gitnexus refresh --repo <name> --dry-run` (repeat `--repo` as needed).
3. Only after reviewing the preview: `devxkit gitnexus refresh --repo <name>`. Accept the
   result only when DevXKit reports `REFRESHED` (or already fresh) for the exact main commit;
   any refusal or failure stays a failure.

No watcher, timer, hook or agent refreshes indexes without that approval. A linked worktree
uses the canonical index only as baseline context after verifying the shared Git common
directory and matching the full indexed commit to the assigned base. A
temporary `--inventory <file>` may scope a one-off refresh without touching the local inventory.

## DevXKit workflows

Run `devxkit skills list` to discover available procedures and
`devxkit skills show devxkit-gitnexus-recovery` for MCP diagnostics.
Check the current client separately for loaded skills and tools.

Follow the [DevXKit v1.22.15 skills](https://github.com/jesuserro/devxkit/tree/v1.22.15)
for local Playwright selection (exact `command_prefix` and `import_path` for CJS or ESM),
linked worktree GitNexus checks and the native HEC exact receipt wait with a durable
checkpoint and scheduled fallback.

## Event receipts

To wait for a processed ready/blocked receipt instead of polling by hand, use DevXKit's bounded
ledger (`devxkit event status`, `devxkit event wait-receipt`). Flags, sentinel checks and
semantics are owned and documented by DevXKit; see `devxkit event --help`.

## Native implementation placement on personal WSK profiles

The personal launch workflow uses the operator's installed DevXKit 1.19
`herdr native-launch` and `herdr native-observe` commands against the
registered WSL Core and the existing native Windows Herdr App Capacity space.
For launch, verification and fallback authority, follow the
[personal WSK implementation contract](../AGENT_WORKFLOW.md#personal-wsk-implementation-launch).
