# ADR-0001 — Diseñar desde el estado objetivo; el código actual como fuente de requisitos

| | |
|---|---|
| **Estado** | `PROPOSED` |
| **Fecha** | 2026-11-26 |
| **Relacionado** | [Master Project Context](../00-master-project-context.md) §1, §7 |

## Contexto

LTW v1 funciona para el propósito con el que se creó, pero creció por incrementos funcionales sin un diseño rector: concentración de responsabilidades, persistencia `(id, payload JSON)` generalizada, conceptos de dominio acoplados a pantallas y formatos. Asistentes anteriores con acceso al repositorio tendieron a ajustar el diseño a lo existente, perpetuando las decisiones implícitas del código.

## Problema

¿Qué fuente manda en el diseño de LTW 2.0: el código actual o un modelo objetivo derivado del dominio?

## Alternativas

1. **Code-first (descubrir y refactorizar).** Barato al inicio; hereda las fronteras y nombres actuales; el diseño converge al estado actual.
2. **Greenfield total.** Diseño limpio; alto riesgo de perder capacidades ya resueltas y de reescritura completa.
3. **Target-first con contraste controlado.** Se diseña el dominio desde el deber ser; el código se inventaría en pista separada como *requisitos y activos*; la brecha se mide después y la migración es incremental.

## Decisión propuesta

Alternativa 3.

## Justificación

Evita que el diseño herede accidentes de implementación (alternativa 1) sin descartar el valor funcional ya construido (alternativa 2). El inventario as-is garantiza que ninguna capacidad se pierda; la matriz de brechas convierte las divergencias en trabajo explícito.

## Consecuencias

- El inventario del código no propone diseño; solo registra capacidades, reglas de negocio observadas y activos.
- Las divergencias se resuelven a favor del modelo objetivo salvo justificación registrada en un ADR.
- La implementación será incremental (Strangler Fig), con la v1 como referencia funcional.

## Riesgos

- Diseñar conceptos que el código ya demostró problemáticos o innecesarios. *Mitigación:* el contraste (fase 2) ocurre antes de la persistencia.
- Coste de migración mayor si la brecha es amplia. *Mitigación:* clasificación KEEP…REMOVE y migración por contexto.

## Condiciones de revisión

Si el contraste muestra que >70 % del modelo objetivo coincide con el actual, reevaluar si conviene una refactorización directa en vez de Strangler Fig.
