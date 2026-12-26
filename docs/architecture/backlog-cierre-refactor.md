# Backlog — Cierre del refactor LTW 2.0

Inventario del 2026-11-28 (después de E6.4b): por cada entrada del menú, de qué depende su pantalla y en qué base guarda sus datos. El refactor se cierra cuando todo está en ✅ y `app/` se puede borrar.

Leyenda (desde el 2026-11-29, regla estricta; la decide `python tools/architecture/check_v2_entries.py`, no una opinión):

- ✅ **Listo**: la pantalla, sus datos y su lógica son v2. La pantalla solo habla con capacidades a través de la sesión web (`entrypoints/web/session.py`), registra sus rutas desde la v2 (`entrypoints/web/routes.py`) y no tiene anfitrión v1. El código v1 que la servía se borró en el mismo commit.
- 🟡 **Parcial**: algo ya es v2 (pantalla, datos o parte de la lógica), pero todavía depende de la v1: tiene anfitrión (`app/pages/*_host.py`) o llama motores de la v1.
- ❌ **Falta**: la pantalla, los datos y el motor siguen siendo v1.

Cada ítem tiene un ID estable (`CR-n`) para referenciarlo en commits.

## Inventario por menú

| ID | Sección | Entrada | Estado | Qué queda |
|---|---|---|---|---|
| CR-1 | — | Inicio | ✅ | Cerrado el 2026-11-29 (ver «Cierre de CR-1»); pasa `tools/architecture/check_v2_entries.py` |
| CR-2 | — | Resumen | ✅ | Cerrado el 2026-11-29 (ver «Cierre de CR-2»); pasa `tools/architecture/check_v2_entries.py` |
| CR-3 | — | Banco de trabajo | ✅ | Cerrado con `80a5a0c` y `a25f1b7`: sin anfitrión ni código de la v1 |
| CR-4 | Proyecto | Proyectos | ✅ | Cerrado el 2026-11-29 (ver «Cierre de CR-4») |
| CR-5 | Proyecto | Módulos | ✅ | Cerrado el 2026-11-29 (ver «Cierre de CR-5») |
| CR-6 | Proyecto | Componentes (contratos OpenAPI) | ✅ | Cerrado el 2026-11-30: pasa `tools/architecture/check_v2_entries.py`; `explorer` y su anfitrión borrados |
| CR-7 | Proyecto | Ambientes | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-7») |
| CR-8 | Especificación | Historias de usuario | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-8»); los paneles perdidos, en «Cierre de CR-31» |
| CR-9 | Especificación | Casos de prueba | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-9»); los paneles perdidos, en «Cierre de CR-31» |
| CR-10 | Especificación | Diseñador de plantillas | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-10») |
| CR-11 | Pruebas | Casos API / Casos UI | ✅ | Son el banco enfocado en su tipo: cerrado con CR-3 |
| CR-12 | Pruebas | Funcionalidades | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-12») |
| CR-13 | Pruebas | Flujos | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-13») |
| CR-14 | Pruebas | Suites | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-14») |
| CR-15 | Pruebas | Conversaciones | ✅ | Cerrado con `5842335` (pantalla) y CR-3 (motor): `entrypoints/web/exploration/chat.py`, sin anfitrión ni código de la v1 |
| CR-16 | Automatización | Observador | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-16») |
| CR-17 | Automatización | Programaciones | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-17») |
| CR-18 | Automatización | Variables y secuencias | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-18») |
| CR-19 | Automatización | Conjuntos de datos | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-19») |
| CR-20 | Automatización | Integraciones | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-20») |
| CR-21 | Resultados | Historial | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-21») |
| CR-22 | Resultados | Defectos | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-22») |
| CR-23 | Resultados | Importar / Exportar | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-23») |
| CR-24 | Reportes | Los 6 reportes | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-24») |
| CR-25 | Configuraciones | Modelos de IA | ✅ | Cerrado el 2026-11-30 (ver «Cierre de CR-25») |
| CR-26 | Configuraciones | Base de datos (Azure SQL) | ✅ | Cerrado el 2026-12-01 (ver «Cierre de CR-26») |
| CR-27 | Fuera del menú | Inicio de sesión y usuarios | ✅ | Cerrado el 2026-12-01 (ver «Cierre de CR-27») |
| CR-28 | Fuera del menú | API y protocolo de agentes (`ltw.spec/1`) | ✅ | Cerrado el 2026-12-01 (ver «Cierre de CR-28») |
| CR-29 | Fuera del menú | Asistente, memoria y MCP | ✅ | Cerrado el 2026-12-01 (ver «Cierre de CR-29») |
| CR-30 | Cierre | Marco y menú, `core.py`, borrar `app/` | ✅ | Cerrado el 2026-12-01 (ver «Cierre de CR-30») |

Al inventariar (2026-11-28): 3 entradas listas, 14 parciales y 13 que faltan del todo. Con la regla estricta (2026-11-29): 1 lista (CR-4) y el resto parciales, salvo CR-28, que falta del todo.

## Avance del 2026-11-29

- **Datos**: ya no queda ninguna tabla en la base de la v1. Todo lo que `core.ALL_TABLES` nombraba vive en la base nueva, en su módulo, con capacidades y una migración única (las de proyectos inexistentes quedan informadas y sin tocar).
- **Pantallas**: `app/pages` ya no tiene pantallas; solo anfitriones y `common` (el marco, CR-30). Cada pantalla vive en `entrypoints/web` y su anfitrión lista los nombres de la v1 que aún usa.
- **Motores ya movidos**: MCP (`platform/mcp`, `execution/infrastructure/mcp_driver`), la grabadora (`execution/infrastructure/recorder`), los contratos OpenAPI (`test_items/application/openapi`, `test_items/infrastructure/openapi_fetch`). Además salió de `core` su lógica pura, que `core` re-exporta: URLs y conectividad (`execution/domain/urls`, `execution/infrastructure/connectivity`), autoría desde una respuesta (`materialization/application/authoring`), tipo y etiquetas de componentes (`test_items/application/components`), contraseñas y paquete de Importar/Exportar (`governance/application`), lectura de conjuntos de datos (`execution/application/datasets`), árbol de una conversación (`exploration/application/conversation_tree`), grilla de plantillas (`representation/application/layout_grid`) y limpieza de pasos (`test_design/application/step_cleaning`). `core.py` pasó de 5.038 a 4.120 líneas y `app/` de 21.875 a 15.111.
- **Lo que falta** para borrar `app/`: los motores que siguen en la v1 — `core.py` (lógica de componentes, ambientes, token, secretos, usuarios, variables, ejecución), `automation`, `explorer`, `observer`, `llm` y `assistant_memory*`, `agent` (CR-28), los reportes (`spec_report`, `evidence_report`, `report_catalog`, `reporting`), `integrations`, `workspace`, `azure_sql_backend`/`storage_sync`, y el marco `common.py`. Cada nombre que un anfitrión todavía pide es una tarea concreta: cuando su motor pasa a una capacidad, sale del Protocolo.

## Cierre de CR-2 (2026-11-29)

- **El reporte de estatus reúne todo lo que necesita**: `execution.status_report.get`/`.export` ya no reciben el Observador ni el estado del programador de quien los llama (lo daba la v1); los obtienen ellos mismos: `exploration.observed_modules` (la agregación por componente observado pasa a `exploration/application/observed_summary.py`, idéntica a la v1 en 200 casos sintéticos) y `execution.scheduler_running` (el lock en la carpeta de datos). La línea de comandos `--status-report` deja de calcularlos.
- **La pantalla** habla solo con capacidades y abre el detalle de un flujo o de una corrida con `shared/execution_detail`.
- **Llamadas en segundo plano**: `session.in_background(...)` toma a la persona del navegador antes de pasar la llamada a un hilo (`v2_bridge.background_invoke`, antes `blocking` del anfitrión de Integraciones). Corrige un error de CR-1: el detalle de una ejecución llamaba capacidades en un hilo y la auditoría las registraba como «v1-local»; ahora registra a la persona.

- **La línea de comandos** `python run.py --status-report …` pasa a `entrypoints/cli/status_report.py` (resuelve el proyecto con `projects.list`/`projects.active.get`); mismos mensajes y códigos de salida.

Borrado de la v1: `app/pages/summary_host.py` y su Protocolo, `reporting.cli` y las constantes que solo usaba (`FORMAT`, `RAG_COLOR`). Lo que la v1 todavía usaba de esto pasa a la versión de la v2 y la de la v1 se borra: el Observador (CR-16) pide sus componentes observados a `exploration.observed_modules` (se borra `observer.module_summaries`) y Programaciones (CR-17) el estado del programador a `execution.scheduler.status` (se borra `automation.scheduler_active`). El detalle de una ejecución es uno solo, el compartido (`shared/execution_detail`): sus capacidades reciben una entrada del historial (`record_id`) o una corrida que nunca se guardó (`unsaved`, tal como se ejecutó), y `common.show_run` solo lo abre. Se borraron el diálogo de la v1 y lo que solo él usaba (`agent_brief`, la evidencia a descargar, en pestaña y a la carpeta, el envío a un ticket, el criterio del veredicto, `llm.judge_run` y su mensaje). Con corridas reales sin guardar, la evidencia y el brief son idénticos a los de la v1 (8 de 8). Pruebas v1 por reescribir en la batería final: `tests/test_reporting.py` (`reporting.cli`), `tests/test_observer.py` (`observer.module_summaries`), `tests/test_e2e.py` (`automation.scheduler_active`).

Verificado en vivo en la copia: Resumen (semáforo, indicadores, tendencia, flujos, qué falla, inestables, lentos, Observador y programaciones), periodo de 7/14/30 días, copiar resumen, detalle de un flujo y de uno de sus pasos, y guardar la evidencia desde ahí (auditada con la persona). Por script: el programador vivo (lock de prueba) llega al reporte.

## Cierre de CR-1 (2026-11-29)

Inicio ya no tiene anfitrión: habla solo con capacidades a través de la sesión web y registra su ruta desde la v2. Para eso pasó a la v2 todo lo que abre su botón «Detalle»:

- **Detalle de una ejecución** (`entrypoints/web/shared/execution_detail.py`, compartido por las pantallas que lo abran): lo lee `execution.records.get` (la vista de una entrada del historial, `execution/application/record_view.py`, con las etiquetas de aserciones y pasos UI ya resueltas).
- **Reporte de evidencia** (`ltw.evidence/1`, `execution/application/evidence_report.py`): `execution.evidence_report.export` (html, pdf, docx, md), `.view` (para abrirlo en una pestaña), `.save` (a la carpeta de evidencia del equipo) y `execution.team_folder.save` (el video). Comparado con la v1 en las 135 entradas del historial de la copia: idéntico en HTML y Markdown.
- **Veredicto de IA**: el acceso al modelo pasa a `governance` (`application/model_access.py`: configuración, estado, una llamada y la redacción de secretos; `governance.model.status`) y el caso de uso a `execution/application/verdict.py` (`execution.verdict.criterion`, `.ask`). El mensaje al modelo es idéntico al de la v1 en las 76 corridas API/UI de la copia.
- **Brief para agente** (`ltw.failure/1`, `execution/application/failure_report.py`, `execution.failure.get`): idéntico a la v1 en las 76 corridas (con y sin el contexto del flujo). Los nombres de interfaces observadas pasan a `exploration/domain/interfaces.py`.
- **Enviar evidencia a un ticket** (`execution.evidence_report.destinations`, `.attach`) por los clientes de `platform/trackers`. **Cambio de comportamiento, a propósito**: respeta la política de la instalación de E6.4b (la evidencia solo sale hacia un gestor que lo permite); la v1 no la miraba.
- **Reportar defecto**: el diálogo pasa a `shared/defect_report.py`; la pantalla de Defectos lo importa de ahí.
- **Archivos de evidencia**: la ruta `/evidence/...` la sirve la v2 (`entrypoints/web/routes.py`) con la regla de `platform/files/evidence_folder.resolve`, que también usa `core.evidence_path`.
- **Carpeta de datos**: `bootstrap.build_runtime(data_dir=...)` se la dice a `execution` (lock del programador, perfiles del navegador en vivo, evidencias); `execution.scheduler.status` dice si el programador está vivo.
- **Secretos** (`governance`: `domain/secrets.py`, `application/secrets.py`, `infrastructure/secrets.py`): traídos de la rama `wip/cr-7` porque el veredicto los necesita; sus capacidades llegan con CR-7.

