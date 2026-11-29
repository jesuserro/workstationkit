# Install the PKC workstation

## Supported model

The v1 workstation is a locked Nix flake with Home Manager profiles for `jesus@home-wsl` and `jesus@office-wsl`. A future mini-PC should add another thin host module to this same flake; no physical mini-PC installation has been claimed or tested.

## Bootstrap

1. Clone the repository.
2. Install Nix with flakes enabled.
3. Preview and install the minimal host prerequisites:

   ```bash
   make bootstrap-os DRY_RUN=1
   make bootstrap-os
   ```

4. Put the existing Age private identity at:

   ```text
   ~/.config/sops/age/keys.txt
   ```

   Keep it local and untracked. The encrypted secrets input is also local
   (`~/.config/workstation/secrets.sops.yaml`, never in Git); see
   [SECRETS_EXAMPLES.md](SECRETS_EXAMPLES.md). Builds need neither; activation
   fails closed without them.

5. Evaluate both supported profiles and build their activation packages without changing the live home:

   ```bash
   nix flake check --no-build
   make workstation-check
   ```

6. Build the intended profile:

   ```bash
   # HOME only: first provision the private selector in docs/NIX_HOME_MANAGER.md.
   make home-build NIX_HOME_PROFILE=jesus@home-wsl
   # or: jesus@office-wsl
   ```

   The selected HOME build is impure only for that explicit private selector.
   The office route and the two-profile validation in step 5 stay pure.

7. Inspect `./result/activate`, then run it only when the human is ready to mutate the live home.

8. Start a new login shell and validate:

   ```bash
   make secrets-check
   make ai-mcp-governance
   github-identity-check --offline --warn-only
   ```

## GitHub HTTPS credentials

The managed Git config clears inherited helpers for `https://github.com` and
scopes `!gh auth git-credential` to that host. It reuses GitHub CLI's native
mutable authentication store; Home Manager does not copy, print or create
credentials. This supports
HTTPS repository origins even when `gh config get git_protocol -h github.com`
is set to `ssh`; that preference only controls URLs selected by GitHub CLI.

Before activation, diagnose without changing auth or Git config:

```bash
gh config get git_protocol -h github.com
git config --show-origin --get-all credential.https://github.com.helper
```

If the declarative profile is intentionally not being activated, an operator
who has already authenticated GitHub CLI may explicitly run
`gh auth setup-git --hostname github.com`. That command changes Git config and
is not part of build or validation gates.

## Boundaries

Home Manager does not install Nix, configure WSL or Windows, install Docker Desktop, manage Azure CLI host repositories, or activate itself automatically. Those remain explicit host or human steps. Mutable authentication and agent state remains under local runtime directories and is never copied into the repository.

For Docker, complete the per-device and per-distro WSL integration human
gate, then run `make docker-wsl-doctor` in each
intended distro. Building a profile does not configure Windows integration.
