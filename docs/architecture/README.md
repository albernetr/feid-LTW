# Arquitectura — LTW 2.0

Documentación del rediseño arquitectónico. El punto de partida es el [Master Project Context](00-master-project-context.md).

> `ARCHITECTURE.md` (raíz) describe la **v1 tal como está**. Estos documentos describen el **estado objetivo** y la transición. No se contradicen: uno es fotografía, el otro es plano.

## Índice

| Documento | Propósito | Estado |
|---|---|---|
| [00-master-project-context.md](00-master-project-context.md) | Visión, principios, postura de diseño, fases | UNDER_REVIEW |
| [open-questions.md](open-questions.md) | Decisiones pendientes | Vivo |
| [decisions/](decisions/) | ADR | — |
| domain-glossary.md | Lenguaje ubicuo | Pendiente (fase 1) |
| bounded-contexts.md | Contextos delimitados y sus relaciones | Pendiente (fase 1) |
| [domain-model.md](domain-model.md) | Modelo conceptual, ajustes aprobados | DRAFT v0 |
| traceability-model.md | Relaciones N:M, cobertura, impacto | Pendiente (fase 1) |
| [current-state-inventory.md](current-state-inventory.md) | Entidades persistidas y plantillas de la v1 (solo hechos) | DRAFT |
| [gap-matrix.md](gap-matrix.md) | Catálogo objetivo vs v1, modelo de representación | DRAFT v0 |
| [source-structure.md](source-structure.md) | Estructura de carpetas y reglas de dependencia | ACCEPTED |
| [technology-stack.md](technology-stack.md) | Stack por capa, NiceGUI, conectividad, distribución | ACCEPTED |
| [roadmap.md](roadmap.md) | Orden del diseño y estrategia de implementación | ACCEPTED |
| [backlog-cierre-refactor.md](backlog-cierre-refactor.md) | Qué está listo, parcial o falta, por entrada del menú, para cerrar el refactor | Vivo |
| [migration-strategy.md](migration-strategy.md) | Homologación del código y migración de datos | ACCEPTED |
| [data-model.md](data-model.md) | Modelo de datos lógico del primer corte | DRAFT |
| [capability-registry.md](capability-registry.md) | Catálogo de capacidades del primer corte | ACCEPTED |
| [persistence-model.md](persistence-model.md) | Persistencia física en SQLite y Azure SQL | DRAFT |
| [diagrams/](diagrams/) | Diagramas SVG (iguales a los de la conversación) | — |

## Decisiones

| ADR | Título | Estado |
|---|---|---|
| [ADR-0001](decisions/ADR-0001-design-from-target-state.md) | Diseñar desde el estado objetivo; el código como fuente de requisitos | PROPOSED |
| [ADR-0002](decisions/ADR-0002-modular-monolith-hexagonal-per-module.md) | Monolito modular por contexto con hexágono por módulo | ACCEPTED |
| [ADR-0003](decisions/ADR-0003-technology-stack.md) | Stack tecnológico con conectividad opcional | ACCEPTED |
| [ADR-0004](decisions/ADR-0004-move-to-target.md) | Mover al destino definitivo; lo nuevo nunca depende de la v1 | ACCEPTED |

## Convenciones

- Prosa en español técnico; identificadores (clases, tablas, enums) en inglés.
- Diagramas como SVG en `diagrams/`, idénticos a los presentados en la conversación.
- Cada documento declara: propósito, alcance, estado, decisiones aprobadas, propuestas, riesgos, preguntas abiertas.
