# Contraste objetivo ↔ v1 y matriz de brechas

| | |
|---|---|
| **Propósito** | Cruzar el modelo objetivo ([domain-model.md](domain-model.md)) con la evidencia ([current-state-inventory.md](current-state-inventory.md)) y clasificar cada activo. |
| **Alcance** | §1–§3: catálogo de conceptos y modelo de representación (plantillas). Faltan funcionalidades, motores e IA. |
| **Estado** | `DRAFT v0` — el catálogo y las clasificaciones son **propuestas**. |

Leyenda de veredictos: **KEEP** conservar · **ENCAPSULATE** conservar detrás de un contrato · **REFACTOR** misma idea, mejor estructura · **REDESIGN** cambia el modelo conceptual · **NEW** no existe · **REMOVE** sobra.

## 1. Catálogo de conceptos objetivo vs v1

Tipo DDD: **AR** = raíz de agregado · **E** = entidad interna del agregado · **VO** = objeto de valor · **P** = proyección derivada · **C** = configuración/catálogo.

### 1.1 Contexto del proyecto y del objeto de prueba

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `Project` | AR | `projects` | REFACTOR | Converge. Prefijos/contadores de códigos y plantillas por defecto son configuración del proyecto, no de cada artefacto. |
| `Feature` | AR | `features` | KEEP | Dimensión de negocio; ya tiene `external_ref`. |
| `TestItem` (objeto de prueba) | AR | `modules` («Componentes») + `operations[]` embebidas + `module_groups` («Módulos») | REDESIGN | Es el concepto correcto (A1), pero partido en dos tablas con nombres cruzados. La operación OpenAPI debería ser un `TestItem` hijo (API → operación), no un JSON embebido. |
| `ApiContract` | VO | `modules.source_spec` | ENCAPSULATE | El OpenAPI importado describe un `TestItem`; también alimenta `where_to_look` de `ltw.failure/1`. |

### 1.2 Especificación

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `Requirement` | AR | `user_stories` | REDESIGN | Hoy el formato **es** la entidad: `as_a/i_want/so_that/business_rules/risks…` como columnas. En el objetivo, una historia de usuario es un `Requirement` con un esquema de formato (§2). |
| `AcceptanceCriterion` | E (dentro de `Requirement`) | `user_stories.criteria[]` | KEEP | **Ya converge**: embebido pero con id estable y `code` propio. Es justo lo que pide el objetivo. |
| Dependencia entre requisitos | VO/vínculo | `depends_on[]` | REFACTOR | Pasa a ser un vínculo tipado de trazabilidad. |
| `Need` | ? | — | abierta | Q-003. |

### 1.3 Diseño de pruebas

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `TestSpecification` | AR | `test_case_specs` | REFACTOR | Conceptos correctos; fallan `story_id` N:1 (debe ser N:M, A5) y `status` que mezcla autoría y automatización (A4). |
| `TestStep` | E | `test_case_specs.steps[]` | REDESIGN | Sin id: identidad por posición. Además lleva `technical{}` (método, path, aserciones…), que es materialización dentro de la especificación. |
| `TestSuite` (selección para ejecutar) | AR | `suite_groups` («Suites») | REFACTOR | El nombre coincide con el objetivo, pero la tabla `suites` es otra cosa (flujos). |
| `TestPlan` | AR | — | NEW (diferido) | Solo si el uso diario lo pide (P10). |

### 1.4 Materialización de la prueba

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `TestImplementation` | AR | `cases` (api/ui) | REDESIGN | Los casos ejecutables **son** implementaciones, pero sin referencia a la especificación ni a su versión; el vínculo va por `linked_case_id` o por `materialized_from = "TC-031#2"`. |
| `ImplementationStep` | E | `cases.steps[]` (UI), `technical{}` del paso de spec | REDESIGN | Debe ligarse a `TestStep` por id, no por índice. |
| `TestWorkflow` | AR (variante de implementación compuesta) | `suites` («Flujos») | KEEP + rename | El motor de flujos (cambio de ambiente por paso, `enrich`) es un activo valioso. Conceptualmente es una implementación que compone otras. |
| `Environment` | AR | `environments` | KEEP | Converge; secretos por nombre. |
| `SecretRef` | VO | nombres de secreto + keyring | KEEP | Activo de seguridad sólido. |
| `Dataset` | AR | `datasets` | REFACTOR | Converge, pero se referencia por **nombre**. |

