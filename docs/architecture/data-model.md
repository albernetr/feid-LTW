# Modelo de datos lógico — catálogo v1

| | |
|---|---|
| **Propósito** | Campos de las 65 entidades del catálogo v1 ([domain-model.md](domain-model.md) §3). |
| **Estado** | §1–§3 **aprobados** (2026-11-26, primer corte) · §4 **aprobado sujeto a segunda revisión** (listo para trabajar) |
| **Relacionado** | [migration-strategy.md](migration-strategy.md) · [technology-stack.md](technology-stack.md) (SQLAlchemy Core + Alembic, SQLite y Azure SQL) |

## 1. Convenciones

| Tema | Regla |
|---|---|
| Identificadores | `id` UUID en texto (36). Los migrados conservan su id de la v1. |
| Fechas | UTC, ISO 8601. |
| Enumeraciones | Texto en mayúsculas con restricción `CHECK`; el catálogo vive en el código. |
| Obligatorio | **R** requerido · **D** requerido con valor por defecto · vacío = opcional. Lo único que el usuario debe escribir es el `title` (P10). |
| `version` | Versión de **contenido**: sube cuando cambia lo que el artefacto dice y genera un `ArtifactVersion`. |
| `revision` | Contador de **escritura** para concurrencia optimista: sube con cualquier cambio, incluido el de estado. |
| Borrado | Lógico, con `lifecycle_status = ARCHIVED`. Lo ejecutado y lo auditado nunca se borra. |

**Columnas JSON: cuatro usos, y solo esos cuatro.** Ninguna guarda relaciones ni estados, que siempre van en columnas tipadas.

| Uso | Columna | Quién define su forma |
|---|---|---|
| Campos definidos por una plantilla | `attributes` | El `FieldSchema` del usuario, validado con `jsonschema` |
| Configuración técnica | `definition`, `configuration`, `settings` | El código: el esquema del motor o del tipo |
| Copias inmutables | `snapshot`, `effective_configuration`, `request`, `response` | Se escriben una vez y no cambian |
| Listas pequeñas de valores | `tags`, `external_refs`, `variables`, `assertions`… | Un objeto de valor del dominio |

## 2. Base común de artefacto

La heredan `requirements`, `test_specifications`, `test_implementations` y `defects`.

| Campo | Tipo | Oblig. | Nota |
|---|---|---|---|
| `id` | UUID | R | Inmutable |
| `project_id` | UUID → `projects` | R | |
| `code` | texto(32) | R | Asignado por el servidor; único con `project_id`; inmutable |
| `title` | texto(250) | R | |
| `description` | texto largo | | |
| `lifecycle_status` | `LifecycleStatus` | D `DRAFT` | En `defects` se reemplaza por `status` |
| `version` | entero | D 1 | |
| `revision` | entero | D 1 | |
| `schema_id` | UUID → `field_schemas` | | Formato con el que se capturó |
| `schema_version` | entero | | Versión del esquema usada |
| `attributes` | JSON | D `{}` | Campos de la plantilla; incluye `legacy` en lo migrado |
| `tags` | JSON (lista de texto) | D `[]` | |
| `external_refs` | JSON | D `[]` | `[{system, external_id, url}]` (Jira, Azure DevOps, documento) |
| `created_by` / `updated_by` | UUID → `actors` | R | |
| `created_at` / `updated_at` | fecha-hora | R | |

## 3. Tablas

### projects
`id` R · `name` R único (sin distinguir mayúsculas: se compara `name_key`, el nombre normalizado, igual en todos los motores) · `description` · `lifecycle_status` D `ACTIVE` (ACTIVE, ARCHIVED; archivar es reversible) · `settings` JSON D `{}` (esquema por defecto de cada tipo de artefacto, preferencias; lo migrado sin destino va a `settings.legacy`) · `version` R · `created_*`/`updated_*` R.

### artifact_code_counters *(infraestructura)*
`project_id` R · `artifact_type` R · `prefix` R (HU, TC, CA, TI, DEF…) · `next_value` R. Clave: `project_id + artifact_type`. Asigna los códigos sin colisiones.