Verificado en vivo en la copia: Inicio (conteos, programador, últimas ejecuciones, carpeta), detalle de una corrida fallida y de una UI con su captura, brief para agente, guardar en la carpeta del equipo (sin carpeta: el mensaje; con carpeta: el archivo), ver en pestaña nueva, enviar al simulador local de Azure DevOps (sin secreto: el mensaje; con secreto: el PDF quedó adjunto al work item) y reportar defecto (DEF-004 con su evidencia). El veredicto no se pidió: el modelo de la copia es un servicio en la nube y no se le envían datos sin permiso.

Ya no hay detalle de ejecución en la v1 (ver «Cierre de CR-2»). Lo que queda de `evidence_report` y `agent.failure_*` no es del detalle: el reporte de varias corridas de Conversaciones (CR-15), los reportes de evidencia con plantilla y la vista previa del Diseñador (CR-24, CR-10) y la API de agentes (CR-28).

## Cierre de CR-4 (2026-11-29)

Decisiones:

- **Sesión web única**: `entrypoints/web/session.py` es el único lugar por donde la web llama capacidades, sabe quién inició sesión y cuál es el proyecto activo. Quien arranca la aplicación le entrega el `invoke` (hoy la v1, desde `common.py`); las pantallas no necesitan anfitrión.
- **Marco v2**: el menú, el encabezado, `protected_page` y `require_project` viven en `shell/frame.py`; la v1 los reutiliza en vez de tener los suyos.
- **Proyecto activo**: es una regla de `projects` (`projects.active.get`/`.set`): solo apunta a un proyecto que existe y no está archivado. Archivar o eliminar el proyecto activo lo olvida. Se guarda como ajuste de la instalación mientras la elección sea compartida; `core.get_active_project_id`/`set_active_project` delegan en esas capacidades.
- **Contenido de un proyecto**: `projects.contents` dice, tipo por tipo (14 tipos, de módulos a defectos), cuántos tiene y los cinco más recientes; `projects.list` lo agrega con `include_contents`. El historial de ejecuciones y la auditoría no son contenido: no bloquean y se van con el proyecto.
- **Borrado**: una sola regla en `projects.delete`. Sin `cascade` se niega si hay contenido; con `cascade` se borra todo. Los archivos de evidencia se borran después del commit: la capacidad emite `execution.evidence_discarded` y `bootstrap` suscribe el borrado en la carpeta de evidencias (`platform/files/evidence_folder.py`, que nunca sale de esa carpeta).
- **Identificadores**: la pantalla usa directamente `requirements.codes.configure` y `test_design.codes.configure`, que fijan el prefijo y numeran lo existente.
- **Se eliminó** «Asignar recursos sin proyecto» (`adopt_unassigned`): en la v2 todo registro nace con proyecto.

Borrado de la v1: `app/pages/projects_host.py`, el Protocolo `projects/host.py` y de `core` `project_stats`, `delete_project`, `delete_project_cascade`, `_purge_project_history`, `adopt_unassigned`, `get_id_prefix`, `set_id_prefix` y sus constantes.

Verificado en vivo en la copia: lista con contenido por proyecto, crear (queda activo), prefijo, deshabilitar (deja de ser activo), habilitar, seleccionar desde la ficha y desde la lista, borrado en cascada con confirmación por nombre. Por script: proyecto vacío, archivado no seleccionable, borrado seguro negado y archivo de evidencia borrado tras la cascada.

Pruebas v1 por reescribir en la batería final (usan funciones borradas): `tests/test_core.py` (cascada, adopción, `project_stats`, prefijos), `tests/test_pages.py` (diálogo de cascada y prefijos), `tests/test_agent.py`, `tests/test_e2e.py`, `tests/test_integrations.py`.

## Cierre de CR-5 (2026-11-29)

Decisiones:

- **Reglas en `test_items`**: un módulo (`TestItem` SYSTEM) tiene nombre obligatorio y único en el proyecto, sin distinguir mayúsculas; no se elimina mientras tenga componentes ligados. Las dos reglas viven en el caso de uso (`test_items/application/items.py`), no en la pantalla ni en `core`.
- **Qué es un componente** (qué expone y a qué módulos pertenece) es dominio: `test_items/domain/component.py`, y `TestItem.module_ids`/`.exposes` lo leen de su `definition`. `test_items.items.*` lo devuelve como `module_ids`, `exposes_backend` y `exposes_frontend`. Lo equivalente de un ambiente pasa a `execution/domain/environment.py`.
- La pantalla (`entrypoints/web/test_items/module_groups.py`) habla solo con `test_items.items.*` y registra sus rutas desde la v2.

Borrado de la v1: las rutas de Módulos del anfitrión de Componentes, tres nombres de su Protocolo y de `core` `create_module_group`, `update_module_group`, `delete_module_group` y `_module_group_name_taken`.

Verificado en vivo en la copia: lista con conteo de componentes, borrado negado con componente ligado, nombre duplicado negado (en minúsculas), crear, editar descripción, eliminar, identificador inexistente y detalle con su componente.

## Cierre de CR-7 (2026-11-30)

Decisiones:

- **Las reglas de lo que una persona configura** viven en `execution/domain/environment_configuration.py` y se aplican en `execution.environments.configure`. `create`/`update` siguen guardando el registro como llega (importaciones, agentes). Configurar conserva lo que el registro lleva y la pantalla no muestra.
- **Secretos**: `governance.secrets.list|store|forget`. Ninguna capacidad devuelve un valor. `core.secret_set|names|delete` se borran y sus usuarios de la v1 (modelos, base de datos, integraciones) llaman a la capacidad.
- **Token**: `execution.environments.obtain_token` guarda en el ambiente cómo se obtuvo y devuelve solo los últimos 4 caracteres. Es también la renovación del motor HTTP de la v1.
- **Sesión para pruebas UI**: `execution.environments.session.*`, `execution.live_browser.*` y `execution.chrome_bridge.*`.
- **Eliminar un ambiente** se niega si lo usa un flujo o una suite (la v1 no miraba las suites) y borra su sesión capturada y su perfil. Eliminar el proyecto también los borra.

Corregido: «Cerrar navegador» solo se desconectaba y la ventana seguía abierta; ahora le pide el cierre al navegador (CDP `Browser.close`, dependencia directa `websockets`).

Corregido al probar todo (fallaba también en la v1):

- El navegador en vivo no cargaba ninguna página y una prueba UI se quedaba esperando: se lanza con `--disable-field-trial-config`, como lo hace Playwright.
- «Abrir puente» no funcionaba en Windows (`npx` es un script) y cerrarlo dejaba vivo a Node.
- El almacén de Windows no acepta valores de más de 1 280 caracteres: una sesión real no se podía guardar. `SecretStore` parte los valores largos en varias entradas.
- El editor clave/valor fallaba al renombrar dos veces la misma clave.

## Cierre de CR-8 (2026-11-30)

Decisiones:

- **Borradores con IA**: `requirements.drafts.*` y `test_design.drafts.*` (generar, refinar, desde una fuente, coherencia, conversar). Preguntar no guarda nada; `requirements.drafts.save` guarda en una sola transacción lo que la persona aceptó. Los prompts son los de la v1.
- **Cobertura**: `test_design.specifications.coverage` dice qué automatiza cada caso de prueba y cómo le fue la última vez; también la usa Casos de prueba.
- **Registro plano**: `requirements/application/record.py` y `test_design/application/record.py` son la única traducción a lo que leen plantillas y reportes; los adaptadores de `core` los reutilizan.
- **Reportes**: `representation/application/specification_report.py` (puro) y `representation.specification_reports.get|export|view|preview`. Los usan Historias, Casos de prueba, el visor, los Reportes y el Diseñador.
- **Importar** conserva todo lo que el modelo extrae y el esquema declara (la v1 descartaba reglas, supuestos, riesgos y definiciones).

Borrado de la v1: `requirements_host`, el Protocolo `requirements/host.py`, la mitad de especificación de `llm`, casi todo `spec_report` (queda el dibujo del visor, CR-24), `story_coverage`, `_last_run_for_test_case_spec`, `last_run_for_case`, `fetch_url_text` y las funciones muertas de historias en `core`.

## Cierre de CR-9 (2026-11-30)

Decisiones:

- **Guardar es una sola transacción**: `test_design.specifications.save` guarda el caso, cómo se ejecuta cada paso, la prueba que lo implementa y el flujo de sus pasos probados. Los adaptadores de `core` (agentes, portables) guardan por la misma capacidad, sin flujo.
- **La prueba de un paso** la da `test_design.steps.try` y es una regla de `materialization` (`domain/step_proof.py`): deja de contar cuando cambia la petición. Un intento no entra al historial.
- **El flujo generado** sigue al caso (nombre, orden), pero conserva lo que la persona configuró en él y los pasos que agregó a mano. Cada prueba se reconoce por su paso, no por su posición.
- **Avisos**: `session.notify_next` los muestra en la página a la que se llega; antes se perdían al navegar.
- Los editores compartidos (`widgets`) pasan a `web/shared`.

Corregido: `materialization.workflows.update` fallaba al insertar un paso en medio (el paso nuevo tomaba el id de otro).

Borrado de la v1: `test_design_host`, el Protocolo `test_design/host.py`, `step_cleaning`, y de `core` `materialize_spec_steps_as_flow`, `save_spec_implementation`, `_link_case`, `get_spec_implementation`, `_upsert_by_field`, `delete_test_case_spec` y `TEST_CASE_STATUSES`.

## Cierre de CR-10 (2026-11-30)

Decisiones:

- **Los datos los lee la capacidad**: `representation.documents.render` y `.export` reciben `record_id` y arman ellas lo que el documento muestra (el registro, sus casos relacionados y el listado del proyecto). Ya nadie les manda datos desde fuera; Reportes (CR-24) usa lo mismo.
- **Archivos**: `representation.files.store` guarda las imágenes y adjuntos (máximo 30 MB). Lo usan el Diseñador y los campos de archivo de Historias, Casos de prueba y Defectos. Una referencia nunca sale de la carpeta de evidencias.
- **Las imágenes viajan dentro** de todo HTML y PDF que se genera, y salen en Word también dentro de una fila o en el encabezado.
- **La vista previa de campos** va en la propia página, sin escribir archivos y sin guardar antes, con un ejemplo para cada campo de la plantilla.
- **Defecto** es un esquema más del Diseñador: se clona, se edita y se guarda con sus campos.
- El título se captura siempre en Historias y Casos de prueba, aunque el esquema no lo ubique.

