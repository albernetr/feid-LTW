# Catálogo de capacidades — primer corte

| | |
|---|---|
| **Propósito** | Las operaciones de negocio, su contrato y la cadena por la que pasan. Es la puerta única para pantallas, API, CLI, MCP y agentes (P5, P7). |
| **Alcance** | Las capacidades del primer corte de punta a punta, con IA. |
| **Estado** | **Aprobado** (2026-11-26) |
| **Relacionado** | [source-structure.md](source-structure.md) (`capabilities/`) · [data-model.md](data-model.md) · [domain-model.md](domain-model.md) |

## 1. Qué define una capacidad

| Elemento | Contenido |
|---|---|
| `id` | `<contexto>.<verbo>` en inglés, estable: `requirements.create`, `execution.runs.start` |
| Propósito | Una frase |
| Entrada / salida | Contratos Pydantic con JSON Schema generado (lo leen la API, MCP y los agentes) |
| Clase de efecto | Una de las seis de §3 |
| Precondiciones / postcondiciones | Reglas que se verifican antes y que se garantizan después |
| Eventos | Eventos de dominio que publica |
| Idempotencia | Las escrituras aceptan `idempotency_key`; es obligatoria para agentes y automatizaciones |
| Errores | Códigos de §4 |

## 2. La cadena de una capacidad

![Cadena de una capacidad](diagrams/capability-pipeline-v0.svg)

1. **Identificar al actor** (humano, agente, servicio o automatización) y el proyecto.
2. **Autorizar**: ¿este actor puede usar esta capacidad en este proyecto?
3. **Aplicar la política de autonomía** (P6) según la clase de efecto: permitir, convertir en `ChangeProposal` pendiente de aprobación, o denegar.
4. **Validar el contrato** de entrada y las precondiciones.
5. **Ejecutar** el caso de uso dentro de una unidad de trabajo (una transacción).
6. **Versionar y auditar**: `ArtifactVersion` si cambió el contenido; `AuditEvent` siempre, también al denegar o fallar.
7. **Publicar eventos**. La trazabilidad los escucha y mantiene sus vínculos derivados (R6).

Ningún punto de entrada se salta un paso. Una pantalla y un agente que ejecutan `requirements.create` pasan exactamente por la misma cadena.

## 3. Clases de efecto y política por defecto

| Clase | Qué hace | Humano | Agente (por defecto) |
|---|---|---|---|
| **READ** | Lee, no cambia nada | Permitido | Permitido |
| **SUGGEST** | Genera una propuesta con IA y **no guarda nada** | Permitido | Permitido |
| **WRITE** | Crea o modifica de forma reversible (queda versionado) | Permitido | Crear en `DRAFT`: permitido. Modificar algo `APPROVED`/`ACTIVE`: se convierte en `ChangeProposal` |
| **EXECUTE** | Ejecuta contra un sistema bajo prueba | Permitido | Solo en ambientes que lo permitan (`environments.agent_execution_allowed`) |
| **APPROVE** | Cambia el ciclo de vida a aprobado o decide una propuesta | Permitido | Denegado |
| **DESTRUCTIVE** | Archiva o descarta | Permitido, con confirmación | Denegado |

Regla central: **la IA propone; una capacidad de escritura dispone.** Las capacidades con IA (`*.generate`, `*.refine`, `*.analyze`, `*.explain`) son `SUGGEST`: devuelven borradores y nunca escriben. Lo que se acepta se guarda con la capacidad de escritura correspondiente, sujeta a su política. Así una persona y un agente usan la IA igual, y todo cambio queda auditado con su autor real.

El nivel de autonomía de cada agente (`agents.autonomy_level`) puede endurecer esta tabla, nunca relajar `APPROVE` ni `DESTRUCTIVE`. Concretado en E3 (2026-11-26):

| Efecto | Persona | READ_ONLY | PROPOSE (por defecto) | ACT_WITH_APPROVAL | ACT_REVERSIBLE |
|---|---|---|---|---|---|
| READ, SUGGEST | sí | sí | sí | sí | sí |
| WRITE | sí | no | borradores | borradores | sí |
| EXECUTE | sí | no | propuesta | sí* | sí* |
| APPROVE, DESTRUCTIVE | sí | no | no | no | no |

«Borradores»: puede crear y cambiar borradores; cambiar algo `APPROVED`/`ACTIVE` se convierte en propuesta (la capacidad lo verifica con el estado del artefacto). \* Solo en ambientes con `agent_execution_allowed`. Una lista `allowed_capabilities` en el agente solo restringe.

## 4. Errores