### test_items
`id` R · `project_id` R · `parent_id` → `test_items` · `kind` R `TestItemKind` (SYSTEM, COMPONENT, API_OPERATION, SCREEN, BOT, AGENT, MCP_SERVER, OTHER) · `name` R · `description` · `definition` JSON (según el tipo: método y ruta, URL, contrato de conversación) · `lifecycle_status` D · `revision` D · `created_*`/`updated_*` R. Implementado en CR-5/CR-6 (migración 0017) sin `lifecycle_status`: los módulos de la v1 son SYSTEM y los componentes COMPONENT, con el mismo id; mientras el contrato no se rediseñe, el contrato importado, las operaciones, las vistas y los ambientes del componente viajan en `definition` con la forma de la v1 (`api_contracts` y los hijos API_OPERATION llegan después).

### api_contracts
`id` R · `test_item_id` R · `format` R (OPENAPI_3, SWAGGER_2) · `source_url` · `content` texto largo R · `digest` R · `imported_at` R.

### requirements  *(base común +)*
`requirement_type` D `FUNCTIONAL` (`RequirementType`: BUSINESS, FUNCTIONAL, NON_FUNCTIONAL, TECHNICAL, REGULATORY, CONSTRAINT) · `priority` D `MEDIUM` · `parent_id` → `requirements` · `level` (catálogo configurable: épica, funcionalidad, historia…) · `feature_id` → `features`.

Esquemas incorporados (2026-11-27, E4.2): **«Requisito»** (base de todo tipo, todo opcional: `business_rules`, `assumptions`, `risks`, `out_of_scope`) y **«Historia de usuario»** = base + `as_a`, `i_want`, `so_that`. Los campos de planificación y proceso del equipo (Definición de Listo/Hecho, story points, responsable) **no** son parte del modelo: son campos personalizados (`attributes.custom_fields`) desde el Diseñador de plantillas. El catálogo editable llega con `representation` (Q-014) y adopta estos dos como sus primeros esquemas incorporados. `code` puede quedar vacío mientras el proyecto no tenga prefijo (como en la v1); su unicidad por proyecto la verifica el caso de uso, porque SQL Server trata los NULL como iguales en un UNIQUE. Desde E5.1 los esquemas viven en `field_schemas` (`representation`): el requisito guarda `schema_ref` (clave) + `schema_version` y se valida con esa versión. Ejemplo: `{"as_a": "usuario registrado", "i_want": "iniciar sesión", "so_that": "acceder a mi cuenta", "risks": "bloqueo de cuentas", "custom_fields": {"story_points": 5}}`.

### acceptance_criteria
`id` R · `requirement_id` R → `requirements` · `code` R (único con el proyecto) · `position` R · `text` R · `format` D `FREE_TEXT` (`AcceptanceCriterionFormat`: FREE_TEXT, GHERKIN, CHECKLIST, FORMAL_EXPRESSION, OTHER) · `attributes` JSON D (p. ej. `given`/`when`/`then`; `legacy.status` conserva el «cumplido» de la v1, que en el modelo objetivo es derivado). Se versiona con su requisito, no por separado: sin `created_*`/`updated_*` propios (2026-11-27).

### test_specifications  *(base común +)*
`objective` · `preconditions` · `expected_result` · `priority` D `MEDIUM` · `test_type` D `FUNCTIONAL` · `test_level` D `SYSTEM` · `test_item_id` → `test_items` (objeto principal).

### test_steps
`id` R · `test_specification_id` R · `position` R · `action` R · `expected_result` · `attributes` JSON D (datos del paso) · `created_*`/`updated_*` R. Se versiona con su especificación.

### test_implementations  *(base común +)*
`test_specification_id` → `test_specifications` (opcional: una prueba promovida desde exploración puede no tener especificación aún) · `specification_version` · `kind` R (MANUAL, HTTP, UI, CONVERSATION, AGENT, MCP) · `execution_mode` D (derivado del tipo: MANUAL, AUTOMATED, HYBRID) · `test_item_id` → `test_items` · `configuration` JSON D (según el motor: timeout, video, capturas…).