Corregido: el esquema de Defecto y los que tenían un campo «lista» antiguo daban error 500 al abrirlos; una tabla o una fila en el encabezado hacía fallar el Word; un contenedor soltado dentro de sí mismo desaparecía; el botón de la vista previa quedaba invertido; los documentos incorporados mostraban «None/12»; la lista y el lienzo de campos no cabían en el panel.

Borrado de la v1: `report_designer`, el Protocolo `designer/host.py`, `v2_render.snapshot`, `V1Resolver` y `layout_to_blocks`, `common.render_template_tree`, y de `core` `save_custom_field_file`, `set_default_template`, `visible_input_templates` y las constantes de plantillas.

## Cierre de CR-12 (2026-11-30)

Decisiones:

- **`Feature` es una entidad propia** de `projects` (nombre, descripción y referencia externa como columnas; nombre único en el proyecto sin distinguir mayúsculas). Deja de ser un registro genérico con `attributes`; migración `0019`, reversible.
- **La salud** la da `projects.features.health`: el último resultado de cada flujo que la valida. Comparte con los casos de prueba la regla del «último resultado decisivo».
- **No se elimina si algo la usa**: flujos, requisitos, casos de prueba y conversaciones (antes solo miraba los flujos).
- El detalle muestra también los requisitos y casos de prueba que la nombran.

Corregido: al importar un portable las historias y los casos perdían su funcionalidad (se importaba después de ellos); un nombre repetido se importa como «… (importada)»; una conversación ligada a una funcionalidad que ya no existe no se podía abrir.

Borrado de la v1: `features_host`, el Protocolo `projects/features_host.py` y, de `core`, `create_feature`, `update_feature`, `delete_feature`, `feature_health` y `_feature_name_taken`.

## Cierre de CR-13 (2026-11-30)

Decisiones:

- **El listado se pide de una vez**: `materialization.workflows.overview` trae de cada flujo los ambientes que recorre, la funcionalidad que valida, su último resultado y lo que impide eliminarlo.
- **Copias**: `.clone` crea un flujo propio que no implementa el caso de prueba del original; `.variants` crea N copias con sus sorteos ya resueltos, en una sola transacción, y conserva cómo se conversa si es una conversación.
- **Eliminar** se niega en la capacidad (también desde el Banco) si una programación o una suite lo usa; antes solo miraba las programaciones, y solo en esta pantalla.
- La lista se redibuja al terminar una corrida, una copia o un borrado, sin perder lo marcado.

Borrado de la v1: `suites_host`, el Protocolo `workflows_list_host.py` y, de `core`, `materialize_suite_variants`, `last_run_for_suite`, `save_suite` y `dataset_sample`.

## Cierre de CR-14 (2026-11-30)

Decisiones:

- **Cómo le ha ido a una suite o a un caso** es un solo reporte: las cifras en `execution` (`health_report`, con las mismas reglas del reporte de estatus), las secciones en `representation` y las capacidades `representation.health_reports.get`, `.export` y `.view`. El reporte de un caso se movió a la vez porque comparte el cálculo; Reportes (CR-24) ya usa las dos.
- **El listado** lo da `test_design.suites.overview`.
- **Flujos y Suites comparten la página** (`shared/run_page.py`): marcar, correr una, las marcadas o todas, y eliminar.

Borrado de la v1: `reporting.py` completo, `suite_groups_host`, el Protocolo `suites_list_host.py`, los reportes de salud y `render_evidence` de `common`, los `render_evidence_*` de `evidence_report` y `last_run_for_suite_group` de `core`.

## Cierre de CR-16 (2026-11-30)

Decisiones:

- **`Tap` y `ObservedInterface` son entidades propias** de `exploration`; dejan de ser registros genéricos. Las ejecuciones de las que ya se aprendió son filas (`observed_executions`), sin el tope de 5000 que hacía contar dos veces. Migración `0020`, reversible.
- **El proxy** es `platform/http/recording_proxy` (no conoce ningún módulo) y lo mantiene `entrypoints/worker/taps`; cada intercambio entra por `exploration.taps.record` a nombre de quien lo inició.
- **Las reglas** (línea base, estado, schema observado, comparación con el contrato) están en el dominio; las capacidades son `exploration.taps.*` y `exploration.interfaces.*`. Una interfaz solo se lee y se toca desde su proyecto.
- El caso de regresión creado desde una muestra queda con su ambiente.

Corregido: en Windows un tap podía abrirse sobre un puerto que ya usaba otro programa; las peticiones por partes (`chunked`) se rechazaban y ahora se reenvían.

Borrado de la v1: `observer.py`, `observer_page_host`, el Protocolo `exploration/observer_host.py` y, de `core`, `ensure_environment_for_url` y los alias que solo usaba el Observador.

## Cierre de CR-17 (2026-11-30)

Decisiones:

- **El programador es un proceso de la v2** (`entrypoints/worker/scheduler`, CLI en `entrypoints/cli/scheduler`): toma una programación vencida a la vez (`execution.scheduler.take`), corre su flujo y deja dicho qué pasó (`execution.scheduler.report`). Actúa como automatización y solo puede hacer eso y correr.
- **Qué le pasa a una programación al tomarla** (moverla antes de correr, perdida según su política, proyecto archivado, una sola vez) es una regla del dominio: `Schedule.taken`. Con una a la vez, si el programador muere las que no alcanzó a tomar siguen vencidas.
- **El resultado queda en la programación**: «ejecutada: Pasó», «ejecutada: Falló» o «no se pudo ejecutar: motivo». La v1 decía «ejecutada» aunque hubiera fallado o no hubiera podido correr.
- Pausar y activar es `execution.schedules.set_enabled`: al activarla corre desde ahora. La zona horaria propuesta es la del navegador y las semanales dicen el día.

Corregido: el candado dejaba de latir durante una ejecución larga y otro programador podía tomarlo; un fallo puntual de la base tumbaba al programador; `scripts/seed_demo.py` usaba funciones de la v1 ya borradas; importar un portable de un proyecto con integraciones fallaba siempre (y reemplazarlo duplicaba el conector).

Borrado de la v1: `schedules_host`, `schedules_list` y su Protocolo, las programaciones y el programador de `automation.py`, `DispatchPorts` / `dispatch_due` y la escritura de portables en las tablas v1.

## Cierre de CR-18 (2026-11-30)

Decisiones:

- **Un consecutivo con nombre es una entidad del proyecto** (`projects.domain.sequence`, tabla `sequences`, migración 0021) con su próximo valor, su paso y su formato, como pide el modelo de datos. Su nombre no distingue mayúsculas. `{{seq}}` es el consecutivo de la instalación y dejó de ser un ajuste. Los que había pasan a los proyectos que los usan, donde iban.
- **`{{seq}}` avanza solo con el envío que lo usa**, como decía la pantalla; la v1 lo avanzaba (y escribía en la base) en todos. El avance se hace en la base, así que dos envíos no reciben el mismo número.
- **El número se toma en una transacción corta propia** (`short_transaction`): nada queda bloqueado mientras se espera la respuesta, y un envío que falla no lo devuelve.
- Las variables que se calculan solas (`execution.variables.builtin`) tienen una sola definición, la del motor. El banco las muestra aparte de las que faltan y el lote no las pide como columnas.

Corregido: varios envíos lentos a la vez fallaban con «Error inesperado» (la base quedaba bloqueada); `{{uuid}}` y los consecutivos salían como «sin valor»; un lote los reemplazaba por vacío; `{{random:…}}` no funcionaba con una URL libre; «Obtener token» a mano no conocía las variables integradas; sin proyecto activo, un envío con error rompía el panel «Agente» del banco.

Borrado de la v1: `sequences_host` y su Protocolo, las funciones de consecutivos de `core.py`, `sequences` de `V2_RECORDS` y el registro genérico de `projects`.

## Cierre de CR-19 (2026-11-30)

Decisiones:

- **Un conjunto de datos es una entidad** (`execution.domain.dataset`, tablas `datasets` y `dataset_rows`, migración 0022) y cada fila tiene identidad: la corrida de un flujo deja dicho qué fila usó cada sorteo, y su detalle lo muestra.
- **Un sorteo refiere a su conjunto por id**, como pide el modelo de datos: renombrar el conjunto no lo rompe y un conjunto del que sortea un flujo no se elimina. La v1 lo nombraba y seguía la corrida sin datos. `{{random:…}}` sigue siendo por nombre, porque se escribe en el texto; la pantalla dice quién lo nombra.
- **Los nombres con espacios o puntos funcionan** en `{{random:conjunto.columna}}` y `{{draw:alias.columna}}`: la pantalla los ofrecía y nunca resolvían.
- El editor va por páginas, agrega y quita cualquier fila y tiene su propia dirección (`/datasets/edit`).

Corregido: un `.csv` separado por punto y coma (o tabuladores) quedaba en una sola columna; dos columnas con el mismo nombre se pisaban en silencio; en un `.json` un nulo quedaba como «None» y mezclar objetos y valores daba «Error inesperado»; se podía reemplazar el conjunto de otro proyecto por su id; un archivo demasiado grande no decía nada; el editor cargaba todas las filas a la vez.

Borrado de la v1: `datasets_host` y su Protocolo, `save_dataset`, `datasets` de `V2_RECORDS` y el registro genérico de `execution`.

## Cierre de CR-20 (2026-11-30)

Decisiones:

- **Una conexión es la política de un proyecto hacia un gestor** (`governance.connections.*`): a qué proyecto de allá, si recibe los defectos (solo una) y si deja salir la evidencia. Un proyecto puede tener varias, como en la v1; E6.4b había dejado una sola y las demás no se podían ver ni quitar. Reemplaza a `governance.defect_destination.*`.
- **Se repone «Asignar/Estado»** de un ticket (`governance.tickets.*`), que se perdió en E6.4b: lee el ticket, propone los estados a los que puede pasar y comprueba el estado antes de cambiar nada.
- La instalación puede retirar la autorización de un gestor desde la pantalla y nada sale hacia él, tampoco al probarlo.
- El valor del secreto se guarda con el gestor en la misma operación: si el gestor no es válido, no queda un secreto suelto.
- Lo que una persona escribe como ticket debe ser un número (Azure DevOps) o una clave (Jira): antes se pegaba en la dirección.

Corregido: importar un portable con una integración de Jira la perdía, y al reemplazar cambiaba el destino de los defectos del proyecto; la URL base y el sitio aceptaban cualquier texto; dos gestores podían llamarse igual; «restringido por el proyecto» salía aunque no restringiera.

Borrado de la v1: `connectors_host`, `app/integrations.py` (263 líneas), `save_integration` y el puente de una integración que no usaba nadie.

## Cierre de CR-21 (2026-11-30)

Decisiones:

