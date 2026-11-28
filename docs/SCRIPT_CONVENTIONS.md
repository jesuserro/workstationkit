# Script conventions

## Flag semantics

- `--check`: inspect or validate without writing.
- `--dry-run`: show intended mutations without applying them.
- `DRY_RUN=1`: Make-level spelling for targets that forward a preview.
- `--yes`: non-interactive mutation; use only where the governing workflow explicitly permits it. It is forbidden for No Mistakes.
- `--verbose`: add diagnostic detail without changing behavior.

Scripts must fail on unsupported dry-run spellings such as `DRY-RUN=1` before reaching a mutating command.

Home Manager builds are safe validation. Live activation through `home-manager switch` or `./result/activate` mutates the home and remains a human gate.

## Agent policy

Agents may run read-only checks and non-destructive builds. They must not activate Home Manager, expose decrypted secrets, refresh a stale GitNexus index without approval, or drive host package changes beyond the explicit task.

## Command audit

New mutating commands need an honest preview or check mode when practical, clear ownership, and deterministic tests. Do not recreate a broad workstation update wrapper.

Use `make shell-audit-check` for a repository-wide read-only shell audit.