### implementation_steps
`id` R · `implementation_id` R · `test_step_id` → `test_steps` · `position` R · `step_kind` R (REQUEST, UI_ACTION, TURN, MANUAL) · `definition` JSON R (según el motor: método/ruta/headers/query/body · acción/selector/valor · mensaje) · `assertions` JSON D `[]` (`Assertion`: `{type, path, expected, …}`, validado contra `AssertionType`) · `extractions` JSON D `[]` (`ExtractionRule`: `{name, source, path}`).

`AssertionType` es un catálogo en el código (los 26 tipos de la v1), no una tabla.

### environments
`id` R · `project_id` R · `name` R (único con el proyecto) · `base_url` · `ui_base_url` · `variables` JSON D `[]` (`Variable`: `{name, value}`) · `auth` JSON (`AuthProfile`: `{type, secret_ref, header, refresh}`; solo **nombres** de secreto) · `trusted_hosts` JSON D `[]` · `agent_execution_allowed` D `false` (política de ejecución de agentes) · `lifecycle_status` D · `revision` D · `created_*`/`updated_*` R. Implementado en CR-7 (migración 0017) con la forma de la v1: `variables` es un objeto `{nombre: valor}`, `auth` el de la v1, y lo demás (`trusted_hosts`, el tipo backend/frontend, la sesión UI, el estado del token) va en `attributes`; la unicidad del nombre la sigue cuidando la v1.

### test_runs
*(E6.3a, además de lo de abajo)*: `parent_run_id` → `test_runs` (el flujo dentro de una suite) · `target_type` también CAPTURE (evidencia capturada a mano, sin implementación) · `attributes` JSON D `{}` (lo que la v1 guardaba sin nombre en el modelo) · `requested_by` puede faltar en el historial migrado de la v1.

`id` R · `project_id` R · `trigger` R (MANUAL, SCHEDULED, API, AGENT, RETEST) · `requested_by` R → `actors` · `target_type` R (IMPLEMENTATION, WORKFLOW, SUITE, PLAN, SELECTION) · `target_id` · `environment_id` → `environments` · `execution_status` D `PENDING` · `outcome` (agregado) · `summary` JSON (conteos) · `correlation_id` R · `started_at` · `finished_at` · `duration_ms`.

### test_executions
*(E6.3a, además de lo de abajo)*: `project_id` R (para leer el historial de un proyecto sin cruzar con la corrida) · `position` (orden en su corrida) · `attributes` JSON D `{}` · sin claves foráneas hacia lo ejecutado, porque el historial sobrevive a la implementación · `implementation_id` falta solo en una captura a mano, y `implementation_version` y `executed_by` pueden faltar en el historial migrado de la v1.

`id` R · `test_run_id` R · `implementation_id` R · `implementation_version` R · `specification_id` · `specification_version` (copiados para conservar el historial) · `environment_id` · `executed_by` R → `actors` · `execution_status` R · `outcome` · `effective_configuration` JSON R (copia exacta de lo ejecutado, con secretos ocultos) · `error_message` · `metrics` JSON · `started_at` · `finished_at` · `duration_ms`. Inmutable una vez terminada.

### step_executions
`id` R · `test_execution_id` R · `implementation_step_id` · `position` R · `execution_status` R · `outcome` · `request` JSON (con secretos ocultos) · `response` JSON (recortado) · `extracted` JSON · `started_at` · `duration_ms`.

### evaluations
`id` R · `test_execution_id` R · `step_execution_id` · `kind` R (DETERMINISTIC, SEMANTIC) · `rule` JSON R (la aserción tal como se evaluó) · `passed` R · `actual` JSON · `message` · `evaluator` (perfil de modelo, si es semántica).

### evidence
`id` R · `test_execution_id` R · `step_execution_id` · `kind` R (SCREENSHOT, TRACE, VIDEO, HTTP_EXCHANGE, LOG, FILE) · `media_type` R · `storage_path` R (relativa al directorio de evidencia) · `size_bytes` · `sha256` · `created_at` R.