- **El historial se lee por páginas y sin el detalle** (`execution.history.list`): la v1 cargaba todas las ejecuciones de todos los proyectos, con sus pasos y su evidencia, para mostrar 15 filas.
- **La retención purga corridas enteras del proyecto activo** (`execution.history.purge`), o de todos si no hay uno; antes borraba siempre de todos los proyectos aunque la pantalla mostrara uno, y dejaba flujos a medias. Antes de confirmar dice cuánto se elimina (`.purge_preview`).
- **Lo que un defecto abierto necesita se conserva**, y también una corrida que puede seguir en curso.
- Los archivos se borran después de confirmar la transacción (evento `execution.evidence_discarded`), con los videos, las capturas de cada paso y la evidencia abierta en pestaña, que la v1 dejaba en la carpeta.
- **Quién es quién tiene una sola regla** (`governance.actors.names`): el detalle mostraba el id de la programación, del agente o de una cuenta eliminada.

Borrado de la v1: `runs_host` y su Protocolo, `purge_evidence`, `user_display_name`, `fmt_time` y `STATUS_LABEL`; y de la v2, `execution.runs.delete` y `execution.executions.delete`, que nadie más usaba y dejaban los archivos.

## Cierre de CR-22 (2026-11-30)

Decisiones:

- **Verificar es una capacidad** (`defects.verify`): corre la prueba que detectó el defecto y decide. Si la prueba falló como paso de un flujo, se corre el flujo (`defects.verification_plan`), que le da lo que necesita; sola no se podía ejecutar.
- **Una ejecución que no se pudo llevar a cabo no dice nada de la corrección** (sin conexión, variable sin resolver): el defecto queda como estaba. Antes contaba como «sigue fallando».
- La verificación debe ser posterior al reporte y del mismo proyecto.
- **Un defecto sin prueba se cierra a mano** (`defects.close`), diciendo cómo se comprobó: la pantalla lo prometía y no había forma, quedaba corregido para siempre.
- **Lo que cuenta de una entrega es que el work item exista**: si después falla el adjunto o el comentario, el defecto queda entregado con su número y dice qué no fue. Antes quedaba como fallida y reintentar creaba otro.
- El documento (HTML, PDF, Word) y el PDF de la entrega salen de `defects.export`; la lista no carga la evidencia de todos los defectos.
- Leer el estado y cerrar o reactivar allá respetan la autorización actual de la instalación.

Borrado de la v1: `defects_host` y su Protocolo, `app/automation.py` y `show_run`.

Conocido: el motor de UI marca como «falló» también lo que no se pudo ejecutar (un paso inválido, sin conexión), así que en una prueba UI esa verificación cuenta como que sigue fallando.

## Cierre de CR-23 (2026-11-30)

Decisiones:

- **El paquete es nativo (`ltw.package/1`)**: un registro por archivo, en una carpeta por tipo, con la entidad tal como la guarda su módulo. Un paquete de la v1 no se lee.
- **Cada módulo recibe lo suyo con su `put_*`** (agrega o reemplaza por id, con sus reglas). Qué lleva cada tipo está en `catalog/portable_contents.py` y cómo entra en `catalog/portable_import.py`.
- **Todo en una transacción**: o entra completo o no entra nada. **La vista previa es la importación misma**, en una transacción que se revierte, así que dice exactamente lo que va a pasar.
- **Viaja todo lo del proyecto**: ajustes, prefijos, esquemas y documentos propios (y los globales que usa), consecutivos, conjuntos de datos, historias con su jerarquía, dependencias, criterios y códigos, casos de prueba, pruebas, flujos, suites, programaciones, conexiones y colecciones compartidas. El historial es opcional y ahora se puede reimportar.
- **No viajan**: secretos, lo que se envió o recibió al ejecutar, evidencias, defectos, taps e interfaces observadas, exploraciones de conversación, colecciones personales, usuarios, modelos de IA ni configuración.
- **Una credencial fija no sale** (headers de autorización, variables de nombre sensible del ambiente, del caso y del flujo, y enriquecimientos que la escriben); la que solo refiere a un secreto (`Bearer {{secret:X}}`) sí. Al importar se avisa qué prueba llega sin la suya, y reemplazar conserva las de aquí.
- **Lo que en un proyecto se identifica por su nombre es el mismo si se llama igual** (módulos, funcionalidades, consecutivos, conjuntos de datos): la v1 lo duplicaba como «(importada)» y los `{{seq:…}}` y `{{random:…}}` quedaban apuntando al otro.
- **Un gestor nuevo llega sin autorizar**: la v1 lo autorizaba al importar.
- **Reemplazar no retrocede**: la versión sigue después de la mayor de las dos, un consecutivo no repite valores y una programación de aquí conserva si está activa.
- **Aprobar es de una persona**: lo aprobado que trae un agente entra en revisión, y no cambia lo aprobado de aquí si no puede.
- **Reiniciar vacía las tablas en una transacción** (`workspace.reset`) en vez de borrar el archivo de la base, que fallaba si otro proceso lo tenía abierto; incluye la memoria del asistente y las sesiones capturadas, y deja vacía la base de la v1. `run.py --reset-workspace` usa la misma capacidad.
- **Eliminar un proyecto elimina sus esquemas y documentos propios**, que quedaban huérfanos.

Corregido (la v1 con el mismo escenario): importar como copia fallaba con un esquema propio y dejaba medio proyecto; reimportar o reemplazar fallaba con cualquier caso de prueba; un paquete con historial no se podía importar; una copia sin esquema propio habría dejado los miembros de las suites y los criterios apuntando al original (visto en su código, no ejecutado); los casos y flujos elegidos iban sin conjuntos de datos, consecutivos ni ambientes; una variable sensible de un flujo salía en el paquete; dos personas importando a la vez compartían el mismo archivo temporal.

Borrado de la v1: `portable_host` y su Protocolo, la portabilidad y el reinicio de `core`, `logs.diagnostic_package` y los adaptadores de escritura y lectura que solo usaba importar (casos, flujos, suites, programaciones, conjuntos, integraciones, componentes), con las transacciones de la base v1.

Queda para CR-28: `run.py --run` termina con error al listar fallos si la salida de Windows no es UTF-8 (imprime «✗»).

## Cierre de CR-24 (2026-11-30)

Decisiones:

- **Un solo lugar saca reportes** (`representation.reports.*`): qué documentos le sirven a cada tipo, qué registros hay, el archivo y la vista previa. Lo usan las seis pantallas y los botones de Historias, Casos de prueba, Suites y el banco; se quitaron `.export` y `.view` de `specification_reports` y `health_reports`, que quedan como datos.
- **Solo se ofrecen los documentos que muestran algo en ese reporte**: antes los seis compartían todos y la mitad salía vacía.
- **El motor es uno**: un documento hecho en el Diseñador para un reporte muestra también su texto, tablas e imágenes fijas, sus filas y fondos, y su encabezado y pie. Antes salía en blanco, porque sus campos se leían como campos propios del registro.
- **Los documentos de Suite, Caso ejecutable, Evidencia y Matriz sirven**: el Diseñador ofrece sus campos y Reportes los usa.
- **Un contenedor de un documento de reporte es una sección**: tiene título y puede ser una pestaña del visor (el Diseñador había perdido las dos cosas y guardar las borraba).
- **La evidencia es un documento más** (`representation.evidence_document`), la misma en el detalle de una ejecución, en una conversación y en Reportes, donde ahora se pueden elegir también flujos y suites.
- **Un criterio se cumple si lo que lo verifica corrió y todo pasó**: los reportes decían siempre 0, porque ese estado nunca se guarda.
- **El visor interactivo** se lee por páginas (`representation.specification_reports.pages`) y vuelve a tener su botón en Exportar.
- La vista previa de un reporte ocupa el lugar de la anterior de la misma persona, en vez de dejar un archivo cada vez.

Corregido: varios casos o suites ignoraban la plantilla elegida; las fechas salían en UTC con microsegundos; el reporte de un caso ejecutable no tenía botón desde CR-11; importar la configuración del equipo fallaba por una importación que faltaba en `common` (visto en el código; se ejercita en CR-25/CR-26).

Borrado de la v1: `reports_host`, `spec_viewer_host` y sus Protocolos, `report_catalog`, `spec_report`, `evidence_report`, `v2_render`, las plantillas y listados de `core` y lo que quedaba del detalle en `common`; y de la v2, `layout_grid` y `shared/spec_export`.

## Cierre de CR-25 (2026-11-30)

Decisiones:

- **Un modelo de IA es un conector** (`Connector` de tipo `MODEL`), como los gestores de defectos: URL, protocolo, modelo y el **nombre** del secreto de su clave. El permiso de sacar datos a la nube es la política de la instalación (`ConnectivityPolicy`). Se borra `ModelProfile` y su tabla (migración 0023, reversible).
- **El que está en uso es una referencia** (`active_model`), no una copia de su conexión y su clave: editarlo surte efecto al momento. Ya no hay «conexión directa» ni el secreto suelto `LTW_LLM_API_KEY`; una conexión que no estaba registrada pasa a ser un modelo y conserva ese secreto.
- **Cada modelo dice qué secreto o variable de entorno usa**; vacío, uno propio. La clave guardada solo viaja a la dirección guardada: si cambia a dónde va, probar pide escribirla.
- **Dejar salir datos a la nube lo decide una persona**: un agente puede registrar un modelo, no autorizarlo.
- **La configuración del equipo** (`governance.team_config.*`) es una capacidad, con la misma tarjeta en Modelos de IA y en Base de datos. Frase de 8 caracteres o más; los modelos de la nube llegan sin autorizar; no pisa un secreto que ya exista con otro valor (la clave pasa al secreto propio del modelo). El formato es `ltw.team-config/2`: un archivo exportado antes no se puede importar.
- El asistente del Banco deja elegir modelo aunque el que está en uso no pueda contestar.

Corregido: editar el modelo en uso no tenía efecto hasta volver a elegirlo; importar la configuración del equipo fallaba siempre; lo que generaba el asistente del Banco quedaba escondido en su panel plegado.

Borrado de la v1: `llm`, `team_config`, `llm_models_host`, la tarjeta de `common`, `storage_config.load` y los perfiles de `core`; y de la v2, `model_access`, `models_host` y `model_profiles`.

## Cierre de CR-26 (2026-12-01)

Decisiones:

- **La v2 funciona sobre Azure SQL** (Q-020 cerrada): dialecto propio de SQLAlchemy sobre `python-tds` (`platform/persistence/mssql_pytds.py`), sin dependencias nuevas. Desde E4.0, elegir Azure SQL no tenía efecto: la base nueva seguía en SQLite.
- **La conexión va siempre cifrada** y el certificado se comprueba (`SSL_CERT_FILE` o las raíces de certifi).
- **Una base compartida no se migra sola**: tiene que estar en la versión de la aplicación. «Preparar la base» o `run.py --prepare-storage --yes` la crean o la actualizan; «Guardar y usar» prepara solo una vacía. Una base con tablas ajenas (las de la v1 incluidas) no se toca.
- **Cambiar de base vale desde el próximo arranque**: antes, algunas llamadas cambiaban en caliente.
- **Llevar datos de una base a la otra es exportar e importar** (`portable.*`), en la dirección que se elija: todo o nada y con vista previa. La sincronización de la v1 copiaba tablas que ya nadie leía.
- **La contraseña guardada solo va a la conexión guardada.** Guardar, activar, preparar y llevar datos lo decide una persona.
- **Lo que se lee para cambiarlo se bloquea en la base compartida** (`to_change`): los códigos y las programaciones vencidas. Sin eso, seis personas a la vez recibían códigos repetidos.
- **Lo que quedó de la v1 se migra solo a la base local.** A Azure SQL llega llevándolo.
- **Una corrida suelta de la línea de comandos (`--run` sin `--persist`) nunca usa la base compartida**, aunque `LTW_BACKEND` diga Azure SQL.
- Si la base no se puede abrir, la aplicación dice por qué y cómo arrancar con la local.