| Código | Cuándo |
|---|---|
| `VALIDATION_ERROR` | La entrada no cumple el contrato; cada error trae su ruta (`$.criteria[0].text`), como hoy `ltw.spec/1` |
| `NOT_FOUND` | El artefacto no existe en el proyecto |
| `CONFLICT` | La `revision` enviada ya no es la vigente (concurrencia optimista) |
| `PRECONDITION_FAILED` | Una regla de negocio lo impide (p. ej. materializar una especificación sin pasos) |
| `FORBIDDEN` | El actor no tiene permiso |
| `APPROVAL_REQUIRED` | La política la convirtió en propuesta; devuelve el id del `ChangeProposal` |
| `CONNECTOR_UNAVAILABLE` | El servicio externo no está autorizado o no responde (P12); la capacidad explica la alternativa local |
| `INTERNAL` | Error inesperado; siempre auditado |

## 5. Capacidades del primer corte

### Proyecto, objeto de prueba y esquemas

| Capacidad | Clase | Qué hace |
|---|---|---|
| `projects.list` · `projects.get` | READ | Proyectos visibles para el actor |
| `projects.create` | WRITE | Crea un proyecto con sus prefijos de código |
| `test_items.create` · `test_items.update` | WRITE | Registra el objeto de prueba (API, operación) |
| `test_items.list` · `test_items.get` | READ | |
| `field_schemas.list` · `field_schemas.get` | READ | Esquemas disponibles por tipo de artefacto; la pantalla genera su formulario a partir de aquí |

### Requisitos

| Capacidad | Clase | Qué hace |
|---|---|---|
| `requirements.create` | WRITE | Crea un requisito con su esquema (solo `title` obligatorio) |
| `requirements.update` | WRITE | Cambia contenido, criterios incluidos (agregar, editar, quitar, reordenar); sube `version` |
| `requirements.get` · `requirements.list` | READ | Con criterios y vínculos de trazabilidad |
| `requirements.approve` | APPROVE | `DRAFT`/`IN_REVIEW` → `APPROVED` |
| `requirements.archive` | DESTRUCTIVE | → `ARCHIVED` |
| `requirements.refine` | SUGGEST (IA) | Propone una versión mejorada del texto y de los atributos |
| `requirements.analyze` | SUGGEST (IA) | Detecta ambigüedades, contradicciones y criterios no verificables |
| `acceptance_criteria.generate` | SUGGEST (IA) | Propone criterios para un requisito |

### Diseño de pruebas y materialización

| Capacidad | Clase | Qué hace |
|---|---|---|
| `test_specifications.create` · `test_specifications.update` | WRITE | Con sus pasos (ids estables) y los criterios que verifica (crea `TraceLink` `VERIFIES`) |
| `test_specifications.get` · `test_specifications.list` | READ | |
| `test_specifications.approve` | APPROVE | |
| `test_specifications.archive` | DESTRUCTIVE | |
| `test_specifications.generate` | SUGGEST (IA) | Propone especificaciones a partir de los criterios de un requisito |
| `test_specifications.materialize` | WRITE | Crea o actualiza una `TestImplementation` HTTP a partir de la especificación y su versión, ligando cada paso por id (`TraceLink` `IMPLEMENTS`). Reemplaza la materialización que hoy hace la pantalla al guardar |
| `test_implementations.suggest_http` | SUGGEST (IA) | Propone peticiones y aserciones para los pasos, usando el contrato del `TestItem` si existe |
| `test_implementations.update` | WRITE | Ajuste manual de pasos, aserciones y extracciones |
| `test_implementations.get` · `test_implementations.list` | READ | |

### Ejecución

| Capacidad | Clase | Qué hace |
|---|---|---|
| `environments.create` · `environments.update` | WRITE | Con autenticación por **nombre** de secreto |
| `environments.list` · `environments.get` | READ | |
| `execution.runs.start` | EXECUTE | Empieza la corrida de un flujo o una suite guardados: toma sus sorteos y devuelve el `TestRun` en curso (`RUNNING`) sin ejecutar ningún paso |
| `execution.runs.advance` | EXECUTE | Ejecuta el siguiente paso y registra su ejecución; el último termina la corrida. Cada paso es su propia unidad de trabajo: quien la conduce (el worker de la app, el programador, un agente) muestra el avance y puede detenerla entre pasos |
| `execution.runs.get` | READ | Estado, resultados por ejecución y por paso, evaluaciones, evidencia |
| `execution.runs.cancel` | WRITE | Cancelación cooperativa: lo que falta queda cancelado sin ejecutarse |
| `test_executions.explain` | SUGGEST (IA) | Explica un fallo a partir del `FailureBrief` y propone la causa probable |