### 1.5 Ejecución y evaluación

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `TestRun` (envoltorio de una ejecución solicitada o programada) | AR | `runs` type suite/suite_group | REFACTOR | Hoy comparte tabla con las ejecuciones individuales y con capturas. |
| `TestExecution` | E del `TestRun` | `runs` type api/ui | REFACTOR | `case_snapshot` ya permite reinterpretar la historia (bien); falta la versión de la especificación cubierta. |
| `Evaluation` | VO | `runs.assertions` | KEEP | Determinista. La evaluación semántica (LLM) debe ser otro tipo, no mezclarse. |
| `Evidence` | E | archivos screenshot/trace/video + nombres en el run | REFACTOR | Necesita identidad propia para referenciarla desde un defecto. |
| `Schedule` | AR | `schedules` | KEEP | |

### 1.6 Defectos

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `Defect` | AR | **no existe** | NEW | Brecha principal del ciclo. Semilla: `ltw.failure/1` ya es un *brief* autosuficiente de fallo (request, response, diagnóstico, dónde mirar, repro). |
| `DefectDispatch` | E | `integrations` (solo configuración Jira/Azure DevOps) | NEW | La conexión existe; la entrega y el reflejo de estado no. |

### 1.7 Trazabilidad

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `TraceLink` (vínculo tipado N:M) | E | `criteria_ids`, `story_id`, `linked_case_id`, `materialized_from`, `suites.case_ids` | REDESIGN | La trazabilidad existe, pero está dispersa en cinco mecanismos distintos, uno de ellos por convención de texto. |
| `Coverage` | P | cálculo en `core.py:783-794` | REFACTOR | Debe ser proyección sobre `TraceLink`, no una cascada de reglas. |

### 1.8 Representación (plantillas) — ver §2

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto |
|---|---|---|---|
| `ArtifactType` | C (enum del núcleo) | `Category` | REDESIGN |
| `FieldSchema` (versionado) | AR | `Template.list_attributes` + `Attribute` | REFACTOR (conservar `Attribute`) |
| `CaptureLayout` | AR o parte de `FieldSchema` | `body` de plantilla INPUT (grupos → pestañas) | REFACTOR |
| `DocumentTemplate` | AR | `Template` OUTPUT + `Region` + `Element` + `ELEMENT_SCHEMA` | KEEP |
| `ExternalAttribute` | — | `list_external_attributes` / `linked_story_fields` | REPLACE (por `TraceLink` + elemento `RELATED`) |
| Valores del artefacto | VO (`attributes` validado) | columnas fijas + `custom_fields{}` | REDESIGN |

### 1.9 Gobierno, IA y soporte

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `Actor` | AR | `users` (solo humanos) + `created_by`/`executed_by`/`source` como texto | REDESIGN | Un agente debe ser un `Actor` igual que una persona. |
| `ModelProfile` | — | `llm_profiles` | REPLACE | Un modelo de IA es un `Connector` de tipo `MODEL` (CR-25). |
| `Agent`, `AgentRun`, `AgentAction` | AR/E | hilos de `assistant_memory`, `chat_session` dentro de `cases` | NEW | Hoy la memoria conversacional vive pegada a un caso. |
| `ChangeProposal`, `Approval` | AR | — | NEW | |
| `Connector` + `ConnectivityPolicy` | AR + C | `storage_config`, `llm_profiles` (`allow_cloud`), `integrations` | REDESIGN | La v1 ya tiene las piezas, pero dispersas y con un único interruptor para toda la nube. Ver technology-stack.md §4. |
| `AuditEvent` | E | logs JSON-lines (`app/logs.py`) | REFACTOR | Existe como log técnico, no como hecho de dominio. |

### 1.10 Exploración y descubrimiento (contexto diferenciador, aportado por la v1)

No estaba en el modelo objetivo; la v1 lo aporta y se eleva a **contexto propio del núcleo** (ver [domain-model.md](domain-model.md) §4). Corrige la clasificación anterior, que dejaba el laboratorio fuera del dominio.

| Concepto objetivo | Tipo | Equivalente v1 | Veredicto | Motivo |
|---|---|---|---|---|
| `ExplorationSession` + `ExplorationRecord` | AR + E | `lab_history` + borrador (`app/workspace.py`) | REFACTOR | Ya convierte un borrador en caso (`build_case`, `workspace.py:84`) y compara respuestas (`diff_bodies`). Falta: el alcance doble, usuario (por defecto, como hoy) y proyecto (aprobado 2026-11-26), y promover también a especificación y a defecto. |
| `ObservedInterface` + `DriftEvent` | AR + E | `interfaces`, `taps` (`app/observer.py`) | ENCAPSULATE | Aprende el esquema real, congela línea base, detecta drift y compara con OpenAPI. Debe alimentar `TestItem` y el análisis de impacto sobre `TraceLink`. Hoy referencia el módulo por nombre. |
| `ContractExploration` | AR | `app/explorer.py` | ENCAPSULATE | Exploración automática guiada por el contrato; el LLM solo es opcional para cuerpos de escritura. Produce implementaciones y un informe. |
| `ConversationExploration` (árbol) | AR | `exploration_trees` | REFACTOR | Hoy cuelga 1:1 de un caso; debería ser una exploración que **produce** rutas (`TestWorkflow`), no un anexo del caso. |