Corregido: `trigger` y `rule` son palabras reservadas en SQL Server; `ISJSON` rechazaba un valor suelto (`VALUE`); `DATETIME` redondeaba a 3 ms (`DATETIME2`); una corrida dentro de otra no admite borrado en cascada en SQL Server. Las cuatro afectaban solo a esa base. Además, en la pantalla no había cómo volver a usar una conexión ya guardada sin escribir la contraseña, y «Limpiar este hilo» borraba sin preguntar.

Límites: la evidencia (capturas, trazas, videos) sigue en la carpeta de cada equipo, y los secretos en el almacén de cada equipo. `ISJSON(…, VALUE)` pide Azure SQL o SQL Server 2022.

Borrado de la v1: `azure_sql_backend`, `storage_config`, `storage_sync`, `storage_settings_host` y su Protocolo, la creación de tablas de `core` y su carpeta de evidencia.

## Cierre de CR-27 (2026-12-01)

Decisiones:

- **Una cuenta es una entidad propia** (`Account`), con sus columnas y su unicidad en la base (correo y usuario de Windows, sin distinguir mayúsculas). Migración 0024, reversible: una cuenta antigua con el correo vacío o repetido se conserva con uno provisional.
- **Entrar es una capacidad** (`governance.accounts.sign_in`), auditada también cuando falla; tarda lo mismo exista o no la cuenta. El usuario de Windows lo averigua el servidor: nadie lo dice por él.
- **Crear, cambiar o eliminar una cuenta lo hace una persona**, nunca un agente.
- **Se puede editar una cuenta y cambiar la contraseña propia** sabiendo la actual; antes solo se podía eliminar.
- **Una cuenta eliminada deja de poder actuar** aunque tenga páginas abiertas.
- **El proyecto activo es de cada persona**: era un ajuste común, y con una base compartida quien lo cambiaba se lo cambiaba a todos.
- **Un ajuste es un nombre y su valor.** Se quitan las capacidades genéricas `governance.users.*` y `governance.settings.*`, que dejaban escribir cualquier ajuste (también el token de agentes).

Borrado de la v1: `app/pages` entera, las cuentas y los registros genéricos de `core`, y las reexportaciones que ya nadie pedía; y de la v2, `login_host`, `users_host` y los registros genéricos de `governance`.

## Cierre de CR-28 (2026-12-01)

Decisiones:

- **Un protocolo y dos puertas**: `entrypoints/agents/protocol.py` valida, importa, ejecuta e informa; la línea de comandos (`cli/agents.py`) y la API (`http_api/agents.py`) solo lo abren. El fallo (`ltw.failure/1`) es el mismo de la pantalla (`execution.failure.get`); la v1 tenía su copia.
- **Quien llama es el agente**, no una persona: todo queda a su nombre y solo puede lo que el protocolo necesita. No ve secretos, cuentas ni el token.
- **Lo que aprobó una persona no lo cambia un agente** (nivel `ACT_WITH_APPROVAL`): el paquete se rechaza y dice qué historia o caso es.
- **El documento de planificación (`agents.bundle.*`) actualiza en una transacción**: todo o nada, y cada error dice dónde. Lo que el paquete no trae no cambia, y un criterio con el mismo texto o un paso igual (o en el mismo lugar) conserva su identidad, con lo que lo verifica o lo ejecuta. Un código que no es del proyecto se busca por título: reimportar lo exportado de otro proyecto no duplica.
- **Un criterio exportado está «met» si lo que lo verifica corrió y todo pasó**; el `status` que trae un paquete no se guarda.
- **Sin `--persist` no queda rastro** (`bootstrap/throwaway`): validar tampoco crea la base.
- **Códigos de salida**: un archivo ilegible es 2 (antes 1, igual que «hay fallos»).
- **Lo que se redirige sale en UTF-8**: en Windows, `--run` terminaba con error al listar los fallos.

Corregido: importar un documento inválido y enviar un cuerpo que no es JSON respondían 500; `--run` con algo que no es un objeto terminaba con un error de Python; reimportar un documento borraba los criterios que verificaba cada caso y los pasos perdían cómo se ejecutan; los casos con el mismo título en dos historias salían una sola vez en la respuesta; un paso omitido salía como fallo en el JUnit; la importación de documentos no tenía límite de tamaño.

Borrado de la v1: `agent` (709 líneas) y casi todo `core` (de 1.139 a 256 líneas: dónde están los datos y cómo se lee cada registro de la v1 al migrarlo).

Queda en `app/`: el arranque (`main`, `v2_bridge`, `logs`), la migración (`v2_migration`, `v2_templates`, `core`), para CR-30.

## Cierre de CR-29 (2026-12-01)

Decisiones:

- **Lo hablado con el asistente es un `AssistantThread`** de `governance`: uno por persona y artefacto (historia, caso de prueba o conversación guardada), en la base del workspace. Solo lo ve su dueño y se borra con su artefacto, su proyecto o su cuenta. Deja de haber archivos JSON o un SQLite aparte, y la opción de elegir entre ellos.
- **Lo que se habla antes de guardar vive en la página** y pasa al artefacto al guardarlo. Antes quedaba en un hilo «nuevo» común: la siguiente historia de cualquiera empezaba con esa conversación.
- **Recordar una conversación guarda lo hablado hasta ahí**; borrarla conserva la preferencia. Se guardan los últimos 500 turnos. En Conversaciones sigue apagado mientras no se pida.
- **El menú de memoria vuelve a Historias y Casos de prueba** (se perdió en E5.5 y E6.1).
- **El mapa de una conversación (`ConversationExploration`) tiene una fila por turno** (`ConversationNode`), con identidad. Un flujo termina en un solo turno; si se elimina, su marca desaparece. Se borra con su conversación. Migración 0025, reversible.
- **Una rama pendiente se ejecuta con el objetivo de quien llevó la conversación**; antes se perdía y usaba uno genérico.
- **El conductor MCP usa los localizadores de Playwright**, no el árbol de accesibilidad: admite todos los pasos y localizadores (también `testid`, marcos y verificar texto o valor) y una captura por paso. No actúa en una página fuera de los hosts autorizados.
- **El puente usa una versión fija** de `@playwright/mcp`, guarda sus archivos en una carpeta temporal y se cierra con la aplicación.
- `AgentRun` sigue en el modelo para lo que hace un agente por su cuenta; todavía nada lo usa.

Corregido: el modo «Extensión de Chrome (MCP)» no ejecutaba ninguna prueba (importaba un módulo que ya no existe); cuando el asistente llevaba la conversación, la corrida terminaba con error y su flujo no se guardaba; guardar un turno de una conversación marcaba como guardado el último; un turno se registraba en el mapa con los que vinieron después; lo hablado se perdía al cambiar de pestaña del Banco; un localizador de rol «exacto» no lo era.

Borrado de la v1: los registros genéricos (`shared_kernel/records`, `platform/persistence/records`, sus cinco capacidades) y la memoria en archivos.

## Cierre de CR-30 (2026-12-01)

Decisiones:

- **`app/` ya no existe.** El arranque es de la v2: `bootstrap/installation` (una carpeta de datos, su base y quién llama), `bootstrap/actors`, `bootstrap/web` y `bootstrap/main`; `run.py` solo lo abre (también `python -m feid_quality`).
- **La migración desde la v1 se borra** (M4). La última versión que la trae es el commit `d0294a3`: una instalación que todavía tenga datos de la v1 se abre una vez con él. La base de la v1 no se toca.
- **La carpeta de datos** (persistence-model §8): `FEID_QUALITY_HOME` (antes `TEST_WORKSPACE_HOME`); una carpeta `data` junto al programa, que lo hace portátil; o la del usuario. Una instalación con su carpeta `data` sigue donde estaba.
- **El actor local es `local`** (antes «v1-local») y lo migrado es de `migration`. Migración 0026, reversible.
- **Las pruebas de la v1 se borran** (42 archivos: probaban módulos que ya no existen) y se escribe una batería de la v2: `unit`, `integration`, `contract`, `e2e` y `architecture`.
- **Los demos del sistema de diseño no los registra la aplicación**, solo las pruebas.

Corregido: `scheduler.py` importaba un módulo que ya no existía; el ejecutable no incluía las migraciones de la base; el generador de contratos no conocía `web/shared`.

Borrado: `app/` (1.900 líneas), lo que solo usaba la migración, lo que nadie usaba en `src` y `check_v2_entries` (28 de 28).

## Cierre de CR-31 (2026-12-01)

Ajuste hecho después de cerrar el refactor, comparando con `main`: lo que Historias de usuario y Casos de prueba perdieron en E5.5 y E6.1.

Decisiones:

- **Un layout para «un documento que se escribe»** (`design_system/layouts/document_workspace.py`), que usan las dos pantallas: los campos en el riel, el documento en el centro, el asistente donde la persona quiera (abajo, a la derecha o en el centro) y Guardar, Archivar y Eliminar como acciones del riel. Dónde está cada cosa se recuerda por persona.
- **Cada sección del esquema es un panel del riel** (`SchemaForm.sections`): lo que el Diseñador agrupa es lo que se ve. Después van los de la pantalla: Casos de prueba, Criterios, Automatización, Ficha, Versiones y Exportar.
- **Un panel llevado al centro no se dibuja dos veces** (`workspace_layout(single_mount=True)`): en el riel queda dónde está y un botón para traerlo. Dos copias del mismo formulario no sabían lo que decía la otra. El Diseñador sigue con copias.
- **Se lleva al centro arrastrándolo o con su botón.**
- **El documento en vivo lo dibuja el motor de los reportes** (`representation.specification_reports.draft`) con lo escrito y sin guardar. Se redibuja al dejar de escribir (0,6 s), nunca por tecla.
- **«Historias relacionadas» del Diseñador vuelve a servir**: el documento de un caso de prueba empieza por su historia, con los campos que pide su esquema y los criterios que verifica.
- **Un solo chat por página** (`AssistantChat`): se dibuja donde esté, y una respuesta en camino llega aunque se lo mueva.
- **Cuándo se cumple un criterio** se decide en un solo sitio (`specification_records.met_criteria`): lo usan la cobertura, «Ver más» en Criterios y el protocolo de agentes.
- Lo que las dos pantallas muestran igual (estados, versiones, ficha, documento) está en `web/shared/document_page.py`.

Corregido: con más de un panel en el centro se tapaba lo que va fijo debajo; las fechas de Ficha y Versiones salían en UTC; un esquema sin diseño no dejaba escribir el contenido ni los criterios de una historia; las listas del documento en pantalla salían sin viñetas.

