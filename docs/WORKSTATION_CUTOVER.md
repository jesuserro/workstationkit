# Workstation cutover: `~/dotfiles` → `~/workstationkit`

WorkstationKit's canonical checkout is `~/workstationkit` (override: `WORKSTATIONKIT_ROOT`).
Until the human cutover below is complete, the same checkout keeps working at its previous
`~/dotfiles` location: every launcher, shell hook and Make target resolves the root in this
order and nothing else decides it:

1. `WORKSTATIONKIT_ROOT` (canonical; wins),
2. legacy `DOTFILES_ROOT`, `DOTFILES_DIR`, `DOTFILES_SOURCE` (documented compatibility inputs for
   existing external consumers),
3. `~/workstationkit` when it exists,
4. the pre-cutover `~/dotfiles`.

Scripts that live in the checkout derive their root from their own location. "dotfiles" remains
the ordinary technical term (and the name of existing external identifiers); only the product
identity and the default checkout moved. Nothing below is automated: each step is a human action.

## 0. Read-only inventory (no changes)

- [ ] Legacy home symlinks that point into the old checkout (list with
      `find ~ -maxdepth 1 -lname '*dotfiles*'`); decide per link: re-point, or retire.
- [ ] Current Home Manager generation (`home-manager generations | head -3`); keep it for rollback.
- [ ] Local encrypted input present and structurally valid: `make secrets-check-input`
      (`docs/SECRETS_EXAMPLES.md`). The Age identity stays where it is.
- [ ] GitNexus: registered alias and path for this repository (`gitnexus status`); note the
      indexed commit. Index registration and refresh are separate human gates.
- [ ] Managed MCP clients (Codex, Cursor, OpenCode) reference generated absolute paths; the
      generated files in `config/home/` already name `~/workstationkit`.
- [ ] Native authentication stores (`gh`, `claude`, `codex`, `neon`, `vercel`, Docker, Azure) are
      runtime-owned and untouched by the move; no step copies or rewrites them.
- [ ] External consumers of `DOTFILES_*` variables or of the old path (DevXKit inventory, website
      tooling, FirstMate project state, Windows shortcuts/Task Scheduler): list them; each owner
      updates its own side. Do not edit another repository from here.

## 1. Move the checkout (human)

Keep the previous private checkout intact. After the Director has published and
verified the reviewed public root, clone that root to `~/workstationkit` and
compare its tree/manifest before changing path pointers. Do not rename the
private checkout into the public path or change its visibility/remotes.

Resolve any occupied destination and each legacy symlink individually. An optional
`~/dotfiles` compatibility alias requires a separate operator decision; never
overwrite or delete the original checkout to create it.

## 2. Build, compare, activate (human)

```bash
cd ~/workstationkit
make workstation-check                   # evaluates and builds both profiles; no activation
make home-build NIX_HOME_PROFILE=jesus@<profile>
# inspect ./result/activate (the secrets preflight runs before any write)
./result/activate                        # only a human, only when ready
```

Before selecting `jesus@home-wsl`, provision and validate the private 0600 HOME
tunnel selector as documented in `docs/NIX_HOME_MANAGER.md`. The selected HOME
build consumes it without printing it; office and `workstation-check` stay pure.

## 3. Re-point what lives outside Home Manager

- [ ] Legacy symlinks from step 0 → targets under `~/workstationkit` (or retire them).
- [ ] Retire any local `wsl2tolan` symlink separately. The unreferenced legacy
      PowerShell snippet is omitted from the public tree because attribution and
      licensing were unverified. Do not repoint that link into the new checkout.
      Keep the old private checkout and existing link untouched until the operator
      explicitly retires them; review Windows networking needs with native WSL /
      Windows tooling before choosing any replacement.
- [ ] GitNexus: register the new path/alias with the human-only commands in
      `docs/GITNEXUS_OPERATIONAL_POLICY.md`; do not auto-refresh.
- [ ] DevXKit: the tracked home inventory names the entry `workstationkit` at
      `~/workstationkit`. An existing local `~/.config/devxkit/repos.toml` wins and is never
      overwritten: update its self entry by hand, then run `devxkit gitnexus status --all`.
- [ ] External consumers: hand each owner the canonical root/path, retained environment names and required local inventory changes.

## 4. Verify

- [ ] New shell: `echo "$WORKSTATIONKIT_ROOT"` is `~/workstationkit`; `DOTFILES_DIR` equals it.
- [ ] `github-identity-check --offline --warn-only`, `make ai-mcp-drift`, `make secrets-check-ci`.
- [ ] Each generated MCP server starts from a client session (launcher `--help` where available).
- [ ] Native auth still works (`gh auth status`, agent CLIs) with no re-login.

## Rollback

Activation rollback uses the previous Home Manager generation. Restore saved local
path pointers and recheck native tool health. Keep the original checkout until both
home and office pass their separately authorized cutovers. Do not move or rewrite
secret identities, encrypted input or native auth stores as part of path rollback.