### Defectos y trazabilidad

| Capacidad | Clase | Qué hace |
|---|---|---|
| `defects.report` | WRITE | Crea un `Defect` desde una ejecución fallida, una exploración del banco o a mano, con su `FailureBrief` congelado (`TraceLink` `DETECTED_IN` a la ejecución y a la prueba; `DERIVED_FROM` al registro de exploración). E6.4a |
| `defects.update` | WRITE | Título, severidad, prioridad, descripción, atributos, etiquetas |
| `defects.confirm` · `defects.reject` · `defects.mark_duplicate` | APPROVE | Transiciones del ciclo del defecto (rechazar exige el motivo) |
| `defects.resolve` · `defects.reopen` | WRITE | Marcar corregido (queda esperando la verificación) y reabrir |
| `defects.record_verification` | WRITE | Registra la re-ejecución de la prueba que lo detectó: si pasó se cierra, si no sigue abierto (A7/Q-012) |
| `test_items.items.list` · `test_items.items.get` | READ | Los objetos de prueba del proyecto: módulos (SYSTEM) y componentes (COMPONENT). CR-5/CR-6 |
| `test_items.items.create` · `test_items.items.update` | WRITE | |
| `test_items.items.delete` | DESTRUCTIVE | |
| `requirements.drafts.generate` · `requirements.drafts.from_source` · `test_design.drafts.generate` · `test_design.drafts.refine` · `test_design.drafts.reply` · `test_design.drafts.coherence` | SUGGEST (IA) | Borradores y respuestas del modelo; nunca guardan. CR-8 |
| `requirements.drafts.page_text` | READ | El texto de una página, como fuente |
| `requirements.drafts.save` | WRITE | Guarda lo aceptado: requisito y casos de prueba, en una transacción |
| `test_design.specifications.save` | WRITE | El caso con su automatización y el flujo de sus pasos probados: todo o nada. CR-9 |
| `test_design.steps.try` · `test_design.steps.proven` | EXECUTE · READ | Probar un paso sin dejarlo en el historial; qué pasos siguen probados |
| `test_design.specifications.coverage` | READ | Casos de prueba, qué los automatiza, su última corrida y los criterios que cumplen |
| `exploration.taps.list` · `exploration.interfaces.list` · `.get` · `.compare` | READ | Los taps y lo que el Observador aprendió, también contra el contrato |
| `exploration.taps.create` · `.record` · `exploration.interfaces.set_baseline` · `.learn_history` · `.create_case` | WRITE | Observar, fijar lo conocido y convertirlo en una prueba |
| `exploration.taps.delete` · `exploration.interfaces.forget` | DESTRUCTIVE | Quita un tap u olvida una interfaz |
| `defects.verification_plan` · `defects.export` | READ | Qué ejecuta verificar un defecto; el defecto como archivo (json, md, html, pdf, docx) |
| `defects.verify` · `defects.close` | EXECUTE / APPROVE | Verificar la corrección ejecutando la prueba; cerrar a mano el que no la tiene |
| `execution.history.list` · `.purge_preview` | READ | El historial por páginas y lo que la retención eliminaría |
| `execution.history.purge` | DESTRUCTIVE | Eliminar lo viejo del historial con su evidencia |
| `governance.actors.names` | READ | Cómo se llama quien hizo algo |
| `governance.accounts.list` · `.get` · `.entry` | READ | Las cuentas, y cómo se puede entrar en este equipo |
| `governance.accounts.sign_in` | EXECUTE | Comprueba quién entra; solo personas |
| `governance.accounts.register` · `.update` · `.change_password` · `.delete` | APPROVE · APPROVE · APPROVE · DESTRUCTIVE | Crear, editar y eliminar cuentas; la contraseña, solo la propia |
| `governance.assistant_threads.get` · `.append` · `.remember` · `.trim` · `.list` · `.forget` · `.forget_all` | READ · WRITE · WRITE · DESTRUCTIVE · READ · DESTRUCTIVE · DESTRUCTIVE | Lo que cada persona habla con el asistente sobre un artefacto; solo lo propio |
| `exploration.conversations.record_path` · `.for_implementation` | WRITE · READ | El mapa de recorridos de una conversación guardada y sus ramas pendientes |
| `agents.specs.schema` · `.validate` · `.digest` · `.from_request` · `.generate` | READ · SUGGEST | El protocolo `ltw.spec/1` |
| `agents.specs.import` | WRITE | Ambientes, pruebas y flujos de un `ltw.spec/1`, actualizando por nombre |
| `agents.bundle.schema` · `.validate` · `.export` · `.import` | READ · READ · READ · WRITE | El documento de planificación `ltw.spec_bundle/1`; no cambia lo aprobado si quien importa es un agente |
| `agents.token.get` · `.rotate` · `.check` | WRITE · WRITE · READ | El token de la API local; verlo y regenerarlo, solo personas |
| `execution.tests.run` | EXECUTE | Una prueba guardada, suelta |
| `governance.connectors.list` · `.create` · `.update` · `.delete` · `.test` | READ / WRITE / DESTRUCTIVE / EXECUTE | Los gestores de la instalación |
| `governance.connections.list` · `.save` · `.delete` · `.test` | READ / WRITE / DESTRUCTIVE / EXECUTE | A qué gestores se conecta un proyecto y cuál recibe sus defectos |
| `governance.tickets.get` · `.update` | EXECUTE | Leer, asignar y cambiar de estado un ticket o work item |
| `portable.export` · `portable.preview` · `portable.import` | READ / READ / WRITE | El paquete para otra instalación, qué haría importarlo e importarlo (todo o nada) |
| `workspace.diagnostics` · `workspace.reset` | READ / DESTRUCTIVE | El diagnóstico de la instalación y empezarla de cero |
| `execution.datasets.list` · `.usage` · `.get` · `.sample` · `.read_file` | READ | Los conjuntos de datos, quién los usa y leer uno de un archivo |
| `execution.datasets.create` · `.update` · `.delete` | WRITE / DESTRUCTIVE | Administrar los conjuntos de datos |
| `execution.variables.builtin` · `projects.sequences.global` · `.list` | READ | Las variables que se calculan solas y los consecutivos |
| `projects.sequences.create` · `.update` · `.delete` · `.set_global` · `.take` | WRITE / DESTRUCTIVE | Administrar los consecutivos y tomar el próximo valor |
| `execution.schedules.list` · `.overview` · `execution.scheduler.status` | READ | Las programaciones del proyecto y si hay un programador vivo |
| `execution.schedules.create` · `.update` · `.set_enabled` · `.delete` | WRITE | Programar un flujo, pausarlo o activarlo |
| `execution.scheduler.take` · `.report` | WRITE | Del programador: tomar la vencida que más esperaba y dejar dicho qué pasó |
| `test_design.suites.overview` | READ | Las suites con lo que juntan y su último resultado |
| `representation.health_reports.get` | READ | Cómo le ha ido a una suite o a un caso ejecutable, como datos |
| `materialization.workflows.overview` | READ | Los flujos con su recorrido, funcionalidad, último resultado y lo que los usa |
| `materialization.workflows.clone` · `.variants` | WRITE | Copia un flujo, o N copias con sus sorteos ya resueltos |
| `projects.features.list` · `.get` · `.health` | READ | Las funcionalidades y los flujos que validan cada una, con su último resultado |
| `projects.features.create` · `.update` | WRITE | Registra o cambia una funcionalidad |
| `projects.features.delete` | DESTRUCTIVE | Elimina una que nada usa |
| `representation.documents.render` · `.export` | READ | Un documento (o un borrador) con los datos del registro indicado |
| `representation.files.store` | WRITE | Guarda una imagen o un adjunto y devuelve su referencia |
| `representation.specification_reports.draft` | READ | Un requisito o un caso de prueba como documento, mientras se escribe |
| `representation.specification_reports.get` · `.pages` · `.preview` | READ | El reporte de un requisito, de un caso o la matriz: como datos, para leerlo en pantalla, o una plantilla con datos de ejemplo |
| `representation.reports.documents` · `.items` · `.export` | READ | Qué documentos le sirven a un reporte, de qué registros se saca y el archivo (uno, varios o la matriz) |
| `representation.reports.view` | EXECUTE | Lo deja en HTML para abrirlo en una pestaña |
| `execution.environments.list` · `execution.environments.get` | READ | Los ambientes del proyecto. CR-7 |
| `execution.environments.create` · `execution.environments.update` | WRITE | URL base, variables y autenticación (solo nombres de secretos) |
| `execution.environments.form` | READ | Lo configurado de un ambiente para editarlo, o lo que propone uno nuevo |
| `execution.environments.configure` | WRITE | Registra o cambia un ambiente con sus reglas |
| `execution.environments.obtain_token` | EXECUTE | Obtiene el token y lo guarda en su secreto; nunca devuelve su valor |
| `execution.environments.delete` | DESTRUCTIVE | Se niega si lo usa un flujo o una suite |
| `execution.environments.session.capture` · `execution.environments.session.clear` | EXECUTE · DESTRUCTIVE | La sesión iniciada a mano con que arrancan las pruebas UI |
| `execution.live_browser.status` · `.open` · `.close` | READ · EXECUTE | El navegador en vivo de un ambiente |
| `execution.chrome_bridge.status` · `.open` · `.close` | READ · EXECUTE | El puente MCP hacia el Chrome de la persona |
| `governance.secrets.list` · `governance.secrets.store` · `governance.secrets.forget` | READ · WRITE · DESTRUCTIVE | Solo nombres: el valor va al almacén de credenciales |
| `governance.models.list` · `.get` · `.options` · `.status` | READ | Los modelos de IA de la instalación, cuál está en uso y por qué no contesta, si es el caso |
| `governance.models.save` · `.activate` · `.test` · `.delete` | WRITE · WRITE · EXECUTE · DESTRUCTIVE | Registrar, elegir, probar y borrar un modelo; autorizar la nube es de una persona |
| `governance.team_config.export` · `.import` | APPROVE | La configuración del equipo en un archivo cifrado; no pone nada en uso |
| `governance.storage.get` · `.test` | READ · EXECUTE | Dónde guarda sus datos la instalación y si se puede entrar a su Azure SQL |
| `governance.storage.save` · `.activate` · `.prepare` | APPROVE | Guardar la conexión, elegir la base del próximo arranque y dejarla como la necesita esta versión |
| `governance.storage.sync_preview` · `.sync` | READ · APPROVE | Llevar los datos de una base a la otra |
| `governance.evidence_folder.get` · `.set` | READ · APPROVE | La carpeta donde el equipo guarda la evidencia |
| `execution.status_report.get` · `execution.status_report.export` | READ | El reporte de estatus del proyecto (semáforo, tendencia, qué falla y desde cuándo) y el mismo reporte como archivo. CR-2 |
| `defects.get` · `defects.list` · `defects.history` | READ | |
| `defects.dispatch_preview` · `defects.dispatches` | READ | Lo que saldría hacia el gestor del proyecto (y si la evidencia puede salir); las entregas de un defecto. E6.4b |
| `defects.dispatch` | EXECUTE | Crea el work item o el issue (o lo vincula a uno existente) y adjunta la evidencia si la política lo permite |
| `defects.sync` | EXECUTE | Lee el estado externo; corregido allá deja el defecto corregido esperando la verificación |
| `defects.notify_tracker` | EXECUTE | Tras verificar: cierra (pasó) o reactiva con un comentario (falló) el work item |
| `traceability.links` | READ | Vínculos de un artefacto, en ambos sentidos |
| `traceability.coverage` | READ | Cobertura de requisitos y criterios por pruebas y resultados |