### defects  *(base común, con `status` en lugar de `lifecycle_status`)*
`status` D `DETECTED` (DETECTED, CONFIRMED, DISPATCHED, RESOLVED, CLOSED, REJECTED, DUPLICATE) · `status_note` (por qué se movió por última vez) · `severity` D `MEDIUM` (CRITICAL, HIGH, MEDIUM, LOW) · `priority` D `MEDIUM` · `description` · `failure_brief` JSON (`FailureBrief`, forma `ltw.failure/1`, congelado al reportarlo) · `detection_kind` D `MANUAL` (EXECUTION, EXPLORATION, MANUAL) · `detected_in_execution_id` → `test_executions` · `detected_in_record_id` → `exploration_records` · `detected_by_implementation_id` → `test_implementations` (la prueba que se re-ejecuta para verificar) · `detected_in_workflow_id` · `detected_environment_id` · `detected_at` · `duplicate_of_id` → `defects` · `verifications` JSON (cada re-ejecución: ejecución, si pasó, cuándo y quién). Implementado en E6.4a (migración 0015); el código lo da el contador `DEF` del proyecto.

### trace_links
`id` R · `project_id` R · `link_type` R (VERIFIES, IMPLEMENTS, EXECUTES, DETECTED_IN, DERIVED_FROM, DEPENDS_ON) · `source_type` R · `source_id` R · `source_version` · `target_type` R · `target_id` R · `target_version` · `origin` D `EXPLICIT` (EXPLICIT, DERIVED, MIGRATED) · `created_by` R · `created_at` R. Único: origen + destino + tipo.

### artifact_versions
`id` R · `artifact_type` R · `artifact_id` R · `version` R · `snapshot` JSON R (el agregado completo) · `change_summary` · `origin` R (USER, AGENT, MIGRATION) · `created_by` R · `created_at` R. Único: tipo + id + versión.

### field_schemas
`id` R (una fila por versión) · `project_id` (vacío = biblioteca global) · `artifact_type` R (REQUIREMENT, TEST_SPECIFICATION, DEFECT) · `key` R (p. ej. `user_story`; única entre los esquemas que ve un proyecto) · `name` R · `description` · `version` R · `status` D `ACTIVE` (ACTIVE, SUPERSEDED, ARCHIVED) · `is_builtin` D · `cloned_from` (`clave@versión`) · `definition` JSON R (campos: `field_id` estable entre versiones, `key`, `label`, tipo `AttributeType`, `required`, `length`, `allowed_values`, `item_type`, `properties` recursivas) · `capture_layout` JSON (árbol `Region`/`Element`; Q-013: parte del esquema) · `created_*`/`updated_*` R. Versiones (2026-11-27): mientras ningún registro usa la versión actual se edita en el sitio; si alguno la usa, guardar crea la siguiente y la anterior queda SUPERSEDED. Los incorporados («Requisito», «Historia de usuario») son globales, de solo lectura y se clonan para adaptarlos.

`ArtifactType` es una enumeración del código (REQUIREMENT, ACCEPTANCE_CRITERION, TEST_SPECIFICATION, TEST_STEP, TEST_IMPLEMENTATION, DEFECT, TEST_PLAN…), no una tabla.

### actors
`id` R · `kind` R (HUMAN, AGENT, SERVICE, AUTOMATION) · `display_name` R · `email` · `auth_method` (PASSWORD, WINDOWS, TOKEN, NONE) · `password_hash` · `windows_username` · `status` D `ACTIVE` · `created_at` R.

### agent_runs
`id` R · `project_id` · `agent_actor_id` R → `actors` · `initiated_by` → `actors` · `context_type` / `context_id` (artefacto sobre el que se trabaja) · `model_connector_id` → `connectors` · `status` R · `messages` JSON (sin secretos) · `tokens_in` · `tokens_out` · `cost` · `correlation_id` R · `started_at` R · `finished_at`.

