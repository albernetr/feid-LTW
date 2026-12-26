# Inventario del estado actual (v1) — entidades persistidas

| | |
|---|---|
| **Propósito** | Pista de evidencia (ADR-0001): qué guarda hoy la v1 y cómo se relaciona. **Solo hechos**, sin propuestas de diseño. |
| **Alcance** | Entidades persistidas y modelo de plantillas. Funcionalidades, motores y capacidades de IA se inventarían después. |
| **Estado** | `DRAFT` — relevado el 2026-11-26 sobre `arquitecture-refactor` @ `5983560`. |
| **Relacionado** | [gap-matrix.md](gap-matrix.md) (contraste) |

## 1. Patrón de almacenamiento

- Todas las tablas genéricas son `(id TEXT PRIMARY KEY, payload TEXT NOT NULL)` con el registro completo en JSON (`app/core.py:141`). Azure SQL replica la forma y agrega `seq INT IDENTITY` (`app/azure_sql_backend.py:157`). No hay columnas tipadas ni FK reales: toda referencia es un id dentro del JSON.
- `TABLES` (portables: export/import/sync) en `core.py:64-65`; `ALL_TABLES` agrega settings, runs, taps, interfaces, lab_history, llm_profiles, sequences, users, exploration_trees (`core.py:66`).
- `save()` (`core.py:203`) asigna uuid4 y `updated_at`, con concurrencia optimista opcional (`expected_updated_at`). `list_project_items` filtra por `project_id` en Python (`core.py:185`).
- **Excepción**: el dominio de plantillas usa tablas tipadas con `REFERENCES` — `categories`, `templates`, `regions`, `elements` (`app/infrastructure/sqlite_repositories.py:71-120`). No soportado aún por el adaptador Azure SQL.

## 2. Entidades