Pruebas: `tests/integration/test_documents.py` (lo que se escribe, la historia de un caso, cuándo se cumple un criterio) y `tests/e2e/test_web.py` (las dos pantallas).

## Ajustes después del cierre

Encontrados el 2026-12-01 al contrastar el manual con el producto y comprobados contra la última v1 (`f001e29`): funciones que la v1 tenía y el banco no ofrece, aunque el motor las soporta.

| ID | Ajuste |
|---|---|
| CR-32 ✅ | Editor de peticiones API: tiempo de espera por petición; extraer de un header, del código HTTP o con una expresión regular (hoy solo JSONPath); «Agregar validación del contrato»; ejecutar una prueba guardada en otro ambiente sin cambiarla |
| CR-33 ✅ | Hallazgos de la revisión del manual, comprobados uno a uno: «Crear caso» desde un componente abre con su ambiente (y «a mano» con el componente); la evidencia lleva las capturas como imagen; prefijo de defectos en Identificadores; el criterio Gherkin muestra su resumen; los informes usan los estados de las pantallas; el visor muestra los diseños visuales; programaciones editables; `{{now_*}}` en hora local; aviso de base compartida al reiniciar; la captura no promete una carpeta; versión única del producto; proyecto inexistente = «no existe»; Quasar en español |
| CR-34 ✅ | SQL Server de verdad (contenedor local, certificado propio validado con `SSL_CERT_FILE`): las 27 migraciones, `--check-storage`/`--prepare-storage`, la pantalla Base de datos, llevar los datos en los dos sentidos, retención con corridas hijas, borrar un proyecto y el recorrido de la app. Encontrado: el audit guardaba ids de artefacto de 36 caracteres y el de una interfaz observada tiene 40; SQLite no lo notaba y SQL Server rechazaba la operación entera (migración 0027) |

Brief para agente de las fallas UI ✅ 2026-12-18: `execution/application/ui_failure.py` (`ltw.failure/1` con `kind: ui_step` y un bloque `ui`: paso que falló con su definición y el mensaje del navegador, pasos hechos y no ejecutados, página donde terminó —`page` en la ejecución, la guarda el driver—, evidencia, diagnóstico `ui_element`/`data_mismatch`/`network`/`test_setup`); `failure_report.build` lo llama cuando la corrida es UI; el botón «Brief para agente» del detalle sale también en las UI (antes solo en API). Verificado en vivo con dos fallas reales (texto distinto y botón inexistente) y por la API local. Propuesta, sin hacer: un solo nombre para «Historias de usuario» / «Requisitos».

## Cierre del banco de trabajo (WB, desde el 2026-12-05)

Después del rediseño del banco (`7ba4af3`, `640cd57`, `af5fbae`, `d74c5d7`: riel, selector de vista, pestañas, barra única, misma distribución en API/UI/conversación/flujo/suite, visor con filtro, tablas compactas), lo que falta para darlo por cerrado antes de pasar al asistente de IA. Nace de la comparación con Bruno: adoptar su ergonomía sin perder lo propio (cuenta o exploración, trazabilidad, flujos, defectos, UI, conversaciones, agentes, evidencia).

Reglas para todo el bloque: primero el dominio y la capacidad, después la pantalla; lo que cambie la petición llega a motor, curl, código generado, `ltw.spec/1` (solo se agregan campos), brief de fallo, evidencia y redacción de secretos; los secretos nunca en claro; sin scripts (lo declarativo es lo que permite trazabilidad, agentes e IA). Un commit por fase; la batería al cerrar las fases que tocan el motor (1, 3) y al final.

Decisiones (2026-12-05):

- **Lo importado va a Colecciones**, el espacio libre, desde donde se convierte en prueba. Abierta su relación con Componentes y proyectos: Q-024.
- **Redirecciones**: por omisión no se siguen (se prueba exactamente lo que responde el servicio); seguirlas es un ajuste por petición; al importar se respeta lo que traía el origen.
- **Mock servers**: después del asistente de IA (fuera de este cierre).
- **Modo oscuro**: para toda la aplicación, banco incluido.

