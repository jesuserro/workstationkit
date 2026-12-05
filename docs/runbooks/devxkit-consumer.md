# DevXKit consumer contract

[DevXKit](https://github.com/jesuserro/devxkit) is an independent Apache-2.0 product for portable
delivery, context, agent observability, GitNexus operations and reusable skills. WorkstationKit
installs and configures it locally; it owns no second portable implementation and no
orchestration protocol. Do not edit the upstream checkout from this repository.

## Single pin and minimum version

- The only executable pin authority is `scripts/lib/devxkit_delegator.sh`
  (`DEVXKIT_CUTOVER_COMMIT`, minimum `DEVXKIT_CUTOVER_VERSION`). Tests read the pin from the
  helper; there is no second pin file or installer.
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

The active baseline is DevXKit **v1.1.0** at release commit
`d46edb087a25cc73ced3ac9755b860274c4a6239` (tag `v1.1.0`, linear descendant of v1.0.1).
The previous v1.0.1 baseline (`da65ccd6128baaa08f919898e77c8819141f2515`) and the
v0.9.15 launch baseline remain historical rollout context, not accepted executable minimums.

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

## Native implementation placement on personal WSK profiles

The personal launch workflow uses the operator's installed DevXKit 1.19
`herdr native-launch` and `herdr native-observe` commands against the
registered WSL Core and the existing native Windows Herdr App Capacity space.
For launch, verification and fallback authority, follow the
[personal WSK implementation contract](../AGENT_WORKFLOW.md#personal-wsk-implementation-launch).
