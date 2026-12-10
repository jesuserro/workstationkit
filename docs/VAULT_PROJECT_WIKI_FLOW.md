# Vault Project Wiki Flow

Flujo operativo transversal para que un agente decida si un cambio importante debe dejar una nota útil en `vault`.

## Propósito

- conservar conocimiento reutilizable después de implementaciones relevantes
- mantener separadas la fuente de verdad del repo y la wiki acumulativa del proyecto
- dar a los agentes un criterio simple para capturar conocimiento sin automatismos complejos

## Separación canónica

- repo del proyecto: fuente de verdad de implementación, código, scripts y documentación canónica
- `vault`: base activa de conocimiento; reutilizar su organización existente
- `WorkstationKit`: capa operativa transversal para agentes, prompts, política personal PKC y convenciones

Flujo más amplio desde idea hasta issues Markdown e implementación: [Agent Workflow Loop](AGENT_WORKFLOW_LOOP.md).

## Cuándo registrar una nota

Registra o actualiza una nota cuando el cambio deja aprendizaje reutilizable:

- una implementación relevante con restricciones o comportamiento no obvio
- una decisión con tradeoffs que conviene recordar
- un patrón que puede repetirse en el proyecto
- un incidente con causa, mitigación y lección útil

No registres:

- cambios menores o mecánicos
- release notes o changelog
- duplicados de documentación que ya vive mejor en el repo
- notas temporales sin valor acumulativo

## Ubicación

La base técnica por defecto es `vault_trabajo` (repositorio privado, ruta local por máquina); el vault personal `vault` solo se usa por selección explícita (`AI_PROMPTS_VAULT_ROOT`, `MCP_OBSIDIAN_VAULT_PATH`). Un vault heredado está congelado: no escribir allí ni migrar
contenido en bloque. Primero buscar notas existentes y seguir las instrucciones
del vault; no imponer carpetas nuevas.

Ejemplo de ubicación por proyecto, si encaja con la organización existente:

```text
vault/projects/<project>/knowledge/
```

Subcarpetas opcionales del ejemplo (no crear una estructura por defecto):

- `implementation-notes/`
- `decisions/`
- `patterns/`
- `incidents/`

Tipos de nota:

- `implementation-note`
- `decision-note`
- `pattern-note`
- `incident-note`

Status permitidos:

- `draft`
- `stable`
- `superseded`

## Frontmatter mínimo

```yaml
---
project: example-project
type: implementation-note
status: stable
date: 2026-04-13
topics:
  - camino-a
  - hydration
source_of_truth:
  - repo-docs
---
```

La dimensión temporal va en frontmatter. `timeline/` no es el hogar principal de la wiki técnica.

## Criterio de escritura

- destilar conocimiento, no copiar el repo
- escribir notas breves y enlazadas
- actualizar una nota existente si el tema ya está cubierto
- enlazar a repo docs, PR o ADR cuando ahí esté la fuente de verdad

Ejemplo de ruta:

```text
vault/projects/example-project/knowledge/implementation-notes/example-note.md
```

Referencia operativa para agentes: este documento es la guía vigente; el antiguo skill `vault-project-wiki` pertenecía al catálogo retirado.
