# Architecture Decision Records (ADR)

## Propósito

Los ADRs documentan **decisiones técnicas ya tomadas** en dotfiles: contexto, decisión, consecuencias y referencias. Ayudan a humanos y agentes a entender por qué existen ciertos patrones sin redescubrirlos en cada chat.

Plantilla para nuevos ADRs: [template.md](template.md).

Contrato agentes: [docs/AGENT_WORKFLOW.md](../AGENT_WORKFLOW.md).

## Convenciones

- Numeración secuencial de cuatro dígitos: `0001`, `0002`, …
- **Accepted** — decisión vigente (implementada o pointer con dirección aprobada)
- Las decisiones implementadas deben tener **validación asociada** en tests o targets documentados cuando aplique (ver columna Validación)
- Los ADR **pointer** registran decisiones aprobadas cuya implementación vive en handoffs separados (p. ej. 0008)

## Índice

| ADR | Título | Estado | Resumen | Validación |
|-----|--------|--------|---------|------------|
| [0001](0001-mcp-governance.md) | MCP Governance | Superseded by 0015 | Historical publication mechanics | Histórico |
| [0002](0002-gitnexus-mcp.md) | GitNexus MCP | Accepted | GitNexus como MCP knowledge/semantic | `gitnexus-status`, bats gitnexus |
| [0003](0003-skills-architecture.md) | Global Skills Architecture | Superseded by 0015 | Historical skill publication mechanics | Histórico |
| [0004](0004-ai-assets-not-materialized.md) | AI Assets Not Materialized in Checkout | Superseded by 0015 | Checkout boundary retained under Home Manager | Histórico |
| [0005](0005-mcp-runtime-managed-vs-installed.md) | MCP Runtime-Managed vs Installed | Superseded by 0015 | Historical runtime owner split | Histórico |
| [0006](0006-gitnexus-post-commit-policy.md) | GitNexus Post-Commit Best-Effort | Accepted | Hook no bloquea commit | `git-hooks/hooks.bats` |
| [0007](0007-playwright-docker-via-chezmoi-bin.md) | Playwright Docker via Chezmoi Bin | Superseded by 0015 | Historical publication path | Histórico |
| [0008](0008-git-flow-pr-policy.md) | Git Flow PR Policy | Superseded by 0011 | Registro del runtime retirado | Histórico |
| [0009](0009-dotfiles-update-wrapper.md) | dotfiles-update Wrapper | Superseded by 0015 | Historical broad updater | Histórico |
| [0010](0010-ups-removal.md) | Removal of ups | Superseded by 0015 | Historical updater transition | Histórico |
| [0011](0011-main-primary-workflow.md) | Main-primary workflow | Accepted; delivery superseded by 0016 | `main` remains the sole integration branch | `make bats-docs`, `make bats-git` |
| [0012](0012-mise-incremental-adoption.md) | Incremental mise adoption | Superseded by 0015 | Historical user tool owner | Histórico |
| [0013](0013-devx-machine-readable-output.md) | Devx Machine-Readable Output | Superseded by 0015 | Historical external product contract | Histórico |
| [0014](0014-no-mistakes-delivery-cutover.md) | No Mistakes delivery cutover | Superseded by 0016 for default delivery | Historical No Mistakes package/config; DevX/DIL delivery retired | Histórico |
| [0015](0015-pkc-v1-single-home-manager-workstation.md) | PKC v1 single Home Manager workstation | Accepted | One locked user-space owner; legacy layers retired | `make test-pkc`, `make workstation-check`, GitHub CI |
| [0016](0016-visible-agent-loop-and-opt-in-no-mistakes.md) | Visible agent loop and opt-in No Mistakes | Accepted | Captain-visible FirstMate loop; No Mistakes opt-in only | `make test-pkc`, `make agent-validate-changed`, GitHub CI |

## Relacionados

- Retired skills architecture note: [ai/SKILLS_ARCHITECTURE.md](../../ai/SKILLS_ARCHITECTURE.md)
- Mapa repo: [docs/AI_REPO_MAP.md](../AI_REPO_MAP.md)