Total del corte: 48 capacidades (contando por separado las agrupadas con «·»).

## 6. El flujo de punta a punta con IA

1. `requirements.create` → `acceptance_criteria.generate` (IA propone) → `requirements.update` (se aceptan los criterios).
2. `test_specifications.generate` (IA propone) → `test_specifications.create`.
3. `test_specifications.materialize` → `test_implementations.suggest_http` (IA propone peticiones y aserciones) → `test_implementations.update`.
4. `execution.runs.start` → `execution.runs.advance` (hasta `done`) → `execution.runs.get`.
5. Si falla: `test_executions.explain` (IA) → `defects.report_from_execution` → `defects.export`.
6. En cualquier momento: `traceability.coverage`.

El asistente de IA recorre este flujo llamando a estas mismas capacidades, como la persona que lo usa: queda su `AuditEvent` y lo que propone se revisa antes de guardar. Lo hablado es un `AssistantThread`.

## 7. Exposición

- **Pantallas**: llamada en proceso al registro.
- **API HTTP**: `POST /api/v1/capabilities/{id}` y `GET /api/v1/capabilities` (catálogo con sus JSON Schema).
- **MCP**: cada capacidad es una herramienta con el mismo `id` y el mismo esquema.
- **CLI**: `python -m feid_quality <id> --input archivo.json`.
- **Compatibilidad**: los endpoints actuales `/agent/v1/*` (`ltw.spec/1`, `ltw.report/1`, `ltw.failure/1`, `ltw.spec_bundle/1`) se mantienen como fachada que compone capacidades.

## 8. Ajuste al modelo de datos

Se agrega `environments.agent_execution_allowed` (booleano, por defecto `false`) para la política de la clase `EXECUTE`.

## 9. Preguntas abiertas

- Modelo de permisos por proyecto (roles) para el paso 2 de la cadena; en el corte, todo actor humano autenticado tiene todas las capacidades de sus proyectos.