### assistant_threads
`id` R · `owner_id` R (la persona) · `project_id` R · `subject_type` R (REQUIREMENT, TEST_SPECIFICATION, TEST_IMPLEMENTATION) · `subject_id` R · `remembers` D true · `turns` JSON D `[]` (`{who: user|assistant, text}`, los últimos 500) · `revision` D 1 · `created_at` R · `updated_at` R. Único: persona + artefacto. *(CR-29, migración 0025)*

### audit_events
`id` R · `occurred_at` R · `actor_id` R · `capability_id` R (p. ej. `requirements.create`) · `project_id` (2026-11-26: para listar la auditoría de un proyecto) · `artifact_type` · `artifact_id` · `artifact_version` · `outcome` R (SUCCESS, DENIED, ERROR) · `correlation_id` R · `details` JSON (sin secretos). Solo inserción.

### connectors
`id` R · `kind` R (STORAGE, MODEL, ISSUE_TRACKER, MCP_SERVER, BROWSER) · `provider` R (p. ej. `azure_foundry`, `ollama`, `azure_sql`, `azure_devops`, `jira`) · `name` R · `endpoint` (otra URL base) · `secret_ref` (el NOMBRE del secreto del almacén del sistema) · `settings` JSON (por proveedor: `organization`; `site_url`, `email`; modelo, timeout…) · `is_local` R · `created_*`/`updated_*` R. Implementado para gestores de defectos en E6.4b (migración 0016).

### connectivity_policies
`id` R · `scope` R (INSTALLATION, PROJECT) · `project_id` (si el alcance es proyecto) · `connector_id` R · `allowed` R · `data_policy` JSON (qué puede salir hacia el conector: `evidence`) · `settings` JSON (de un proyecto: `defect_destination`, `target` —el proyecto de Azure DevOps o la clave de Jira—, `work_item_type`) · `updated_by` R · `updated_at` R. Regla: una política de proyecto solo puede restringir la de la instalación. Crear un conector crea su política de instalación. La política de un proyecto es una conexión suya: puede tener varias (una por gestor y proyecto de allá) y una sola recibe los defectos.

## 4. Resto del catálogo v1

Mismas convenciones del §1. Estas tablas no entran en el primer corte, pero quedan definidas para que agregarlas no cambie nada de lo ya construido.

### Proyecto y objeto de prueba

**features** — `id` R · `project_id` R · `code` R · `title` R · `description` · `external_refs` JSON D `[]` · `lifecycle_status` D · `revision` D · `created_*`/`updated_*` R.

**sequences** — `id` R · `project_id` → `projects` (vacío: el `{{seq}}` de la instalación, uno solo) · `name` R · `name_key` R (único con el proyecto) · `next_value` D 1 · `step` D 1 · `format` D vacío (p. ej. `FAC-{n:04}`) · `revision` D 1 · `created_*`/`updated_*` R.

**ConversationContract** *(VO, sin tabla)* — vive en `test_items.definition` cuando `kind = BOT`: `{method, path, message_path, reply_path, options_path, thread_request_path, thread_response_path}`.

### Diseño de pruebas

**test_suites** *(base común +)* — `environment_id` → `environments` (por defecto) · `on_failure` D `CONTINUE` (STOP, CONTINUE) · `retries` D 0 · `retry_delay_s` D 0.

**test_suite_items** — `id` R · `suite_id` R · `position` R · `member_type` R (IMPLEMENTATION, WORKFLOW) · `member_id` R · `enabled` D `true`.

**test_plans** *(base común +)* — `objective` · `environment_id` → `environments` · `starts_on` · `ends_on`.

**test_plan_suites** *(relación)* — `plan_id` R · `suite_id` R · `position` R.

### Materialización

**test_workflows** *(base común +)* — `environment_id` (por defecto) · `on_failure` D `STOP` · `retries` D 0 · `retry_delay_s` D 0 · `variables` JSON D `[]` · `draws` JSON D `[]` (`DatasetDraw`: `{alias, dataset_id}`, una fila al azar por corrida; en la v1 se referenciaba por **nombre**, aquí por id).

