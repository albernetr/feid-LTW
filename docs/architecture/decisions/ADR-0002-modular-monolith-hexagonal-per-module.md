# ADR-0002 — Monolito modular por contexto con hexágono por módulo

| | |
|---|---|
| **Estado** | `ACCEPTED` (2026-11-26, aprobado por el propietario) |
| **Fecha** | 2026-11-26 |
| **Relacionado** | [source-structure.md](../source-structure.md) · P5, P7, P8, P9 |

## Contexto
La v1 concentra la lógica en `app/core.py` (4.636 líneas) y en páginas NiceGUI grandes. El dominio de plantillas (`app/domain/`, `app/infrastructure/`) ya avanzó hacia una arquitectura hexagonal, pero de forma aislada.

## Problema
¿Cómo organizar el código para que respete los contextos del dominio, la paridad humano-agente y la extensibilidad sin sobreingeniería?

## Alternativas
1. Capas globales en la raíz (`domain/`, `application/`, `infrastructure/`).
2. Rebanadas verticales sin capas.
3. Monolito modular: un paquete por contexto, un hexágono dentro de cada uno, puntos de entrada que solo llaman a un registro de capacidades.
4. Microservicios.

## Decisión
Alternativa 3, con las reglas de dependencia R1–R8 de `source-structure.md` verificadas automáticamente.

Precisiones aprobadas el 2026-11-26: paquete raíz `src/feid_quality/` (distribución `feid-quality`), por la convención de FEID e independiente de la marca (Q-016); verificación con `import-linter` como dependencia solo de desarrollo (Q-017).

## Justificación
Cohesión por negocio, límites explícitos, una sola puerta para humanos y agentes, y la posibilidad de extraer un módulo más adelante sin pagar hoy el coste de una arquitectura distribuida.

## Consecuencias
- Más carpetas que hoy; cada módulo expone `api.py` y oculta su interior.
- La interfaz web deja de llamar a la persistencia directamente.
- Los eventos de dominio pasan a ser el mecanismo de la trazabilidad.

## Riesgos
- Ceremonia en módulos pequeños. *Mitigación:* un módulo puede empezar con archivos (`domain.py`, `application.py`) y crecer a carpetas cuando lo necesite.
- Un `shared_kernel` que crece sin control. *Mitigación:* solo identificadores, referencias, eventos base y errores.

## Condiciones de revisión
Si un módulo necesita escalar o desplegarse aparte, evaluar su extracción en un ADR propio.
