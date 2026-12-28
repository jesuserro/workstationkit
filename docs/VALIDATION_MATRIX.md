# Validation matrix

Use the focused checks for the changed surfaces before an ordinary PR. The
broader column lists available suites. The
[contributor policy](../CONTRIBUTING.md) and applicable acceptance procedures
define when additional evidence is required.

| Changed area | Focused evidence | Broader gate |
|---|---|---|
| `flake.nix`, `flake.lock`, `nix/**` | `nix flake check --no-build` | `make workstation-check` |
| Python source in the scoped typing baseline | `nix develop --command make typecheck-python` (ty + pyright) | `make test-ci` |
| Astral official release pins | `python3 -m pytest tests/python/test_astral_binary_source.py tests/python/test_astral_pins_updater.py -q` | `make home-build-all` + `make test-ci` |
| PKC ownership or retired surfaces | `make test-pkc` | `make test-ci` |
| KeePassXC status or local technical auth runbook | `python3 -m pytest tests/python/test_keepassxc_status.py -q` | `make test-pkc` |
| Agent forge / Markdown publish guidance | `pytest tests/python/test_forge_payload_shell_safety.py -q` | `make test-pkc` |
| `ai/assets/mcps/**`, generated client configs, MCP launchers | `make ai-mcp-governance` | MCP Bats + changed-file validation |
| Shell/WSL/Windows scripts | relevant Bats, ShellCheck, shfmt or PowerShell checks | `make test-bats-ci` |
| Documentation | link/contract Bats | `make bats-docs` |
| Any implementation diff | `git diff --check` | `make agent-validate-changed` |
| Pre-commit symbol change | GitNexus impact before edit | `gitnexus_detect_changes` before commit |

The home and office builds use the same `flake.lock`. They are non-destructive build proofs, not evidence that a physical host was activated. Mini-PC remains an untested future profile.