**workflow_steps** — `id` R · `workflow_id` R · `position` R · `alias` R (único en el flujo) · `implementation_id` R → `test_implementations` · `environment_id` (si cambia de ambiente en este paso) · `enrichment` JSON D `[]` (`EnrichmentRule`: `{action, target, path, source: {type, value}}`; acciones SET, REMOVE, MERGE; destinos BODY, HEADERS, QUERY, PATH; orígenes LITERAL, STEP, VAR, TEMPLATE).

### Ejecución

**datasets** — `id` R · `project_id` R · `name` R · `name_key` R (único con el proyecto) · `columns` JSON R (sus nombres, en orden; todo valor es texto) · `revision` D · `created_*`/`updated_*` R.

**dataset_rows** — `id` R · `dataset_id` R · `position` R · `data` JSON R (`{columna: valor}`). Fila con identidad propia: la corrida de un flujo registra qué fila usó cada sorteo.

**schedules** — `id` R · `project_id` R · `target_type` R (SUITE, WORKFLOW, PLAN) · `target_id` R · `environment_id` · `frequency` R (ONCE, INTERVAL, DAILY, WEEKLY) · `run_at` · `time_of_day` · `weekday` · `interval_minutes` · `timezone` R · `missed_policy` D `SKIP` (SKIP, RUN_ONCE) · `enabled` D `true` · `next_run_at` · `last_triggered_at` · `last_run_id` → `test_runs` · `created_*`/`updated_*` R.

### Defectos

**defect_dispatches** — `id` R · `defect_id` R (se borra con su defecto) · `connector_id` R → `connectors` · `target` R · `status` D `PENDING` (PENDING, SENT, FAILED, SYNCED) · `external_id` · `external_url` · `external_status` (el nombre del estado en el gestor) · `external_category` (open, resolved, done, removed) · `linked` (vinculado a uno que ya existía) · `error` · `dispatched_by` R · `dispatched_at` R · `last_synced_at`. Implementado en E6.4b.

### Exploración

**exploration_sessions** — `id` R · `scope` D `USER` (USER, PROJECT) · `owner_id` R → `actors` · `project_id` (opcional si `scope = USER`; requerido si `scope = PROJECT`) · `kind` R (HTTP, UI, CONVERSATION) · `title` · `environment_id` · `test_item_id` · `status` D `OPEN` (OPEN, CLOSED) · `started_at` R · `last_activity_at`. Alcance doble (2026-11-26): **USER** por defecto, visible solo para su dueño, como en la v1; **PROJECT**, visible para el proyecto e incluido en su exportación. Una sesión personal se puede compartir al proyecto. Promover a un artefacto formal exige un proyecto, porque el artefacto vive en él.

**exploration_records** — `id` R · `session_id` R · `position` R · `occurred_at` R · `request` JSON R (con secretos ocultos) · `response` JSON (recortado) · `summary` JSON (código, duración) · `starred` D `false` · `note`. Lo promovido se enlaza con `TraceLink` `DERIVED_FROM`.

**exploration_collections** (E6.2b-2f) — `id` R · `scope` D `USER` (USER, PROJECT) · `owner_id` R → `actors` · `project_id` (opcional si `scope = USER`; requerido si `scope = PROJECT`) · `title` R · `description` · `created_at` R · `updated_at` R · `attributes` JSON. El segundo nivel de permanencia: lo que alguien guarda para tenerlo a mano sin que sea una prueba del proyecto; nunca cuenta.

**exploration_collection_items** — `id` R · `collection_id` R (se borra con su colección) · `position` R · `kind` R (HTTP, UI, CONVERSATION) · `title` R · `request` JSON R (lo que se vuelve a ejecutar) · `response` JSON (la respuesta fijada, recortada; vacía si no se fijó) · `summary` JSON · `note` · `source_record_id` (el registro del historial de donde vino) · `converted_to` (la prueba en que se convirtió) · `created_by` R · `created_at` R · `updated_at` R.

**conversation_explorations** — `id` R · `project_id` R · `implementation_id` R único (la conversación guardada) · `instructions` · `data_goals` JSON D `[]` · `revision` D 1 · `created_*`/`updated_*` R. *(CR-29, migración 0025)*