| ID | Fase | Qué | Estado |
|---|---|---|---|
| WB-1 | 0 · Cierre técnico | Batería completa (4 commits del banco sin pytest) y corregir lo que aparezca || ✅ 274 pruebas en verde (2026-12-05) |
| WB-2 | 0 | Pruebas mínimas de lo nuevo: `execution.responses.query`, cambio de vista con lo que se lleva, favoritas || ✅ dominio (guardar sin cambios), `execution.responses.query`, favorita y cambio de vista (web) |
| WB-3 | 0 | Verificar en vivo el editor de aserciones dentro de Casos de prueba (comparte el componente) || ✅ en vivo: una fila por regla también en el diálogo de pasos |
| WB-4 | 0 | Ctrl+S / Guardar sin cambios: no crea versión nueva, dice «Sin cambios» || ✅ el dominio ya no versionaba; el banco ahora dice «Sin cambios: sigue en la vN» (el v2 visto venía de completar una prueba sembrada a mano) |
| WB-5 | 1 · Modelo de la petición | Tipos de cuerpo: JSON, texto, XML, formulario (`x-www-form-urlencoded`), multipart con archivos, GraphQL | ✅ 2026-12-05. WB-5a: `body_mode` (JSON por omisión, no se guarda) con texto, XML, formulario, multipart, GraphQL y ninguno; motor, curl, `ltw.spec/1`, selector en Body. WB-5b: archivos de multipart como adjuntos en la base (tabla `attachments`, migración 0028, del proyecto; la prueba guarda la referencia), límites configurables por archivo (5 MB) y por petición (20 MB) en Configuraciones (`governance.limits.*`), el motor resuelve y valida antes de enviar; viajan con Importar/Exportar (una copia los remapea) y se borran con el proyecto. Pendiente menor: un adjunto que ninguna prueba usa queda en la base hasta borrar el proyecto |
| WB-6 | 1 | Auth por petición: heredar del ambiente (omisión), ninguna, Bearer, Basic, API Key, OAuth2 (client credentials y password, con renovación) | ✅ 2026-12-05: un `AuthSpec` (`shared_kernel/auth.py`, no en `execution`: también lo valida `materialization` al guardar, y los módulos no se importan entre sí) para petición y ambiente; API Key en header o query; OAuth2 con token solo en memoria hasta su expiración y reintento ante 401; pestaña **Auth** en el banco (punto si no hereda) y Basic/OAuth2 en Ambientes con el mismo editor; `ltw.spec/1` acepta `auth` por caso; historial y brief dicen cuál salió, sin valores |
| WB-7 | 1 | Ajustes por petición: seguir redirecciones (no por omisión), verificar TLS, tiempo de espera | ✅ redirecciones ✅ (2026-12-05): `follow_redirects` en el paso, el motor y `ltw.spec/1`; cada salto en historial, detalle, evidencia y brief (curl `-L`); aviso ámbar y etiqueta visibles; máx. 10; Authorization no cruza de origen. TLS ✅ (2026-12-05): `verify_tls: false` (solo se guarda si está apagado), cliente sin verificar solo para esa petición, etiqueta roja y aviso, anotado en historial, detalle, evidencia y brief (curl `-k`), `ltw.spec/1` |
| WB-8 | 1 | Parámetros de ruta: `/users/:id` con su tabla | ✅ (2026-12-05): `technical.path_params`, sección Ruta en Params (la arma `execution.requests.placeholders`), vista previa en color, un `:nombre` sin valor detiene el envío, curl y `ltw.spec/1`. Además: las filas desactivadas se conservan (`technical.disabled`) |
| WB-9 | 1 | Descripción por fila en Params, Headers y Variables | ✅ (2026-12-05): `technical.descriptions` (solo lo que dice algo, de nombres presentes; lo existente no cambia), columna en la tabla compacta, `ltw.spec/1` |
| WB-10 | 2 · Interoperabilidad | Importar Postman v2.1, Bruno, Insomnia v4 y HAR a Colecciones (carpetas, variables, auth, cuerpo); lo intraducible se reporta | ✅ 2026-12-05 (Q-024: a + ambientes): traductores puros en `exploration/domain/importers` (Postman .json o .zip con ambientes, Bruno .zip, Insomnia v4, HAR sin recursos de página ni ruido del navegador y sin repetidas); vista previa y aplicación todo o nada (`exploration.collections.import_preview` / `import`); destinos = ambientes por URL base (reusa el de la misma URL, crea los del archivo; nunca componentes); credenciales → nombres de secretos a crear; carpeta por elemento (migración 0029); variables de colección (ambiente < colección < petición, también en las {{variables}} sin valor); al convertir se sugiere el componente por la operación que llama (`test_items.components.suggest`) |
| WB-11 | 2 | Exportar colecciones o pruebas a Postman y Bruno | ✅ 2026-12-05: escritores puros (`postman_writer`, `bruno_writer`) sobre la misma colección normalizada de WB-10, que vuelve a importarse sin pérdida; ambientes como `{{baseUrl}}` (uno por ambiente si hay varios), credenciales como variables sin valor, auth heredada explícita en cada petición, reglas como tests chai (`scripts.py`; lo sin equivalente fiel se avisa); `exploration.collections.export_client` y `materialization.implementations.export_client` (una carpeta por componente); menú de la colección y botón en Pruebas |
| WB-12 | 2 | Generar código (`</>`): curl, Python, JavaScript, C#, Java…; reemplaza «Copiar como curl» | ✅ 2026-12-05: `execution/application/snippets.py` (puro) para curl, Python, JavaScript, C#, Java, PowerShell y Go; la petición que enviaría el banco (variables conocidas, `:parámetros`, auth efectiva, redirecciones, TLS, tiempo); secretos como variables de entorno, nunca en el código; `execution.requests.code` reemplaza a `execution.requests.curl` (eliminada; el curl del brief de fallos sigue); probado ejecutando el Python, el curl y el JavaScript generados contra el sample_app |
| WB-13 | 3 · Ejecución | Timeline: lo enviado, redirecciones y tiempos (DNS, conexión, TLS, primer byte), en la evidencia | ✅ 2026-12-05: del envío real (extensión `trace` de httpx, sigue en cada redirección), por salto: conexión (DNS + TCP: httpx no los separa), TLS, envío, espera del primer byte y descarga; conexión reusada señalada; `response.timeline` en historial, pestaña **Tiempos** del banco (cascada), detalle de la ejecución, `ltw.evidence/1` y su documento, y el brief de `ltw.failure/1` |
| WB-14 | 3 | Cookies de la pestaña o del ambiente: ver, editar, limpiar | ✅ 2026-12-05: frasco por persona y ambiente (u origen con URL completa), solo en memoria como los tokens OAuth2 (el almacén de credenciales no admite valores grandes); lo usan solo los envíos del banco (corridas programadas, flujos y suites empiezan limpios); `Set-Cookie` de todos los saltos se guarda; historial con nombres (enviadas / recibidas), valores tapados como secretos; `execution.cookies.get/put`; botón 🍪 y «🍪 n · +m» en la respuesta |
| WB-15 | 3 | Respuesta: Headers en tabla con contador, copiar/guardar el cuerpo, vista previa HTML | ✅ 2026-12-05: «Headers (n)» en tabla compacta con filtro, copiar uno o todos; cuerpo con copiar y guardar según su tipo (json/html/xml/txt, por Content-Type o su forma); HTML como «Vista previa» en un iframe `sandbox` sin scripts; resaltado de HTML y XML |
| WB-16 | 3 | Certificados de cliente (mTLS) y proxy por ambiente, el certificado como secreto | ✅ 2026-12-05: `attributes.connection` del ambiente con nombres de secretos (`domain/connection.py`); el secreto del certificado es la ruta al `.pem`/`.pfx`/`.p12` o el PEM (el almacén de Windows rechaza valores de ~3 KB: un PEM no cabe; probado), clave y contraseñas aparte; contexto TLS del sistema con el certificado (`client_tls.py`, PEM a archivo temporal solo mientras se carga); proxy http(s) con usuario y contraseña-secreto; para todas las peticiones API del ambiente, no para UI; historial (`client_certificate`, `proxy` sin credenciales), brief y curl (`--cert`, `--proxy`); probado contra un servidor que exige certificado (archivos, PEM y .pfx) y un proxy |
| WB-17 | 4 · Organización | Carpetas anidadas en las colecciones, con arrastrar para mover | ✅ 2026-12-05: la carpeta es la ruta de cada elemento (`A / B`) y la colección guarda las vacías (`attributes.folders`); mover un elemento (a una carpeta, antes de otro), crear, renombrar, mover y eliminar carpetas (lo que tenía sube; nunca borra) — `exploration.collections.items.move` y `folders.*`; árbol anidado y plegable con arrastrar y soltar (HTML5) en el banco, solo dentro de su colección |
| WB-18 | 4 | Docs en Markdown por prueba, elemento y carpeta; se exportan con los reportes | ✅ 2026-12-05: panel **Documentación** del inspector (Ver/Editar) sobre `draft.docs`: en una prueba `attributes.docs` (versionado con ella), en un elemento su `note`; carpetas (`attributes.folder_docs`, la sigue al renombrar/mover) y colección (`description`) desde su menú; `document_blocks.from_markdown` la lleva a los documentos (HTML, PDF, Word, Markdown) de la colección; viaja en Postman (`description`) y Bruno (`docs`, `folder.bru`) de ida y vuelta, y al exportar pruebas. Pendiente: la evidencia de una ejecución todavía no incluye la documentación de su prueba |
| WB-19 | 4 | Búsqueda global (Ctrl+K): pruebas, colecciones, historial, flujos, suites | ✅ 2026-12-05: `exploration.search` (pruebas, flujos y suites del proyecto, elementos de las colecciones que se ven, historial propio sin repetir el mismo envío) por nombre, método, dirección, carpeta y colección; orden: empieza con, el nombre lo tiene, otro campo, luego por tipo; paleta Ctrl+K (y lupa junto a «Filtrar») con ↑/↓, Enter, Esc |
| WB-20 | 4 | Atajos: Ctrl+E (ambiente de la pestaña) y ayuda de atajos (`?`) | ✅ 2026-12-05: Ctrl+E abre la lista de ambientes de la pestaña (bloqueado en el navegador); `?` fuera de un campo de texto abre la ayuda con todos los atajos (lo decide el navegador, que sabe dónde está el foco: `emitEvent`); la lista corta del banco vacío los incluye |
| WB-21 | 4 | Vista del banco con varios tipos a la vez | ✅ 2026-12-05: el foco es una combinación (`api,ui`; uno solo o ninguno siguen igual, así que `/cases`, `/ui-cases` y `/chat` no cambian); selector múltiple que aplica al cerrarse; árbol, historial, colecciones, pestañas y «Nueva» filtran por esos tipos; flujos y suites solo en el banco completo |
| WB-22 | 4 | Variables resaltadas dentro del campo de la dirección, no solo debajo | ✅ 2026-12-05: `design_system/components/highlighted_input.py`: el input sigue siendo un input (texto transparente, cursor visible) sobre un espejo coloreado que pinta el navegador en cada tecla y sigue el desplazamiento; el servidor manda el estado de cada `{{variable}}` y `:parámetro` (ok · auto · missing) desde `execution.requests.placeholders`; la vista previa coloreada de abajo se retiró (quedan las insignias) |
| WB-24 | 6 · Aspecto | Modo oscuro desde los tokens: claro, oscuro o el del sistema, por persona; toda la aplicación | ✅ 2026-12-05: superficies, bordes y textos son variables CSS (`--ltw-*`) con un valor claro y otro oscuro (`tokens.THEME_CSS`), así que los estilos escritos con tokens siguen el tema solos; los grises y fondos suaves de Tailwind/Quasar tienen su versión oscura dentro de `@layer theme` (entre capas gana el `!important` más temprano: sin capa no pisan los de Quasar); botón de tema en el encabezado (Como el sistema · Claro · Oscuro) que cambia sin recargar y se recuerda por persona (`remembered('theme')`), también en el login; colores fijos de las pantallas (banco, cookies, colecciones, Historias, detalle de ejecución, tiempos, documentos, CodeMirror) pasados a tokens |
| WB-25 | 6 | La densidad compacta en las demás pantallas que lo necesiten | ✅ 2026-12-06: la regla dejó de ser del banco (`.wb-compact`) y pasó a `tokens.THEME_CSS` para todos los campos con borde de la aplicación (línea fina gris, texto de 13 px, etiqueta de 12 px; también en diálogos, que viven fuera de la pantalla); sigue el tema claro/oscuro. Probado en Ambientes, Base de datos y Banco |
| WB-26 | 7 · Cierre | Capturas del manual nuevas; capítulos 6, 8 y 10, KNOWN_LIMITATIONS, madurez del README, CHANGELOG |✅ 2026-12-06: los capítulos 6, 8 y 10 ya describían cada función al cerrarla; ahora cuatro capturas nuevas (búsqueda Ctrl+K, tiempos, código de la petición, modo oscuro; el generador del manual da su tipo a los JPG); KNOWN_LIMITATIONS al día (la línea «sin importadores ni OAuth2» era falsa; límites de importar/exportar, cookies, certificado, adjuntos, tema) y madurez en README y en Inicio (Beta: el cliente tipo Postman del banco); CHANGELOG con lo añadido del banco. Pendientes menores que quedan como límite documentado: los adjuntos que una prueba deja de usar no se borran hasta borrar el proyecto; la evidencia no lleva la documentación de la prueba |
| WB-27 | 7 | Recorrido completo en vivo, con un Postman y un HAR reales importados |✅ 2026-12-07: en el navegador, importar un Postman v2.1 (4 carpetas, 8 peticiones, Bearer de colección, Basic, `:id`, formulario con fila apagada, texto, scripts) y un HAR con la forma de Chrome DevTools (5 peticiones): la vista previa cuenta peticiones y carpetas, enlaza `{{baseUrl}}` con el ambiente Local, lista los secretos por crear y avisa de los scripts que no se importan; enviadas desde el árbol (Health, Un item con `:id`, Formulario → `campo=uno` sin la fila apagada, Texto, Basic con el secreto de una variable de entorno, Bearer heredado de la colección) dieron lo esperado; las del HAR con `Authorization` se detienen sin enviar mientras falte su secreto. Los archivos son sintéticos (armados a mano con la forma de los reales, contra sample_app), no exportados por Postman ni por Chrome; colecciones borradas al terminar |
| WB-28 | 7 | Batería en verde y commit de cierre; se pasa al asistente de IA |✅ 2026-12-07: batería completa en verde (532); la primera corrida falló una prueba de la entrega (el manual solo admitía imágenes PNG y las cuatro capturas nuevas eran JPG): se convirtieron a PNG y se repitió entera |

Decisiones de la fase 1 (2026-12-05): los archivos de multipart se guardan en la base (adjuntos de `materialization`, hasta 5 MB por archivo) para que viajen con la prueba en una base compartida y con Importar/Exportar; OAuth2 con *client credentials* y *password* (*authorization code*, después); un solo `AuthSpec` para el ambiente y la petición (quedó en `shared_kernel`, ver WB-6) (el ambiente también gana Basic y OAuth2); parámetros de ruta con `:nombre`, además de las `{{variables}}`.

WB-23 Mock servers (desde el contrato OpenAPI, las interfaces observadas y las respuestas fijadas): hecho tras el asistente de IA (ver tabla del asistente).

## Asistente de IA (después del banco)

Decisión (2026-12-07): empezar por **explicar y diagnosticar fallos**, que ya existía para corridas y respuestas del banco (`execution.failure.explain`, con vista previa de lo que sale y respeto del permiso de la nube). Etapas: **AI-1** pruebas de la explicación y que una respuesta ≥ 400 cuente como fallo; **AI-2** la explicación donde se ve el fallo; **AI-3** la documentación de la prueba y de la colección en el contexto; **AI-4** preguntas de seguimiento sobre el mismo fallo, en un hilo de la persona.

