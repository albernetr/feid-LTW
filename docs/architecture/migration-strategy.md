# Estrategia de migración desde la v1

| | |
|---|---|
| **Propósito** | Cómo se homologa el código y se migran los datos de la v1 a la arquitectura objetivo. |
| **Estado** | **Cumplida** (2026-12-01): `app/` y la migración se borraron; la última versión que migra es el commit `d0294a3` |
| **Relacionado** | [ADR-0004](decisions/ADR-0004-move-to-target.md) (reglas M1–M6) · [roadmap.md](roadmap.md) · [domain-model.md](domain-model.md) §3 · [data-model.md](data-model.md) |

## 1. Código: destino de cada pieza de la v1

| v1 | Destino | Veredicto |
|---|---|---|
| `app/domain/`, `infrastructure/sqlite_repositories.py`, `domain_render.py`, `domain_resolve.py` | `modules/representation/` | Mover |
| `report_*.py`, `evidence_report.py`, `spec_report.py` | `representation/infrastructure/renderers/` | Mover |
| `reporting.py` | consultas de `execution`/`traceability` + render | Mover y ajustar |
| Motor HTTP y aserciones (`core.py`) | `execution/domain/evaluators/` + `execution/infrastructure/runners/http/` | Extraer |
| `automation.py` | `runners/ui/` + `entrypoints/worker/` | Mover y ajustar |
| `mcp_client.py`, `mcp_bridge.py`, `mcp_steps.py` | `runners/mcp/` + `platform/` | Mover |
| `recorder.py` | `materialization/infrastructure/importers/` | Mover |
| `observer.py`, `explorer.py`, `workspace.py` | `modules/exploration/` | Mover y ajustar (laboratorio con alcance usuario o proyecto) |
| `llm.py` | `platform/llm/` + `governance` (`Connector`) | Dividir |
| `integrations.py` | `defects/infrastructure/dispatch/` | Mover |
| `agent.py` + contratos `ltw.*` | `entrypoints/http_api/` + `cli/`; `ltw.failure/1` → `FailureBrief` | Mover |
| `storage_*.py`, `azure_sql_backend.py`, `logs.py`, secretos | `platform/persistence/`, `observability/`, `secrets/` | Mover y ajustar |
| `app/layouts/`, `app/assistant/` | `entrypoints/web/design_system/`, `shell/` | Mover |
| Historias, casos de prueba y materialización (`core.py`) | `requirements/`, `test_design/`, `materialization/` | Rediseñar conservando la lógica útil |
| Páginas | `entrypoints/web/<contexto>/` sobre los cinco layouts | Rehacer con piezas movidas |
| `sample_app/`, `scripts/` | `tools/`, `scripts/` | Mover |

`core.py` no se mueve como bloque: se vacía por partes hacia el módulo de cada responsabilidad.

## 2. Datos: migración de una sola vez, por contexto

Flujo: **base v1 (solo lectura) → simular (informe de conciliación) → aplicar (idempotente) → base nueva**. Tras verificar un contexto, su pantalla v1 se retira: un solo dueño por dato.

| Regla | |
|---|---|
| D1 | Se conservan los **ids** (la v1 ya usa UUID) y los **códigos** (HU, TC, CA). Las referencias sobreviven. |
| D2 | La base v1 no se modifica; volver atrás es descartar la base nueva. |
| D3 | Simulación previa con informe: conteos, transformaciones, derivaciones, lo que no encajó. |
| D4 | Idempotente: actualiza por id, no duplica. |
| D5 | Nada se pierde: lo que no valida contra el esquema va a `attributes.legacy` y al informe. |
| D6 | Por contexto, en el orden del roadmap, borrados al final. Ajuste 2026-11-26 (E4.1): la migración vive en `app/v2_migration.py` y no en `tools/`, porque cada instalación la corre sola en su primer arranque; queda registrada en `feid_quality_migrations.json`, junto a la base, para que un equipo que comparte carpeta migre una sola vez. La simulación a mano sigue disponible: `python -m app.v2_migration projects`. |
| D7 | Un solo dueño por dato: migrado un contexto, su pantalla v1 se retira. |

## 3. Transformaciones

| v1 | Modelo objetivo |
|---|---|
| `user_stories` con `as_a`/`i_want`/`so_that`/… como claves | `Requirement` + esquema «Historia INVEST»; valores en `attributes` |
| `custom_fields{}` | `attributes` validados contra el `FieldSchema`; lo inválido a `legacy` |
| Plantillas de entrada de historias (`spec_templates`, Diseñador) | `FieldSchema`. Copia por proyecto idéntica a su original → el incorporado global; personalizada → esquema del proyecto (2026-11-27). La historia guarda `schema_ref` + `schema_version` |
| Historia draft / ready / done | `LifecycleStatus` DRAFT / APPROVED / ACTIVE |
| Criterio pending / met | Derivado de las pruebas; valor anterior en `legacy` |
| Caso draft / ready / automated | DRAFT / APPROVED; «automatizado» pasa a ser derivado |
| `criteria_ids`, `story_id`, `linked_case_id` | `TraceLink` (`VERIFIES`, `IMPLEMENTS`) según A5 |
| Pasos sin id + `materialized_from = "TC-031#2"` | Id estable asignado en la migración; «#2» se resuelve a ese id |
| `cases` (api/ui/chat) | `TestImplementation` + `ImplementationStep`; el mapeo de chat pasa a `ConversationContract` del `TestItem` |
| `runs` + `case_snapshot` | `TestRun` / `TestExecution` + `effective_configuration` |
| `spec_templates`, `report_layouts`, `templates` | `FieldSchema` + `DocumentTemplate` (un solo almacén) |
| `users`, `created_by` texto | `Actor`; sin autor → actor «migración v1» |
| Todo artefacto | `version = 1` + `ArtifactVersion` con origen `MIGRATION` |

## 4. Verificación antes de retirar una pantalla v1

1. Informe de conciliación cuadrado (conteos y referencias).
2. Muestra comparada campo a campo.
3. La pantalla nueva muestra los mismos datos.
4. Prueba de retiro (M5) en verde.
