# Retired shared skills architecture

The former Dotfiles-wide skill publication system is retired under PKC v1.

Home Manager no longer materializes `ai/assets/skills/` into Claude, Cursor, Codex, or OpenCode, and Dotfiles no longer provides an installer/updater for external skill catalogs.

The `ai/assets/skills/` tree has been removed from the active repository. Historical ADRs and release notes may still mention it to explain the retired architecture, but current runtime and policy surfaces must not depend on it.

Agent policy is owned by `config/pkc/AGENTS.md` only for harnesses that explicitly load it. Project-local agent instructions remain project-owned.