| ID | Estado |
|---|---|
| AI-1 | ✅ 2026-12-07: dos pruebas de integración (vista previa sin enviar y sin el secreto; sin modelo y con un modelo de la nube no autorizado se rehúsa) y `failing()` cuenta `outcome` FAILED, no solo ERROR |
| AI-2 | ✅ 2026-12-07: `shared/failure_explanation.py` (vista previa → preguntar → respuesta), usada en el panel Asistente IA (que dejó su copia), en un diálogo junto a la respuesta del banco («Explicar con IA») y en el detalle de una ejecución fallida; verificado en vivo con el modelo local en uso |
| AI-3 | ✅ 2026-12-07: `ExplainInput` gana `documentation` (lo escrito en la pestaña, también sin guardar; vacío en una corrida guardada: la de su prueba) y `collection_item_id` (aporta la documentación de la colección y de cada carpeta, de afuera hacia adentro: `exploration.item_documentation`); va después del informe, como «Documentación del equipo», con tope de 4000 caracteres por pieza y los secretos quitados; el prompt dice que son datos, no instrucciones. Dos pruebas de integración y verificado en vivo (se ve en la vista previa) |
| AI-4 | ✅ 2026-12-07: `execution.failure.follow_up` (mismo informe y documentación, las últimas 8 intervenciones y la pregunta; el modelo no recuerda entre preguntas, así que todo va en cada una; si no cabe todo, cede el informe, nunca la pregunta ni lo último dicho); campo «Preguntar» bajo la explicación. **Decisión: la conversación no se guarda** (vive en la ventana): una prueba sin guardar no tiene artefacto al que colgar un `AssistantThread`, y guardarla pediría un tipo de asunto nuevo para corridas y su borrado con ellas; si se necesita, es un paso aparte. Una prueba de integración y verificado en vivo |
| AI-5 | ✅ 2026-12-08: `materialization.assertions.propose` (SUGGEST): desde la respuesta observada (y la documentación de la prueba) el modelo propone reglas con su razón; cada una pasa la misma validación que una escrita a mano (`assertion_problem`), las inválidas y las repetidas se descartan (las inválidas se informan) y las que quedan se **prueban contra esa misma respuesta** (`execution.check_rules`): las que se cumplen vienen marcadas y primero, las que no, sin marcar y con lo encontrado. Se agregan a las que ya hay, nunca las reemplazan; sin `send` solo muestra lo que saldría (sin secretos ni `Set-Cookie`). Botón «Proponer con IA» en Pruebas del banco. Dos pruebas de integración y verificado en vivo. De paso, dos defectos previos del editor de reglas: `tests_refresh()` llamaba la vista en vez de refrescarla (la lista no se redibujaba tras «Generar pruebas» ni «Agregar validación del contrato») y la tabla se encogía a 2 px con reglas altas (`shrink-0`) |
| AI-6 | ✅ 2026-12-08: `materialization.cases.propose` (SUGGEST): para la operación del contrato que corresponde a la petición (la de su componente, o la de cualquier componente del proyecto) y partiendo de la petición como está, el modelo propone **casos nuevos**: negativos, de límites y válidos distintos, cada uno con su razón, el código esperado y, si quiere, reglas extra. Lo que un caso no cambia lo toma de la petición base; los que repiten la base o a otro caso se omiten, y los que no traen nombre, un código HTTP, valores simples o reglas válidas se descartan y se informan. Cada caso dice si el contrato declara ese código. «Proponer casos con IA» (Pruebas del banco) muestra primero lo que saldría (sin secretos) y abre lo marcado como **pestañas nuevas, sin enviar ni guardar**; el `{id}` del contrato pasa a `:id`, que es como el banco reconoce los parámetros de ruta. Dos pruebas de integración y verificado en vivo. La búsqueda de la operación se comparte ahora con `execution.requests.contract_rule` |
| AI-7 | ✅ 2026-12-08: `materialization.bench_agent.step` (SUGGEST): el modelo trabaja sobre la petición abierta del banco **con herramientas**, en un protocolo JSON propio (`{say, calls}`; sirve igual con los dos protocolos de modelos, sin depender de las llamadas a herramientas nativas). Herramientas de **lectura**, contestadas dentro del mismo turno y hasta 3 rondas: `find_operations`, `read_operation` (contratos del proyecto) y `read_response`. Herramientas que **cambian algo**, que el modelo nunca ejecuta: `set_request` (método, ruta, nombre, query, headers, cuerpo, parámetros de ruta; sin credenciales ni cookies), `add_assertions` (cada regla pasa `assertion_problem`: las válidas siguen, las otras se informan) y `send`. Vuelven como propuestas que la persona marca y aplica; enviar pide confirmación cada vez; **guardar no es una herramienta**. Lo aplicado y lo que devolvió un envío se le devuelven al modelo, que sigue. Diálogo «Asistente del banco» (✦ en la barra de la petición): vista previa de lo que sale (sin secretos ni `Set-Cookie`), conversación solo en memoria. Dos pruebas de integración y verificado en vivo (leer, proponer, aplicar, cancelar un envío, enviar y seguir) |
| AI-8 | ✅ 2026-12-08: **la conversación se guarda para una prueba guardada** (revierte la decisión de AI-4 solo en ese caso). Reutiliza el hilo del asistente que ya existe (`governance.assistant_threads.*`, uno por persona y por prueba: solo lo ve quien lo habló, tiene su interruptor «recordar», se borra con la prueba y se ve y se olvida en Configuración), así que **sin tipo de asunto nuevo ni migración**: cuelga de `TEST_IMPLEMENTATION`. La explicación de un fallo (AI-4) y el asistente del banco (AI-7) comparten ese hilo; un turno puede ser ahora de tipo `note` (lo aplicado, lo que devolvió un envío). En el banco, «Recordar lo hablado sobre esta prueba» y «Olvidar lo hablado». Una pestaña sin guardar sigue sin guardar (no hay artefacto al que colgarla). Límite conocido: el hilo es por prueba, no por fallo; una explicación nueva se agrega tras lo anterior, introducida con un turno propio. Una prueba de integración y verificado en vivo (explicar, preguntar, recargar, ver lo hablado desde el asistente, olvidar) |
| AI-9 | ✅ 2026-12-12: **el asistente importa un contrato** (`import_contract`). Dos herramientas nuevas en el protocolo de AI-7: `list_components` (lectura, dentro del turno: los componentes del proyecto y cuántas operaciones trae su contrato) e `import_contract {url, component, tags}` (cambio). El modelo nunca descarga ni escribe: la propuesta se valida (http/https, componente por nombre y que exista **en el proyecto**; si no, se descarta diciendo cuáles hay) y vuelve con botón propio **Importar…**, que, como `send`, **no entra en «Aplicar las marcadas»** y pide confirmación cada vez mostrando la dirección, el componente, el alcance (todo o solo etiquetas) y que liga o registra el ambiente del servidor. Al confirmar la pantalla reutiliza `test_items.components.contract.fetch` + `.attach` (las de la pantalla de Componentes): sin capacidad ni código de importación nuevo. Si pidió etiquetas que el contrato no declara no se escribe nada y se avisa; lo hecho se le cuenta al modelo, que sigue. Una prueba de integración y verificado en vivo contra un contrato servido por una API real (importar, ver el componente con sus 4 operaciones y su ambiente, rechazo por etiqueta). De paso: el aviso de error de `send` e `import_contract` se perdía porque se mostraba desde el diálogo de confirmación ya cerrado; ahora usa el cliente capturado (`notify_on`) |
| AI-10 | ✅ 2026-12-12: **el asistente deja la petición en una colección** (`save_to_collection`). Herramientas nuevas en el protocolo: `list_collections` (lectura: las que la persona ve, si son compartidas o personales y cuántos elementos tienen) y `save_to_collection {collection, name?, note?}` (cambio). La colección se resuelve **por nombre en el servidor**: si existe se usa; si no, la propuesta dice que creará una **nueva y personal** (el modelo nunca comparte ni elige carpeta). Como `send` e `import_contract`, tiene botón propio **Guardar…**, no entra en «Aplicar las marcadas» y pide confirmación cada vez. «Prueba» aquí es un elemento de colección (algo a mano que nunca cuenta), **no** una prueba del proyecto: eso sigue sin ser herramienta. Se reutiliza lo que ya guardaba «Agregar a una colección»: se extrajo `collections_view.store_item` (crear la colección si hace falta + `items.add`) y `_became`, y el diálogo y el asistente comparten ambos. Una pestaña sin guardar pasa a ser el elemento (como «Guardar» → colección); una que viene de otro lado deja una copia. Una prueba de integración (que preguntar no crea nada) y verificado en vivo: colección nueva, luego la misma por nombre sin duplicarla, respuesta fijada. De paso, el diálogo del asistente se crea ahora en `client.content`: al guardar, el editor se redibuja y se llevaba el diálogo con él |

| WB-23 | ✅ 2026-12-12: **mock servers** en el Observador. `Mock` (entidad de `exploration`, tabla `mocks`, migración 0030, puerto único compartido con los taps) ligado al contrato de un componente. Servidor genérico `platform/http/mock_server.py` (no conoce módulos; responde el preflight CORS) y `worker/mocks.py` (en memoria, como los taps) que preguntan a `exploration.mocks.respond` qué contestar: la operación se busca por método y plantilla (la más literal gana; respeta la ruta base de `servers`) y se responde con **la respuesta fijada** en una colección visible, si no **la última muestra buena** del Observador, si no **el contrato** (ejemplo declarado o armado del esquema, `mock_response.example_from_schema`). `X-Mock-Status` pide otro código declarado; ruta desconocida = 404 con las rutas del contrato; `X-Mock-Source` dice qué respondió. Verificado en vivo (fijada, contrato, 404, preflight, contador). |
| WB-23b | ✅ 2026-12-12: **retardos y escenarios** en los mocks (migración 0031: `delay_ms` y `rules`). Retardo general del mock, por paso y por llamada (`X-Mock-Delay`, tope 10 s). Un escenario es, por operación del contrato, una **secuencia de pasos** (código, espera opcional, cuerpo opcional: sin cuerpo, el que el contrato declara para ese código) que se queda en el último o vuelve a empezar; gana a fijada/observada/contrato y `X-Mock-Status` gana a todo. El estado (cuántas veces contestó cada ruta) vive en memoria en el worker y se reinicia al detener o con el botón ↻: la capacidad `respond` sigue sin estado (recibe los contadores). `exploration.mocks.update` guarda todo de una vez y exige que cada escenario sea una operación del contrato. Diálogo «Escenarios» en la tarjeta. Verificado en vivo (503 con 400 ms y luego 200, X-Mock-Delay 700 ms, prioridad de X-Mock-Status, reinicio). |
| WB-23c | ✅ 2026-12-13: **reglas por contenido de la petición**. Un escenario gana `when`: condiciones (todas) sobre la **query**, una **cabecera** o un campo del **cuerpo** JSON (`$.a.b[0]`; sin campo, el cuerpo como texto) con `equals`, `contains`, `regex`, `exists`, `missing`. Para una operación, primero los escenarios con condiciones en su orden y luego el que no tiene (solo uno sin condiciones). `respond` recibe el cuerpo y las cabeceras (sin `Authorization`, `Proxy-Authorization`, `Cookie`: ni llegan ni se pueden condicionar) y cada escenario cuenta aparte (`MÉTODO /ruta#n`; el número es su lugar en la lista). Sin migración (viaja en `rules`). Diálogo con filas de condiciones. Verificado en vivo (query `tenant=acme` sigue el escenario, sin ella o con otro valor no). |
| WB-23d | ✅ 2026-12-13: **plantillas en las respuestas del mock**. El cuerpo de un paso de escenario admite `{{query.x}}`, `{{header.x}}`, `{{path.x}}` (parámetros de la ruta del contrato), `{{body.a.b[0]}}`, `{{body}}`, `{{uuid}}`, `{{now}}`, `{{timestamp}}` y `|valor por defecto` (`domain/mock_template.py`, puro, sin migración). Cuerpo con forma de JSON: los valores se escapan como texto de cadena (una comilla de la petición no rompe la respuesta); objetos y listas se insertan como JSON. Una plantilla desconocida se rechaza al guardar el escenario (no queda literal en silencio). Solo en cuerpos de pasos (lo fijado y lo observado son capturas y no se tocan). Se movieron `json_at`/`text_of` a `mock_template` (las usan también las condiciones). Verificado en vivo (id de la ruta, query, cabecera con comillas, uuid, valor por defecto). Fuera: plantillas en lo fijado/observado y estado compartido entre llamadas |
| WB-23e | ✅ 2026-12-13: **funciones en las plantillas**. Un mini-lenguaje de expresiones (`domain/mock_template.py`: lector recursivo, sin `eval`) con llamadas anidadas a un conjunto cerrado: `upper`, `lower`, `title`, `trim`, `length`, `concat`, `replace`, `substr`, `default`, `add`, `sub`, `mul`, `random_int`, `pick`, `now([seg])`, `date(valor, [formato])`, `base64`. Argumentos: referencias, textos entre comillas o números; `\|valor` sigue valiendo en el primer nivel. Se analiza **al guardar** (función desconocida, número de valores o sintaxis incorrecta → se rechaza), tope de 8 niveles y de 1 MB de salida. Encontrado en vivo: `{"n": {{add(query.n, 1)}}}` sin su dato daba `"n": ,` (JSON roto); ahora un valor vacío fuera de cadena en un cuerpo JSON se escribe `null`, y el valor por defecto también se escapa. Verificado en vivo (anidadas, aritmética, fecha con desfase, base64, escape de comillas, `null`). Fuera: condicionales/bucles en la plantilla |

Sigue abierto: nada del backlog. Otras herramientas del banco quedarían por pedirse, cada una con su confirmación.