**conversation_nodes** — `id` R · `exploration_id` R (se borra con él) · `parent_id` → `conversation_nodes` · `position` R · `message` R · `chosen_option` · `bot_reply` · `options_offered` JSON D `[]` · `workflow_id` (el flujo cuyo recorrido termina ahí). Las ramas pendientes se calculan (opciones ofrecidas sin hijo).

**contract_explorations** — `id` R · `project_id` R · `test_item_id` R · `api_contract_id` R → `api_contracts` · `include_writes` D `false` · `status` R · `test_run_id` → `test_runs` · `summary` JSON · `started_at` · `finished_at`.

**exploration_findings** — `id` R · `source_type` R (CONTRACT_EXPLORATION, SESSION, OBSERVER) · `source_id` R · `kind` R (FAILURE, CONTRACT_MISMATCH, DRIFT, NOTE) · `title` R · `detail` JSON · `severity` · `status` D `OPEN` (OPEN, PROMOTED, DISMISSED) · `created_at` R.

**taps** — `id` R · `project_id` R · `test_item_id` R · `name` R · `listen_port` R · `target_url` R · `owner` · `enabled` D `true` · `created_*`/`updated_*` R.

**observed_interfaces** — `id` R (determinista: proyecto + objeto + método + ruta) · `project_id` R · `test_item_id` R (en la v1, el módulo por **nombre**) · `method` R · `path_template` R · `origin` R (TAP, RUN) · `request_shape` JSON · `response_shapes` JSON · `samples` JSON (enmascarados, acotados) · `counters` JSON · `baseline` JSON (`InterfaceBaseline`: `{snapshot, frozen_at, frozen_by}`) · `first_seen_at` R · `last_seen_at` R.

**drift_events** — `id` R · `interface_id` R · `detected_at` R · `kind` R (NEW_FIELD, TYPE_CHANGE, MISSING_REQUIRED, NEW_STATUS) · `path` · `detail` JSON · `acknowledged` D `false`.

### Representación

**CaptureLayout** *(sin tabla en la v1)* — `field_schemas.capture_layout` (Q-013).

**document_templates** — `id` R · `project_id` (vacío = global) · `name` R · `target` R (tipo de artefacto o tipo de reporte) · `version` R · `status` D `DRAFT` · `is_builtin` D · `cloned_from` · `schema_refs` JSON D `[]` (esquemas cuyos campos usa) · `created_*`/`updated_*` R.

**template_regions** — `id` R · `template_id` R · `name` R (HEADER, BODY, FOOTER). Único: plantilla + nombre.

**template_elements** — `id` R · `region_id` R · `parent_id` → `template_elements` · `position` R · `kind` R (CONTAINER, LINE, TABLE, TEXT, IMAGE, LIST, CHECKLIST, FIELD, REPEAT, RELATED) · `is_composite` R · `name` · `attributes` JSON R (validado por `ELEMENT_SCHEMA`). Es el diseño de la v1, que se conserva.

**ReportType** *(catálogo en el código)* — el de `report_catalog`.

**reports** — `id` R · `project_id` R · `report_type` R · `template_id` → `document_templates` · `template_version` · `title` R · `format` R (HTML, PDF, DOCX, MD) · `scope` JSON (filtros y artefactos incluidos) · `storage_path` R · `sha256` R · `size_bytes` · `generated_by` R · `generated_at` R. Documento conservado como evidencia.

### Gobierno

**access_tokens** — `id` R · `actor_id` R · `name` R · `token_hash` R (nunca el token) · `scopes` JSON D `[]` (capacidades permitidas) · `created_at` R · `expires_at` · `last_used_at` · `revoked_at`.

**agents** — `id` R · `actor_id` R → `actors` (un agente es un actor) · `name` R · `description` · `model_connector_id` → `connectors` · `instructions_ref` (versión del prompt o skill) · `allowed_capabilities` JSON D `[]` · `autonomy_level` D `PROPOSE` (READ_ONLY, PROPOSE, ACT_REVERSIBLE, ACT_WITH_APPROVAL) · `status` D · `version` D 1 · `created_*`/`updated_*` R.

