# Modelo de dominio — LTW 2.0

| | |
|---|---|
| **Propósito** | Modelo conceptual objetivo (deber ser): zonas del ciclo, catálogo de conceptos y su clasificación DDD. |
| **Alcance** | Conceptos y relaciones. Los campos, invariantes y ciclos de vida se detallan concepto por concepto en iteraciones siguientes. |
| **Estado** | `DRAFT v0` — la estructura de zonas y los ajustes A1–A6 están **aprobados por el propietario** (2026-11-26); el contexto de exploración (§4) también está aprobado; el catálogo de entidades v1 (§3) también está aprobado. |
| **Relacionado** | [Master Project Context](00-master-project-context.md) · [open-questions.md](open-questions.md) · [gap-matrix.md](gap-matrix.md) |

## 1. Modelo conceptual consolidado

Partió de la propuesta inicial del asistente anterior (requisito ≠ representación, criterios con identidad, especificación ≠ implementación, trazabilidad N:M, ejes de estado separados) y se ajustó a la frontera de alcance (§2.1 del documento rector).

![Modelo conceptual consolidado](diagrams/conceptual-model-v0.svg)

La re-ejecución que verifica una corrección externa es una `TestExecution` más, dentro del alcance.

## 2. Ajustes aprobados sobre la propuesta inicial

| ID | Ajuste | Cierra |
|---|---|---|
| A1 | No hay `ImplementationArtifact` ni contexto *Implementation Management*. El sistema bajo prueba se **referencia** como `TestItem`; «materialización» significa solo materializar la prueba. | Q-007 |
| A2 | **Baja fricción (P10)**: solo identidad y título son obligatorios; el resto tiene valor por defecto y se enriquece después (humano o agente). | P10 |
| A3 | `EPIC`/`FEATURE` salen de `RequirementFormat`; la jerarquía es `parent` + catálogo configurable de niveles. | Q-008 |
| A4 | `execution_mode` y `EXECUTABLE_SCRIPT` pertenecen a `TestImplementation`; «está automatizada» es derivado. | Q-009 |
| A5 | Si una prueba se enlaza a un criterio, el enlace con el requisito se **deriva**; enlace directo al requisito solo sin criterios. | Q-010 |
| A6 | Los agentes son un cliente más de los casos de uso (como NiceGUI/API/CLI), no una capa por encima. | Q-011 |
| A7 | El defecto se **entrega** (`DefectDispatch`) y su corrección se refleja; la verificación por re-ejecución queda dentro. | Q-012 |

## 3. Catálogo de entidades — versión 1 (aprobado 2026-11-26)

Rol: **AR** raíz de agregado · **E** entidad dentro de un agregado · **VO** objeto de valor · **C** catálogo o configuración. **Corte**: entra en el primer corte de punta a punta. La columna *Módulo* sigue [source-structure.md](source-structure.md).

### 3.1 Base común de todo artefacto

`id` (UUID, inmutable) · `project_id` · `code` (asignado por el servidor, único en el proyecto, inmutable) · `title` (único obligatorio, P10) · `version` · `lifecycle_status` · `schema_ref` + `attributes` (Q-014) · `created_by` / `updated_by` (`Actor`) · `created_at` / `updated_at` · `tags` · `external_refs`.

Enumeraciones transversales: `Priority` (CRITICAL, HIGH, MEDIUM, LOW) · `LifecycleStatus` (DRAFT, IN_REVIEW, APPROVED, ACTIVE, DEPRECATED, ARCHIVED; DRAFT por defecto, revisión opcional) · `ExecutionStatus` (PENDING, RUNNING, COMPLETED, CANCELLED, ERROR) · `TestOutcome` (PASSED, FAILED, BLOCKED, SKIPPED, INCONCLUSIVE) · `TestType` · `TestLevel` · `ExecutionMode` (en la implementación) · `TestItemKind`.

### 3.2 Entidades