## 2. Modelo de representación (plantillas)

![Capas de representación](diagrams/representation-layers-v0.svg)

### 2.1 Qué ya está bien diseñado (conservar)

- **`Attribute` + `AttributeType`**: tipos primitivos universales, independientes del widget; composición recursiva (`DICTIONARY`, `ARRAY` de `DICTIONARY`); `required`, `allowed_values`. Es la base correcta del esquema de campos.
- **`Element` / `ElementSlot` / `ELEMENT_SCHEMA`**: un nodo discriminado por `kind`, posición separada del elemento, *content model* en un registro único. Es el mejor diseño del repositorio para la plantilla documental.
- **`Region`** con tres ranuras fijas, y **`Category.code`** estable para las categorías del sistema.
- Persistencia tipada con `REFERENCES`: el patrón que el resto del dominio debería seguir.

### 2.2 Por qué «se quedó corto»

| # | Hecho (v1) | Consecuencia |
|---|---|---|
| T1 | `Template` mezcla tres responsabilidades: **qué campos existen** (`list_attributes`), **cómo se capturan** (cuerpo INPUT) y **cómo se presentan** (regiones OUTPUT). `MIXED` es el síntoma. | Cambiar el formulario puede cambiar el esquema; un reporte no puede reutilizar el esquema de otra plantilla sin `ExternalAttribute`. |
| T2 | `Category` combina tipos de artefacto (*Historia de usuario*, *Caso de prueba*) con tipos de documento (*Reporte*, *Matriz*, *Evidencia*) y está nombrada por **formato**, no por concepto. | La plantilla define la entidad, en lugar de definir **un formato** de la entidad. |
| T3 | Los valores van en columnas fijas + `custom_fields{}` sin validar; el tipo va implícito en la forma del valor. | No hay invariantes ni consultas por campo; la IA no tiene un contrato para generar datos válidos. |
| T4 | El registro guarda `input_template_id`, pero no su **versión**; un cambio de plantilla solo deja un aviso. | No se puede reinterpretar un registro histórico ni migrar valores de forma controlada. |
| T5 | `field_key` es a la vez identidad y nombre; renombrar = borrar + crear. | Los valores quedan huérfanos al renombrar. |
| T6 | `ExternalAttribute` acopla plantillas entre sí para mostrar datos de otra entidad. | La relación de negocio (caso ↔ historia) se esconde en la plantilla en vez de vivir en la trazabilidad. |
| T7 | Tres almacenes (`spec_templates`, `report_layouts`, `templates`) con la fuente de verdad partida por campo; Azure SQL no soporta las tablas tipadas. | Riesgo de inconsistencia; las plantillas clásicas ya no se pueden editar. |

### 2.3 Propuesta: núcleo tipado + formato como esquema versionado

1. **El núcleo de cada artefacto es tipado y fijo**: identidad, `code`, título, estados, relaciones y versión (`Requirement`, `TestSpecification`, `Defect`…). Las invariantes viven aquí.
2. **El formato es un `FieldSchema` versionado** que extiende ese núcleo con atributos propios. *Historia de usuario (INVEST)*, *Caso de uso* o *Caso de prueba (ISTQB)* son esquemas para un `ArtifactType`. En consecuencia, `RequirementFormat` y `TestFormat` dejan de ser enumeraciones cerradas y pasan a ser **catálogos de esquemas**: los del sistema son builtin y los del usuario se crean sin tocar código (filosofía FEID: configuración por metadatos).
3. **Cada campo tiene un id estable** distinto de su `field_key` (renombrar no rompe nada) y puede declarar un **vínculo semántico** con el núcleo (p. ej. este campo «Título» *es* `title`).
4. **La instancia guarda `schema_id + schema_version` y `attributes`**, validados contra esa versión. Si el esquema cambia, el artefacto conserva su versión hasta que se migre de forma explícita (humano o agente, mediante una propuesta de cambio).
5. **La disposición de captura** (secciones y pestañas) y **la plantilla documental** (`Region`/`Element`) **referencian** campos del esquema; no los declaran.
6. **Los datos de otra entidad** se muestran recorriendo `TraceLink` con un elemento `RELATED`, no copiando atributos entre plantillas.

Abierta: si `CaptureLayout` es un agregado propio o una parte del `FieldSchema` (Q-013).