**change_proposals** — `id` R · `project_id` R · `proposed_by` R → `actors` · `agent_run_id` → `agent_runs` · `capability_id` R · `target_type` R · `target_id` · `target_version` · `proposed_change` JSON R · `rationale` · `status` D `PENDING` (PENDING, APPROVED, REJECTED, APPLIED, EXPIRED) · `created_at` R · `decided_at`.

**approvals** — `id` R · `proposal_id` R · `decided_by` R → `actors` · `decision` R (APPROVE, REJECT) · `comment` · `decided_at` R.

## 5. Cobertura de las 65 entidades

| Entidad | Dónde queda |
|---|---|
| `Project` | projects |
| `Feature` | features |
| `Sequence` | sequences |
| `TestItem` | test_items |
| `ApiContract` | api_contracts |
| `ConversationContract` | test_items.definition |
| `Requirement` | requirements |
| `AcceptanceCriterion` | acceptance_criteria |
| `TestSpecification` | test_specifications |
| `TestStep` | test_steps |
| `TestSuite` | test_suites |
| `TestSuiteItem` | test_suite_items |
| `TestPlan` | test_plans (+ test_plan_suites) |
| `TestImplementation` | test_implementations |
| `ImplementationStep` | implementation_steps |
| `Assertion` | implementation_steps.assertions |
| `AssertionType` | catálogo en código |
| `ExtractionRule` | implementation_steps.extractions |
| `TestWorkflow` | test_workflows |
| `WorkflowStep` | workflow_steps |
| `EnrichmentRule` | workflow_steps.enrichment |
| `DatasetDraw` | test_workflows.draws |
| `Environment` | environments |
| `AuthProfile` | environments.auth |
| `Variable` | environments.variables / test_workflows.variables |
| `SecretRef` | environments.auth.secret_ref, connectors.auth |
| `Dataset` | datasets (+ dataset_rows) |
| `TestRun` | test_runs |
| `TestExecution` | test_executions |
| `EffectiveConfiguration` | test_executions.effective_configuration |
| `StepExecution` | step_executions |
| `TestResult` | execution_status + outcome |
| `Evaluation` | evaluations |
| `Evidence` | evidence |
| `Schedule` | schedules |
| `Defect` | defects |
| `FailureBrief` | defects.failure_brief |
| `DefectDispatch` | defect_dispatches |
| `TraceLink` | trace_links |
| `ArtifactVersion` | artifact_versions |
| `ExplorationSession` | exploration_sessions |
| `ExplorationRecord` | exploration_records |
| `Collection` | exploration_collections |
| `CollectionItem` | exploration_collection_items |
| `ConversationExploration` | conversation_explorations |
| `ConversationNode` | conversation_nodes |
| `ContractExploration` | contract_explorations |
| `ExplorationFinding` | exploration_findings |
| `Tap` | taps |
| `ObservedInterface` | observed_interfaces |
| `InterfaceBaseline` | observed_interfaces.baseline |
| `DriftEvent` | drift_events |
| `ArtifactType` | enumeración en código |
| `FieldSchema` | field_schemas |
| `CaptureLayout` | field_schemas.capture_layout |
| `DocumentTemplate` | document_templates (+ template_regions, template_elements) |
| `ReportType` | catálogo en código |
| `Report` | reports |
| `Actor` | actors |
| `AccessToken` | access_tokens |
| `Agent` | agents |
| `AgentRun` | agent_runs |
| `AssistantThread` | assistant_threads |
| `ChangeProposal` | change_proposals |
| `Approval` | approvals |
| `AuditEvent` | audit_events |
| `Connector` | connectors |
| `ConnectivityPolicy` | connectivity_policies |

## 6. Preguntas abiertas

- Si `test_items.definition` necesita columnas tipadas para buscar por método y ruta (operaciones de API) cuando el catálogo crezca.
- Retención de `step_executions.request/response` y de la evidencia (tamaño en disco).
