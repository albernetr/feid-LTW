# Modelo de persistencia

| | |
|---|---|
| **Propósito** | Cómo se materializa físicamente el [modelo de datos](data-model.md) en SQLite y Azure SQL / SQL Server. |
| **Estado** | `DRAFT` (2026-11-26) |
| **Relacionado** | [technology-stack.md](technology-stack.md) (SQLAlchemy Core + Alembic) · [capability-registry.md](capability-registry.md) §2 (paso 5 de la cadena) · [migration-strategy.md](migration-strategy.md) |

## 1. Tipos físicos

| Lógico | SQLite | Azure SQL / SQL Server |
|---|---|---|
| UUID | `TEXT(36)` | `NVARCHAR(36)` |
| texto(n) | `TEXT` | `NVARCHAR(n)` |
| texto largo | `TEXT` | `NVARCHAR(MAX)` |
| JSON | `TEXT` + `CHECK (json_valid(col))` | `NVARCHAR(MAX)` + `CHECK (ISJSON(col) = 1)` |
| fecha-hora (UTC) | `TEXT` ISO 8601 | `DATETIME2` |
| booleano | `INTEGER` 0/1 | `BIT` |
| enumeración | `TEXT` + `CHECK (col IN (…))` | `NVARCHAR(32)` + `CHECK` |
| entero | `INTEGER` | `INT` / `BIGINT` |

Los UUID se guardan como texto en ambos motores: los ids de la v1 se conservan sin conversión (D1) y el mismo valor viaja igual por API, MCP y archivos.

## 2. Restricciones

- Claves foráneas reales, `ON DELETE RESTRICT`: no hay borrado físico de artefactos (se archivan).
- Únicos: `(project_id, code)` en todo artefacto con código; `(project_id, name)` en ambientes y datasets; `(artifact_type, artifact_id, version)` en `artifact_versions`; origen + destino + tipo en `trace_links`; proyecto + `key` + versión en `field_schemas`.
- Tablas de solo inserción: `test_executions` (al terminar), `step_executions`, `evaluations`, `evidence`, `artifact_versions`, `audit_events`.
- SQLite: `PRAGMA foreign_keys = ON`, `journal_mode = WAL` (`DELETE` si el archivo está en una carpeta de red, donde WAL no es seguro), `busy_timeout`.

## 3. Índices (por consultas reales)

| Consulta | Índice |
|---|---|
| Listados por proyecto y estado | `(project_id, lifecycle_status)` en cada artefacto |
| Buscar por código | único `(project_id, code)` |
| Trazabilidad en ambos sentidos | `trace_links (source_type, source_id)` y `(target_type, target_id)` |
| Historial de una implementación | `test_executions (implementation_id, started_at)` |
| Detalle de una ejecución | `step_executions (test_execution_id)`, `evaluations (test_execution_id)`, `evidence (test_execution_id)` |
| Hijos de un agregado | FK del padre en `acceptance_criteria`, `test_steps`, `implementation_steps`, `workflow_steps`… |
| Auditoría | `audit_events (occurred_at)` y `(artifact_type, artifact_id)` |

Regla: si un valor dentro de un JSON necesita filtrarse u ordenarse, **se promueve a columna**. No se indexa dentro del JSON.

## 4. Escritura: una capacidad, una transacción

![Escritura transaccional](diagrams/persistence-write-v0.svg)

En una sola transacción, por cada capacidad de escritura (paso 5 de la cadena):

1. **El agregado completo**: la raíz y sus hijos. Los hijos se sincronizan por **id**: los nuevos se insertan, los cambiados se actualizan y los que faltan se eliminan. Reordenar nunca rompe identidades.
2. **`artifact_versions`**, si cambió el contenido (`version + 1`).
3. **`audit_events`**.
4. **`domain_events_outbox`**: los eventos del dominio.

Después del *commit*, un despachador en proceso lee el *outbox* y entrega los eventos (trazabilidad, proyecciones). Si la aplicación se cae entre el *commit* y la entrega, los eventos siguen en el *outbox* y se entregan al reiniciar.

**Concurrencia optimista**: `UPDATE … SET revision = revision + 1 … WHERE id = :id AND revision = :revision`. Si no afecta ninguna fila, la capacidad responde `CONFLICT`.

**`domain_events_outbox`** *(infraestructura)*: `id` · `occurred_at` · `event_type` · `aggregate_type` · `aggregate_id` · `correlation_id` · `payload` JSON · `processed_at`.

**`idempotency_keys`** *(infraestructura, 2026-11-26)*: `actor_id` + `idempotency_key` (clave primaria) · `capability_id` · `response` JSON · `created_at`. La misma clave del mismo actor devuelve la respuesta guardada sin repetir el cambio; reutilizarla con otra capacidad es `CONFLICT`.

**READ y SUGGEST** se ejecutan en una transacción que siempre se revierte: no pueden persistir nada, ni por error.

## 5. Validación en dos niveles

- **Aplicación**: contratos Pydantic de cada capacidad y `jsonschema` para `attributes` contra su `FieldSchema`.
- **Base de datos**: claves, únicos, `CHECK` de enumeraciones y de JSON válido. Es la última defensa, no la primera.

## 6. Repositorios

Uno por agregado, en `modules/<contexto>/infrastructure/persistence/`, implementando el puerto que declara su `application/ports.py`. Usan SQLAlchemy **Core** (tablas y consultas explícitas), sin ORM: el dominio queda en *dataclasses* puras (R1) y el mapeo es visible. Las definiciones de tabla de cada módulo se registran en un `MetaData` común que usa Alembic.

## 7. Migraciones de esquema (Alembic)

- Un único historial en `platform/persistence/migrations/`.
- **SQLite local**: se actualiza solo al arrancar (`upgrade head`).
- **Azure SQL compartido**: actualización **explícita** con un comando, nunca al arrancar, para que dos clientes no migren a la vez el mismo esquema.
- CI: cada migración se prueba en SQLite; en SQL Server, cuando su conector esté disponible.

## 8. Ubicación de los datos

- Directorio de datos fuera del código (`platform/config`): por defecto, el de datos de usuario del sistema operativo (en Windows, `%LOCALAPPDATA%\FEID Quality\`); modo portable explícito para llevarlo junto al ejecutable.
- Dentro: `feid_quality.sqlite3`, `evidence/<run_id>/`, `logs/`, `reports/`.
- La base de la v1 (`workspace.sqlite3`, `ltwfeid/`) no se toca; la nueva es otro archivo (D2).
- **Mientras conviven (2026-11-26, E4.0):** la base nueva vive **junto a la de la v1**, en la misma carpeta y sobre el mismo backend que eligió el usuario (`platform/persistence/storage_config`), para que lo que un equipo comparte (carpeta de red o Azure SQL) siga compartido al mover cada contexto (D7). Con Azure SQL activo, ningún contexto pasa a la base nueva antes de Q-020.
- La evidencia vive en archivos; la base guarda ruta relativa, tamaño y `sha256`.
- Los secretos nunca se guardan en la base: keyring o variables de entorno; la base solo guarda **nombres**.

## 9. Azure SQL / SQL Server

Se mantiene `python-tds` (Python puro, sin ODBC). La integración con SQLAlchemy necesita la prueba técnica Q-020; si no supera la prueba, el plan B es un dialecto propio mínimo detrás del mismo puerto de persistencia, sin afectar a los módulos.

## 10. Preguntas abiertas

- Retención de `step_executions.request/response`, evidencia y `audit_events` (tamaño en disco y políticas por proyecto).
- Q-020 (prueba técnica de `python-tds` con SQLAlchemy).
