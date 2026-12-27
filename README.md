# WorkstationKit

Declarative, agent-first workstation configuration using Nix flakes, Home
Manager and SOPS/Age. The locked flake defines `jesus@home-wsl` and
`jesus@office-wsl`; WSL on **x86_64-linux** is the tested target. These are real
personal profiles to inspect and adapt, not a claim of support for every host.

Home Manager owns user tools, shell/Git configuration, agent and MCP clients,
prompts and launchers. Nix installation, Windows/WinGet, Docker Desktop, Azure
CLI and GitNexus installation remain explicit host boundaries. Native auth,
Age identities, encrypted inputs and runtime state stay outside Git.

[DevXKit](https://github.com/jesuserro/devxkit) supplies independent portable
agent operations. WorkstationKit configures the workstation; it adds no agent
orchestrator. Retained FirstMate/Herdr/Treehouse compatibility is frozen and
optional. Read [ownership](docs/TOOL_OWNERSHIP.md) and the
[consumer contract](docs/runbooks/devxkit-consumer.md).

## Start here

Clone to `~/workstationkit`, then read [installation](docs/INSTALL.md) and
[profiles](docs/PROFILES.md) before running host changes. Nix must already be
installed. For ordinary PRs, follow the [contributor policy](CONTRIBUTING.md).
For broader local validation without credentials or activation, you can run:

```bash
nix develop --command make test-ci ai-mcp-governance
make workstation-check
```

For local use, provision your encrypted input and Age identity as described in
[secrets](docs/SECRETS_EXAMPLES.md). No production encrypted file or real recipient
list ships here. Review a selected profile with
`make home-build NIX_HOME_PROFILE=jesus@home-wsl` after provisioning the private
HOME selector described in [Nix/Home Manager](docs/NIX_HOME_MANAGER.md); inspect
`./result/activate` before any separately authorized activation. Pure validation
and CI use `make workstation-check` and never consume the private selector.

## Working with agents

Start with [AGENTS.md](AGENTS.md), [CONTRIBUTING.md](CONTRIBUTING.md), the
[agent workflow](docs/AGENT_WORKFLOW.md) and [documentation index](docs/README.md).
Use isolated worktrees, deterministic checks and one authoritative writer.
Publishing and activation remain human decisions. Do not copy credentials or
private transcripts into issues, prompts or fixtures.

`WORKSTATIONKIT_ROOT` is the canonical checkout override. Essential legacy
`DOTFILES_*` inputs and local-state locations remain for existing consumers;
the [cutover checklist](docs/WORKSTATION_CUTOVER.md) defines their authority.
The [profile assumptions](docs/PROFILES.md) cover username, Windows/vault paths
and the home tunnel hostname. Adapt them before use on another machine.

## License and security

Original material: [Apache-2.0](LICENSE), with [NOTICE](NOTICE) and
[dependency provenance](docs/DEPENDENCIES.md). External tools retain their own
licenses, including proprietary agent CLIs. See [SECURITY.md](SECURITY.md) for
private reporting guidance. See [GitHub Releases](https://github.com/jesuserro/workstationkit/releases/latest)
for the latest release. [v1.0.85](releases/v1.0.85.md) remains the initial public
release, and no earlier public tags are implied.