| Tabla | Nombre en UI | Referencias | Estado(s) | Observaciones |
|---|---|---|---|---|
| projects | Proyecto | `default_templates{applies_to→template}` | `disabled` | Guarda prefijos y contadores de códigos HU/TC/CA (`core.py:1243-1280`) |
| module_groups | «Módulos» | project | — | Choque de nombres con `modules` |
| modules | «Componentes» | environment_ids[], module_group_ids[], project | development/qa/ready/production | Operaciones OpenAPI **embebidas** (`core.py:2290-2300`) |
| environments | Ambientes | project | — | Auth con **nombre** de secreto (keyring), nunca el valor |
| cases | Casos ejecutables (api/ui) | module, environment, project, `materialized_from = "TC-031#2"` | derivado de runs | `type` api\|ui con forma distinta por tipo |
| features | Funcionalidades | project, `external_ref` | — | |
| suites | «Flujos» | environment, case_ids[] **y** steps[].case_id, feature, `materialized_from` | derivado de runs | Pasos con `enrich`; datasets por **nombre** |
| suite_groups | «Suites» | members[{flow\|case}] | — | Choque de nombres con `suites` |
| schedules | Programaciones | suite, project | enabled; `last_outcome` texto libre | |
| datasets | Datasets | project | — | Filas embebidas; referenciado por nombre |
| integrations | Integraciones | project | — | Jira / Azure DevOps (config) |
| user_stories | Historias de usuario | feature, depends_on[], assigned_to, **input_template_id** | draft/ready/done (solo UI, `core.py:631`) | Campos de formato como columnas (as_a, i_want, so_that, business_rules, risks…) + `custom_fields{}` |
| ↳ criteria | Criterios | embebidos en la historia | pending/met | **id estable** (uid) + `code` (`core.py:648-667`) |
| test_case_specs | Casos de prueba | **story_id (N:1)**, criteria_ids[], feature, linked_case_id, **input_template_id** | draft/ready/**automated** | Estado mezcla autoría y automatización (`core.py:734,768-773`) |
| ↳ steps | Pasos | embebidos | `technical.last_run_status` | **Sin id: identidad por posición** (`core.py:871-886`) |
| spec_templates | Plantillas clásicas | project (None = global), cloned_from, linked_story_fields | — | `body` = árbol que mezcla campos y disposición |
| report_layouts | Diseños | input_template_ids[] | — | kind input/output/mixed; header/body/footer |
| runs | Ejecuciones | case, environment, suite, suite_group, project, `case_snapshot` | passed/failed/error/cancelled/skipped | Una tabla para api/ui/suite/suite_group/screenshot/video |
| exploration_trees | Árbol conversacional | case (1:1), suite por nodo | — | Árbol recursivo embebido |
| interfaces | Observador | módulo por **nombre** | derivado | Línea base, drift, muestras |
| taps | Observador | module, project | runtime | |
| lab_history | Laboratorio | por **autor**, no por proyecto | — | Fuera de export/sync |
| users | Usuarios | — | — | password/windows |
| llm_profiles | Perfiles LLM | — | — | Clave en keyring |
| settings, sequences | — | — | — | Clave-valor de infraestructura |

Fuera de la base principal: memoria del asistente (`assistant_memory.sqlite3` o JSON por hilo, `app/assistant_memory.py:28-112`), archivos de configuración y adjuntos de campos personalizados en `evidence/` (`core.py:1861-1871`).

## 3. Relaciones relevantes

- Criterio ↔ caso de prueba: `test_case_specs.criteria_ids` → ids de criterios embebidos (`core.py:709-716`).
- Caso de prueba → historia: `story_id` N:1; borrar la historia se bloquea si tiene casos (`core.py:639-641`).
- Caso de prueba → ejecutable por dos vías: `linked_case_id` manual (pone `automated`) o `materialize_spec_steps_as_flow` (`core.py:945-994`), que crea un `cases` por paso API (`TC#índice`) y un `suites`. Se dispara desde la página tras guardar (`app/pages/test_case_specs.py:646`).
- Cobertura calculada mirando primero `linked_case_id` y luego `materialized_from` (`core.py:783-794`).
- Códigos HU/TC/CA: `next_record_code` (`core.py:1269-1280`), solo si el proyecto tiene prefijo.

## 4. Modelo de plantillas

### 4.1 Dominio nuevo (`app/domain/`)

| Concepto | Qué es | Archivo |
|---|---|---|
| `Entity` | Raíz abstracta: id, name, description, timestamps, `version`, `entity_type` | `entity.py` |
| `Category` | Sección de negocio a la que apunta una plantilla; builtin con `code` estable | `category.py` |
| `Template` | `type` INPUT/OUTPUT/MIXED, `category`, regiones header/body/footer, `list_attributes`, `list_external_attributes`, status, project_id, cloned_from | `template.py` |
| `Attribute` | Campo declarado: `field_key`, `AttributeType` primitivo (STRING…DICTIONARY, FILE, JSON), required, allowed_values, `item_type`, `properties` recursivas | `attribute.py` |
| `ExternalAttribute` | Campos traídos de **otra** plantilla (generaliza `linked_story_fields`) | `attribute.py` |
| `Region` | Raíz HEADER/BODY/FOOTER de un árbol, propiedad de una plantilla | `region.py` |
| `Element` / `ElementSlot` | Nodo único discriminado por `kind` (CONTAINER, LINE, TABLE, TEXT, IMAGE, LIST, CHECKLIST, FIELD, REPEAT, RELATED); el slot guarda la posición | `element.py` |
| `ELEMENT_SCHEMA` | Content model por `kind` (atributos válidos, hijos, render) | `element_schema.py` |
| Puertos | `CategoryRepository`, `TemplateRepository`, `RegionRepository`, `FieldValueValidator`, `FieldCalculator` | `ports.py` |

Categorías builtin: Historia de usuario, Caso de prueba, Reporte, Suite, Caso ejecutable, Evidencia, Matriz de trazabilidad (`app/domain_bootstrap.py:35-43`).

### 4.2 Hechos sobre su uso

1. **Tres almacenes coexisten**: `spec_templates` y `report_layouts` (id+payload) y `templates/regions/elements` (tipadas). `sync_legacy_templates()` reconstruye `templates` desde las dos tablas viejas en cada carga, **salvo** `list_attributes`/`list_external_attributes`, cuya única fuente ya es la tabla nueva (`domain_bootstrap.py:169-222`). La fuente de verdad está partida por campo.
2. El contenido de `spec_templates` no se migra: su `Region` body queda vacía (`domain_bootstrap.py:196-198`). El catálogo aún enruta plantillas clásicas a una ruta borrada (mensaje del commit `5983560`).
3. Las historias y casos guardan `input_template_id` y sus valores en dos lugares: campos conocidos como claves de primer nivel (`KNOWN_STORY_FIELDS`/`KNOWN_TEST_CASE_FIELDS`, `core.py:1042-1050`) y el resto en `custom_fields{field_key: valor}`.
4. `custom_fields` **no se valida**: el tipo va implícito en la forma del valor; si la plantilla cambia, los valores se conservan y `_field_impact` solo registra un aviso (`core.py:1405-1441`, `1874-1885`). El registro no guarda qué **versión** de plantilla usó.
5. Renombrar un `field_key` equivale a borrar un campo y crear otro (`core.py:1406-1409`).
6. La plantilla de entrada por defecto se elige por heurística de claves (`as_a`/`i_want`/`so_that` vs `content`) cuando no hay una guardada ni por defecto (`app/pages/user_stories.py:547-554`).