| Módulo | Entidad | Rol | Qué es | Origen en la v1 | Corte |
|---|---|---|---|---|---|
| projects | `Project` | AR | Contenedor; prefijos de códigos y valores por defecto | `projects` | ✓ |
| projects | `Feature` | AR | Funcionalidad de negocio que agrupa requisitos | `features` | |
| projects | `Sequence` | AR | Consecutivo con nombre del proyecto (`{{seq:…}}`) y el de la instalación (`{{seq}}`) | `sequences` | |
| test_items | `TestItem` | AR | Lo que se prueba; jerárquico por `kind` (SYSTEM, COMPONENT, API_OPERATION, SCREEN, BOT, AGENT, MCP_SERVER…) | `module_groups`, `modules`, `operations[]` | ✓ |
| test_items | `ApiContract` | VO de TestItem | OpenAPI importado | `modules.source_spec` | |
| test_items | `ConversationContract` | VO de TestItem | Cómo se habla con un bot: rutas de mensaje, respuesta, opciones e hilo | `cases.chat` | |
| requirements | `Requirement` | AR | La necesidad, en cualquier formato; jerarquía por `parent_id` | `user_stories` | ✓ |
| requirements | `AcceptanceCriterion` | E | Condición verificable; «cumplido» es derivado | `user_stories.criteria[]` | ✓ |
| test_design | `TestSpecification` | AR | Cómo se verifica | `test_case_specs` | ✓ |
| test_design | `TestStep` | E | Acción + resultado esperado, con id estable | `test_case_specs.steps[]` | ✓ |
| test_design | `TestSuite` | AR | Lo que se ejecuta junto, con su política de fallo y el ambiente de sus casos sueltos (E6.3c-1) | `suite_groups` | ✓ |
| test_design | `TestSuiteItem` | E | Miembro: una implementación o un flujo, con orden | `suite_groups.members[]` | ✓ |
| test_design | `TestPlan` | AR | Ciclo planificado: suites, ambiente, fechas | — | |
| materialization | `TestImplementation` | AR | Materialización: MANUAL, HTTP, UI, CONVERSATION, AGENT, MCP. Puede ser suelta (solo título, P13) o apuntar a la especificación y la versión que implementa; una especificación admite varias, y la propia tiene id estable (A′, 2026-11-27) | `cases` | ✓ |
| materialization | `ImplementationStep` | E | Parte técnica de un paso (petición, acción UI o turno), ligada a un `TestStep` cuando implementa una especificación | `cases.steps[]`, `steps[].technical` | ✓ |
| materialization | `Assertion` | VO | Verificación determinista de un paso | `cases.assertions[]` | ✓ |
| materialization | `AssertionType` | C | Catálogo de tipos de aserción (26 en la v1) | `core.ASSERTION_TYPES` | ✓ |
| materialization | `ExtractionRule` | VO | Valor extraído de una respuesta para pasos siguientes | `cases.extract[]` | ✓ |
| materialization | `TestWorkflow` | AR | Implementación compuesta entre sistemas, con política de fallo, reintentos, variables y consecutivo propio; puede implementar un caso de prueba (el materializado desde sus pasos probados lo hace) | `suites` («Flujos») | ✓ |
| materialization | `WorkflowStep` | E | Implementación + alias + ambiente por paso | `suites.steps[]` | ✓ |
| materialization | `EnrichmentRule` | VO | Regla `set/remove/merge` con datos de pasos anteriores; se valida aquí y se aplica en `execution` | `suites.steps[].enrich` | ✓ |
| materialization | `DatasetDraw` | VO | Sorteo de filas de un dataset para un flujo | `suites.draws[]` | ✓ |
| execution | `Environment` | AR | Dónde se ejecuta | `environments` | ✓ |
| execution | `AuthProfile` | VO de Environment | Tipo de autenticación, secreto y renovación de token | `environments.auth` | ✓ |
| execution | `Variable` | VO | Variable con nombre de proyecto o ambiente | `environments.variables` | ✓ |
| execution | `SecretRef` | VO | Nombre de un secreto; nunca su valor | nombres + keyring | ✓ |
| execution | `Dataset` | AR | Datos de entrada | `datasets` | |
| execution | `TestRun` | AR | Ejecución solicitada o programada de un destino (implementación, flujo, suite, plan, selección o captura a mano); una corrida de suite contiene las de sus flujos (E6.3a) | `runs` (suite, suite_group) | ✓ |
| execution | `TestExecution` | E | Una implementación ejecutada dentro de una corrida (la suelta tiene la suya, con el mismo id); inmutable al terminar salvo anotaciones posteriores (veredicto). Lo que se prueba sin guardar no entra (decisión B de E6.3) | `runs` (api, ui, screenshot, video) | ✓ |
| execution | `EffectiveConfiguration` | VO | Copia exacta de lo ejecutado (versiones, ambiente, variables) | `runs.case_snapshot` | ✓ |
| execution | `StepExecution` | E | Resultado de cada paso o turno | `runs.steps[]`, `case_runs[]` | ✓ |
| execution | `TestResult` | VO | Estado + resultado + métricas | `runs.status` | ✓ |
| execution | `Evaluation` | E | Cada aserción evaluada, determinista o semántica | `runs.assertions` | ✓ |
| execution | `Evidence` | E | Captura, traza, video, petición/respuesta | archivos de `evidence/` | ✓ |
| execution | `Schedule` | AR | Cuándo corre un flujo solo: diario, días hábiles, semanal, una vez o cada N minutos, en su zona horaria; política para las ejecuciones perdidas (E6.3c-2) | `schedules` | ✓ |
| defects | `Defect` | AR | Desviación detectada, con evidencia | — | ✓ |
| defects | `FailureBrief` | VO | Informe autosuficiente del fallo | `ltw.failure/1` | ✓ |
| defects | `DefectDispatch` | E | Cada entrega a un sistema externo y su estado reflejado (E6.4b) | — | ✓ |
| traceability | `TraceLink` | AR | Vínculo tipado con versión de cada extremo | `criteria_ids`, `story_id`, `linked_case_id`, `materialized_from` | ✓ |
| traceability | `ArtifactVersion` | E | Copia inmutable de cada versión de un artefacto | — | ✓ |
| exploration | `ExplorationSession` | AR | Sesión libre: HTTP, UI (navegador) o conversación; personal (USER) por defecto, en un proyecto o suelta. La HTTP del banco de trabajo existe desde E6.2b-2a, la UI desde E6.2b-2c y la de conversación (un registro por turno en vivo) desde E6.2b-2d | `lab_history`, `cases.chat_session` | ✓ (HTTP, UI, conversación) |
| exploration | `ExplorationRecord` | E | Un intento o turno de la sesión: lo enviado, la respuesta recortada y un resumen; se conservan los últimos 300 sin estrella (E6.2b-2a). Es el primer nivel de permanencia: no cuenta | historial, mensajes | ✓ (HTTP, UI) |
| exploration | `Collection` | AR | Segundo nivel de permanencia (decisión del 2026-11-28): lo que alguien guarda para tenerlo a mano sin que sea una prueba del proyecto; personal (de quien la crea, en un proyecto o suelta) o compartida con el proyecto; nunca cuenta. Se exporta (Markdown, HTML, PDF, Word, brief) y sus elementos se convierten en prueba (E6.2b-2f) | — | ✓ |
| exploration | `CollectionItem` | E | Una petición, prueba UI o conversación reejecutable, con la respuesta fijada si se quiere y notas (la «página»); recuerda la prueba en que se convirtió | — | ✓ |
| exploration | `ConversationExploration` | AR | Mapa de caminos de una conversación guardada (CR-29) | `exploration_trees` | ✓ |
| exploration | `ConversationNode` | E | Mensaje, opción, respuesta, opciones ofrecidas, hijos (CR-29) | `exploration_trees.root` | ✓ |
| exploration | `ContractExploration` | AR | Exploración automática guiada por OpenAPI | `explorer.py` | |
| exploration | `ExplorationFinding` | E | Hallazgo promovible a defecto o implementación | informe del explorador | |
| exploration | `Tap` | AR | Proxy local que observa tráfico | `taps` | |
| exploration | `ObservedInterface` | AR | Esquema aprendido de una interfaz | `interfaces` | |
| exploration | `InterfaceBaseline` | VO | Línea base congelada | `interfaces.baseline` | |
| exploration | `DriftEvent` | E | Cambio detectado frente a la línea base | `interfaces.drift[]` | |
| representation | `ArtifactType` | C | Tipo de artefacto que admite esquemas | `categories` | ✓ |
| representation | `FieldSchema` | AR | Formato versionado (campos propios) | `Template.list_attributes`, `Attribute` | ✓ |
| representation | `CaptureLayout` | parte del esquema | Disposición del formulario, dentro de `FieldSchema` (Q-013, 2026-11-27) | cuerpo INPUT | ✓ |
| representation | `DocumentTemplate` | AR | Plantilla documental (`Region`/`Element`) | `templates`, `report_layouts` | |
| representation | `ReportType` | C | Tipos de reporte disponibles | `report_catalog` | |
| representation | `Report` | AR | Documento generado y conservado como evidencia | exportaciones | |
| governance | `Actor` | AR | Humano, agente, servicio o automatización | `users`, `created_by` | ✓ |
| governance | `AccessToken` | E de Actor | Credencial de acceso para API o agentes | `settings.agent_token` | |
| governance | `Agent` | AR | Configuración de un agente | — | |
| governance | `AgentRun` | AR | Ejecución de un agente por su cuenta | — | |
| governance | `AssistantThread` | AR | Lo que una persona habla con el asistente sobre un artefacto (CR-29) | `assistant_memory` | ✓ |
| governance | `ChangeProposal` | AR | Cambio propuesto pendiente de decisión | — | |
| governance | `Approval` | E | Decisión sobre una propuesta | — | |
| governance | `AuditEvent` | AR | Hecho auditable | `logs.py` | ✓ |
| governance | `Connector` | AR | Servicio externo: almacenamiento, modelo de IA, gestor de defectos, MCP | `storage_config`, `llm_profiles`, `integrations` | ✓ |
| governance | `ConnectivityPolicy` | C | Autorización por servicio y por proyecto (P12) | `allow_cloud` | ✓ |

