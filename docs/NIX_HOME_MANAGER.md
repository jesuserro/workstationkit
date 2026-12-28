# Nix and Home Manager

`flake.nix` is the workstation entry point and `flake.lock` is the shared reproducibility boundary. Both supported profiles use the same inputs, package set, user modules, and lock file.

The PKC packages and their special pin policy are documented in [PKC_TOOLCHAIN.md](PKC_TOOLCHAIN.md). In particular, `nixpkgs-pi` is a narrow, manually reviewed input; routine automation updates only `nixpkgs`, `home-manager`, and `nixpkgs-unstable`.

## Layout

- `nix/modules/base.nix`: common user-space packages plus Bash, Vim, GitHub CLI, and Home Manager.
- `nix/modules/shell.nix`: interactive Zsh behavior.
- `nix/modules/pkc.nix`: PKC tools supplied by the locked flake.
- `nix/modules/memex.nix`: Memex CLI + conservative `~/.memex/config.toml` (daemon off; see the previous internal record).
- `nix/modules/workstation.nix`: Git and AI configuration, prompts, commands, launchers, and supported PKC personal-policy materialization.
- `nix/modules/secrets.nix`: sops-nix declarations and the local Age identity path.
- `nix/hosts/home-wsl.nix`, `office-wsl.nix`: thin profile-specific composition.

## Non-destructive checks

```bash
nix flake check --no-build
make workstation-check
```

`make workstation-check` performs the supported pure two-profile proof. Its
home-wsl artifact intentionally retains the public hostname placeholder and is
not an activation candidate. Neither command activates Home Manager.

## Agent CLI ownership and status

Codex and OpenCode are installed exactly once by Home Manager from the locked
`nixpkgs-unstable` package set (`pkgsLatest`). uv, Ruff, and ty are installed
exactly once from the official Astral release binaries pinned with SHA-256 in
`nix/pkgs/astral-binaries.nix`, which is the version source of truth. Both the
home and office profiles consume the same owners. Cursor Agent is deliberately not a Nix
package: its existing external installation at `~/.local/bin/cursor-agent`
remains the single owner because it is not available in the locked unstable
package set. Home Manager publishes the opt-in `wsk-cursor-agent` launcher.
Follow the [Cursor identity drill](runbooks/herdr-native-agents.md#cursor-launch-identity-drill)
before using Cursor for assignments.

### Projects that pin an exact older uv

A project may pin uv exactly (for example `[tool.uv] required-version =
"==0.13.13"` plus the same version in its hosted workflow). After a global uv
bump, a bare `uv` in that project fails with `Required uv version ... does not
match`. Do not edit the project and do not add a multi-version router. Scope the
old version to the one command with uv's native mechanism:

```bash
uvx --from 'uv==0.13.13' uv lock --check
uvx --from 'uv==0.13.13' uv run --locked <command>
```

`uvx` fetches that exact uv from PyPI into the uv cache; it does not change the
global profile. If you need an offline or Nix-pinned fallback, put the previous
Home Manager generation's `home-path/bin` in front of `PATH` for that whole
command only (`PATH="<old-generation>/home-path/bin:$PATH" uv …`). Before
activating a uv bump, run a read-only `uv lock --check` in each project that
pins uv exactly, and tell the maintainer which ones the bump breaks.

The status inventory invokes CLI version commands. Until Cursor foreground
identity is verified by the drill, use `wsk-cursor-agent --check` for Cursor
preflight and defer the combined agent status inventory.

```bash
make agents-status
make nix-drift
```

The command runs only each CLI's informational `--version` flag and reports its
effective executable path and observed owner. As optional manual Desktop Commander (DC) checks, run `make agents-status` in this repository or invoke
only the equivalent informational commands:

```bash
codex --version
wsk-cursor-agent --check
opencode --version
```

Do not invoke a bare `codex`, `cursor-agent`, or `opencode` command because that
starts an agent.

This visibility command does not change FirstMate primary routing. Pi remains
preferred and Cursor Agent remains the documented recovery primary. Go
GLM-5.3/Flash headless connectivity passed with OpenCode and Pi in
the previous internal review; Home Manager publishes
the optional `pkc-opencode-go-smoke` check. Native FirstMate launch acceptance
still gates live Go routing ([runbook](OPENCODE.md)); Big Pickle remains
unaccepted under the previous internal review.

## Activation

For the first HOME activation, create the single private selector outside Git.
Input is hidden, and validation reports only a fixed verdict:

```bash
umask 077
install -d -m 700 ~/.config/workstation
read -rsp 'Authorized HOME tunnel hostname: ' home_mcp_host; echo
printf '%s\n' "$home_mcp_host" > ~/.config/workstation/home-mcp-tunnel-hostname
unset home_mcp_host
chmod 600 ~/.config/workstation/home-mcp-tunnel-hostname
python3 scripts/home_mcp_host_selector.py --check
```

Then build the selected profile:

```bash
make home-build NIX_HOME_PROFILE=jesus@home-wsl
./result/activate
```

For home-wsl, `home-build` validates the private selector and passes it only to
impure HOME evaluation; the value is never printed or committed. office-wsl
uses the ordinary pure build path. `home-build-all`, `workstation-check`, and CI
remain pure. The final command mutates the live home. Automation may build and
inspect it, but only a human should activate it.

## Secrets and mutable state

sops-nix decrypts the declared MCP secrets using `~/.config/sops/age/keys.txt`. MCP launchers read the resulting private files at execution time. Authentication stores, caches, agent sessions, Treehouse leases, FirstMate state, and tool runtime state stay local; Home Manager does not seed or overwrite them.

## Adding a profile

Create a thin module under `nix/hosts/`, compose the shared modules, add it to `homeConfigurations`, and prove its activation package. Mini-PC readiness means this model exists; it does not imply that a physical mini-PC has been tested.
