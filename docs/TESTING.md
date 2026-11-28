# Testing

Enter the locked development environment before running repository checks:

```bash
nix develop
```

## Canonical layers

| Layer | Command | What it proves |
|---|---|---|
| PKC contracts | `make test-pkc` | Deterministic ownership, lock, profile, packaging, and absence invariants |
| Retained shell behavior | `make test-bats-ci` | Shell, WSL, Windows, MCP, GitNexus, and hook semantics that still exist |
| Changed-file validation | `make agent-validate-changed` | Relevant lint, tests, governance, and local secret scan for the diff |
| MCP governance | `make ai-mcp-governance` | Manifest and generated static client configs agree |
| Flake evaluation | `nix flake check --no-build` | Locked configuration evaluates |
| Reproducibility build | `make workstation-check` | Home and office activation packages build without activation |
| Full CI subset | `make test-ci` | The validation suite used by pull requests |

Use pytest for deterministic file and process contracts. Keep Bats for behavior that genuinely depends on shell, WSL, PowerShell, or command execution. A removed surface should lose its dedicated tests rather than retain a compatibility harness.

No validation command may run `home-manager switch` or `./result/activate`.

For a focused audit of every tracked shell surface, run `make shell-audit-check`.

## Avoiding repeated validation (v1.0.60)

Use one locked devShell and run heavy gates sequentially:

```bash
nix develop --command bash -euc '
  make agent-validate-changed
  make workstation-check pkc-acpx-check
  make test-pkc
'
```

`workstation-check` is the same evaluation + both-profile build gate used in
CI; `pkc-acpx-check` retains the separately required package-membership check.
Do not overlap the broad pytest suite with profile builds: an earlier run
recorded an existing 10-second compinit timeout during concurrent work.
`make test-ci` shares the canonical `quality-check` target; individual lint
gates and the separate Actions governance/CI step names remain unchanged.

`make agent-validate` delegates mandatory documentation and MCP governance to
`agent-validate-changed.sh --full`. This mode strengthens the changed-file
gate: docs and governance run even on a clean tree, exactly once when the diff
also selects them. Relevant MCP runtime Bats, secret scanning and all other
changed-file gates remain. Normal `make agent-validate-changed` keeps its
path-scoped behavior. `agent-validate-audit` retains quality + security checks.