### 3.3 Qué no es entidad (y dónde queda)

- **Grabador** (Codegen → pasos), **paquetes portables**, **configuración de equipo** y **reportes ejecutivos**: son capacidades, no entidades.
- **Preferencias de interfaz** (panel abierto, filtros): plataforma, no dominio.
- **Madurez del producto** (`entrypoints/web/shell/home/maturity.py`): contenido informativo de la aplicación.
- **Usuario**: es un `Actor` de tipo humano con sus credenciales; **perfil de IA** e **integración** Jira/Azure DevOps son `Connector` de distinto tipo.

### 3.4 Fuera de la versión 1

`Release` y la dimensión temporal, `Organization`/`Workspace`, `Need` (Q-003). Se agregan sin cambiar las identidades anteriores.

## 4. Exploración y descubrimiento (aprobado 2026-11-26)

El ciclo formal entra de arriba hacia abajo (requisito → especificación → implementación). El trabajo diario de un tester suele entrar **de abajo hacia arriba**: prueba a mano, observa, explora, y solo después formaliza. Este contexto es esa segunda puerta y es un **diferenciador del producto**.

![Exploración y descubrimiento](diagrams/exploration-context-v0.svg)

| Fuente | Qué descubre | Cómo entra al ciclo formal |
|---|---|---|
| Laboratorio | Comportamiento real de una petición, a mano | **Promover** a `TestImplementation`; **reportar** un `Defect` con la evidencia; **derivar** una `TestSpecification` |
| Observador de tráfico | Esquema real, línea base, drift, diferencias con OpenAPI | Descubre `TestItem`; un drift dispara **análisis de impacto** sobre la trazabilidad; una discrepancia de contrato puede **reportar** un defecto |
| Explorador de contratos | Operaciones seguras y extracciones a partir del OpenAPI | **Promover** las implementaciones generadas |
| Árbol conversacional | Rutas de un chatbot o agente | **Promover** rutas a `TestWorkflow` |

Reglas propuestas:

- Lo explorado **no es un artefacto formal** hasta que se promueve: no exige clasificación, código ni plantilla (P10).
- Promover crea el artefacto formal y un `TraceLink` de **origen** (`derived_from`) hacia el registro de exploración, para no perder de dónde salió.
- La promoción es una capacidad de negocio como cualquier otra: la puede hacer un humano o un agente (P5).
