# ADR: Global Skills Architecture

**Date:** 2026-03-18  
**Status:** Superseded by ADR 0015
**Author:** jesus  

---

> Supersession note: this ADR is historical. PKC v1 retired the shared
> Dotfiles skill catalog and removed the active `ai/assets/skills/` tree. The
> current authored personal policy is `config/pkc/AGENTS.md`; Home Manager
> materializes only that policy for Pi and Codex where supported.

## Context

This dotfiles repository manages configuration for multiple AI agents (OpenCode, Cursor, Codex). A decision was needed on how to structure, classify, and distribute reusable knowledge assets (skills) across agents while:

- Maintaining a single source of truth
- Avoiding content duplication
- Keeping global skills project-agnostic
- Supporting future platform integrations
- Working seamlessly with the existing chezmoi-managed dotfiles

---

## Decision

### 1. Single Source of Truth Location

All global skills live in `~/dotfiles/ai/assets/skills/`.

```
dotfiles/
  ai/
    assets/
      skills/           # Canonical source within this dotfiles repo
        docs/
        diagrams/
        etl/
        git/
        postgres/
        python/
```

This location is:
- Neutral to any specific agent platform
- Managed by chezmoi (versioned, portable)
- Consumed via `~/.config/ai/skills/` hub and symlinked to agents

**Important**: This is the canonical location within this dotfiles repo. It is not a universal standard—other repos or organizations may organize skills differently. Platform consumers may require adapters, symlinks, or surface transformations.

### 2. Two-Layer Classification (evolved)

| Layer | Scope | Location | Role |
|-------|-------|----------|------|
| **Global canonical** | All projects | `ai/assets/skills/` (dotfiles) | Single source of truth for transversal skills |
| **Local canonical** | Single project | `<project>/.agents/skills/` | Project-specific skills discovered by `devx skills` |
| **Configured roots** | Project opt-in | `[devx.skills].paths` in `.project.toml` | Extra scan roots (highest override priority) |
| **Legacy local** | Migration | `<project>/.agent/skills/` | Diagnosed by `devx skills doctor`; not canonical |
| **External catalog** | User-level | `~/.agents/skills/` | Ignored by project discovery (Matt Pocock / personal catalogs) |

**Override precedence** (highest wins for the same skill id), matching `SOURCE_PRIORITY` in `devx.skills`:

```text
config ([devx.skills].paths) > local (.agents/skills) > legacy_local (.agent/skills) > global
```

`devx skills list|show|doctor|paths` is the read-only discovery CLI for this layout.

### 3. Distribution via Symlinks

The existing `run_after_11_link_ai_assets.sh.tmpl` script publishes skills to:

```
~/.config/ai/skills/          # XDG hub (single source)
~/.claude/skills/             # Agent surface linked to the hub
~/.cursor/skills-cursor/      # Agent surface linked to the hub
~/.codex/skills/              # Agent surface linked to the hub
~/.config/opencode/skills/    # Agent surface linked to the hub
```

This approach:
- Maintains single source of truth (no duplication)
- Keeps agent surfaces aligned with the same canonical content
- Is idempotent and chezmoi-safe

### 4. Skill Format

Skills use a simple, portable structure:

```
skill-directory/
  SKILL.md        # Required: main content file
  references/     # Optional: supporting files
  templates/       # Optional: reusable templates
```

**SKILL.md requirements**:
- Starts with a title (`# Skill Name`)
- Contains at least one recognizable section (`When to Use`, `Guidelines`, `Checklist`, `Examples`, etc.)
- Is self-contained and understandable without external context
- **Frontmatter is optional**

When YAML-like frontmatter (`---` … `---`) is present, `devx` recognizes as minimum:

```text
name         # optional; if set must be kebab-case (becomes skill id)
description  # optional; used in listings when present
```

Parsing stays stdlib/minimal (no PyYAML). Invalid `name` falls back to the directory name and is reported as a validation issue. A skill **without** frontmatter remains valid when title + section requirements are met.

**Rationale for optional frontmatter**:
- Skills remain readable in any context (markdown viewer, git diff, plain text)
- No dependency on specific tooling to parse metadata
- Simpler validation and maintenance
- Optional metadata improves discovery without mandating platform-specific YAML

### 5. Platform Compatibility Notes

The skill format is designed to be portable, but compatibility with specific platforms (Cursor, Codex, OpenCode) is not guaranteed and should be verified per platform. If a platform requires a specific format or metadata, an adapter should be created in `ai/adapters/` to transform skills as needed.

### 6. Anti-Patterns Prohibited

| Anti-Pattern | Why |
|--------------|-----|
| Project-specific content in global skills | Couples dotfiles to single project |
| Hardcoded paths in skills | Breaks portability |
| Secrets in skills | Must use env vars or SOPS references |
| Duplicating skill content per agent | Maintenance nightmare |
| Agent-specific naming conventions | Skills should be platform-agnostic |

---

## Consequences

### Positive

- Single source of truth for all global knowledge
- Clear separation between transversal and project-specific
- Easy distribution to multiple agents via symlinks
- Version-controlled skills with dotfiles
- Extensible architecture for new categories
- Portable format that works without special tooling

### Negative

- All skills must be project-agnostic (steeper learning curve)
- Requires discipline to not pollute global with local
- No standardized metadata format (each platform may require different conventions)

### Neutral

- Local skills live under `.agents/skills/` in each project (legacy `.agent/skills/` warned only)
- Platform-specific adapters may be needed for optimal integration
- `devx skills doctor` / `--json` follow ADR [0013](0013-devx-machine-readable-output.md)

---

## Global Skills Categories

| Category | Purpose | Examples |
|----------|---------|----------|
| `docs/` | Technical writing | ADR writer, documentation templates |
| `diagrams/` | Visual communication | Excalidraw architecture conventions |
| `etl/` | Data engineering | Data contracts, pipeline patterns |
| `git/` | Version control | PR conventions, commit style |
| `postgres/` | Database | Schema review, SQL style |
| `python/` | Python development | Project structure, packaging |

### What's NOT Global

Skills that belong in individual projects, not here:

- Internal database tables/models
- Project-specific commands (Makefile targets, scripts)
- Domain entity definitions
- Client-specific conventions
- Build system configurations
- Table schemas or DDL for a specific project

---

## References

- MCP Governance ADR: `docs/adr/0001-mcp-governance.md`
- AI Framework: `ai/README.md`
- Skills Architecture: `ai/SKILLS_ARCHITECTURE.md`
- Chezmoi scripts: `.chezmoiscripts/run_after_11_link_ai_assets.sh.tmpl`
- Validation: `./scripts/validate-skills-structure.sh`, `make bats-skills`,
  `tools/devx/tests/test_skills_cli.py`, `devx skills doctor`
- Machine-readable CLI: ADR [0013](0013-devx-machine-readable-output.md)
- AGENTS.md template: `dot_config/opencode/AGENTS.md.tmpl`
