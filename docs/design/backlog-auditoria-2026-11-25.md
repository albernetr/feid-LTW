# Backlog — Auditoría completa de la aplicación (2026-11-25)

Generado a partir de una auditoría en 5 partes (núcleo/dominio, reportería, especificación HU/TC,
pruebas/automatización, workspace/infra/LLM) sobre los ~28.000 líneas de `app/`. Cada ítem tiene un ID
estable (para referenciarlo en commits/PRs), prioridad, archivos afectados y un criterio de qué significa
"hecho". Prioridad = impacto real (corrección/seguridad) × costo de no arreglarlo pronto, no tamaño.

Leyenda de prioridad: 🔴 Alta (corrección/seguridad, o bloquea la migración en curso) · 🟡 Media
(mantenibilidad real, sin bug activo) · 🟢 Baja (limpieza, sin urgencia).

---

## Seguridad

### SEG-1 🔴 `recorder.py` no enmascara secretos al importar Codegen
Un script de Playwright Codegen con un valor tecleado literal (p. ej. una contraseña en un `.fill(...)`) se
importa y persiste tal cual en los `steps` de un caso UI — sin pasar por el mismo enmascarado que
`observer.py` sí aplica a datos de tráfico HTTP equivalentes (`SENSITIVE_KEY`, `app/observer.py:22`).
- **Archivos**: `app/recorder.py` (`capture_session`, `import_codegen`), reusar criterio de
  `app/observer.py:22` (`SENSITIVE_KEY`)/`_bounded`.
- **Hecho cuando**: importar un script de Codegen con un valor que matchea `SENSITIVE_KEY` (o un heurístico
  equivalente sobre el nombre del campo/selector) lo enmascara antes de guardarse, con un test que lo cubra.

---

## Corrección / riesgo funcional

### COR-1 🔴 Dos motores de resolución para el mismo Diseño visual de reporte
La vista previa dentro del Diseñador (`domain_render.py`/`domain_resolve.py`) y la generación real desde
`/reports/<slug>` (`layout_to_blocks`/`_node_to_block` en `report_designer.py:321-486`) son dos
implementaciones paralelas del mismo cálculo. `domain_render.py:16` ya admite que la versión de
`report_designer.py` es "now-unused" en el Diseñador, pero `reports.py:16,102-109` la sigue usando para
exportar. Riesgo: lo que el usuario ve en la vista previa puede no ser lo que se exporta.
- **Archivos**: `app/pages/reports.py`, `app/pages/report_designer.py` (`layout_to_blocks` y compañía),
  `app/domain_render.py`, `app/domain_resolve.py`.
- **Hecho cuando**: `reports.py` genera el documento real con `domain_render`/`domain_resolve` (el mismo
  camino que usa la vista previa del Diseñador), y `layout_to_blocks`/`_node_to_block`/
  `_resolve_field_value`/`_resolve_related_value`/`_resolve_table_field_value`/`_resolve_listing_cell`/
  `_listing_table_block` en `report_designer.py` se borran (ya no tendrían caller).
- **Nota**: subsume la rama `source='manual'` duplicada (`report_designer.py:457-470` vs
  `domain_render.py:234-238`).

### COR-2 🔴 `agent.ensure_project()` diverge de `core.create_project()`
Un proyecto creado vía API/CLI del protocolo de Agente (`agent.py:288-296`) no valida nombre duplicado
(`core._project_name_taken`) ni adopta las plantillas globales `is_builtin` que sí adopta
`core.create_project` (`core.py:315-327`). Dos caminos para "crear proyecto" con reglas distintas, sin
documentar como limitación consciente.
- **Archivos**: `app/agent.py:288-296`, `app/core.py:315-327`.
- **Hecho cuando**: `ensure_project` reusa `core.create_project` (o su misma validación + adopción de
  templates) en vez de reimplementar el upsert a mano.

### COR-3 🟡 `spec_viewer.py` no conoce los Diseños visuales (`report_layouts`)
`spec_viewer.py:11` (`_output_templates`) solo lee `core.visible_templates('output', 'report', pid)` —
exclusivamente plantillas clásicas. Si un proyecto solo tiene Diseños nuevos para HU/TC, el visor
interactivo (botón "tab" en `/stories/view`, `/test-specs/view`) queda vacío aunque ese mismo reporte sí se
pueda generar desde `/reports`.
- **Archivos**: `app/pages/spec_viewer.py`.
- **Depende de**: resolver primero COR-1 (para no construir el visor interactivo contra el motor que se va
  a borrar).
- **Hecho cuando**: `spec_viewer.py` ofrece ambas fuentes, igual que ya hace `reports.py::_source_select`.

### COR-4 🟡 Plantillas de entrada del Diseñador no llegan a los catálogos de plantilla de salida
`_clean_layout_input_template_ids` y `custom_field_catalog` (`core.py:1779-1858`) solo miran
`list_items('spec_templates')` con `kind='input'` — no `core.visible_input_templates()`, que ya fusiona
spec_templates clásicas con las plantillas de entrada nuevas autoradas en el Diseñador
(`_domain_input_templates`, `core.py:1454-1483`). Una Plantilla de entrada creada en el Diseñador puede
asignarse a una Historia/Caso de prueba, pero no puede elegirse como fuente de `input_template_ids` en un
diseño de reporte de salida.
- **Archivos**: `app/core.py:1779-1795` (`_clean_layout_input_template_ids`), `app/core.py:1842-1858`
  (`custom_field_catalog`).
- **Hecho cuando**: ambas funciones usan `visible_input_templates`/`get_input_template` en vez de
  `list_items('spec_templates')` directo.

### COR-5 🟢 Triple chequeo "¿este Caso está en uso en una Suite?" con lógica repetida a mano
`cases.py:116`, `ui_cases.py:150` y `ui_cases.py:338` repiten
`[s for s in core.list_items('suites') if X['id'] in s.get('case_ids', [])]` — depende del campo legacy
`case_ids` que `core.save_suite` deriva de `steps`; si se desincroniza, los tres sitios rompen en silencio.
- **Archivos**: `app/pages/cases.py:116`, `app/pages/ui_cases.py:150,338`.
- **Hecho cuando**: existe `core.suites_using_case(case_id)` y los 3 sitios lo usan.

---

## Duplicación — páginas hermanas sin capa compartida

Es el patrón más repetido de toda la auditoría: cada par de páginas "hermanas" reimplementa su propia
infraestructura en vez de construir sobre una base común.

### DUP-1 🟡 `user_stories.py`/`test_case_specs.py`: ~150 líneas de infraestructura de página copiadas
Idéntico o casi-idéntico: la máquina de "dónde vive el Asistente de IA" (`ASSISTANT_LOCATION_ICONS`,
`ASSISTANT_LOCATION_LABELS`, `_on_assistant_removed_from_center`, `set_assistant_location`,
`assistant_right_mount`/`assistant_bottom_mount`, `render_assistant_card`), `toggle_compact`,
`center_mode_button`/`toggle_center_mode_ui`, el remapeo `get_pref`/`set_pref` de una clave vieja de ancho de
splitter, la cabecera completa de la página, `render_export`, el cableado de `workspace_area()` +
`add_to_center`/`assistant_bottom_mount()`, y `_preview_*_report`/`_download_*_report`.
- **Archivos**: `app/pages/user_stories.py:437-868` (varios rangos), `app/pages/test_case_specs.py:262-745`
  (rangos equivalentes).
- **Hecho cuando**: existe una función/clase compartida (p. ej. en `common.py`, un
  `spec_editor_page_shell(kind, ...)`) de la que ambas páginas solo parametrizan lo que de verdad difiere
  (prefijos de `mark()`, textos, qué `build_*_report_data` llamar).
- **Incluye arreglar de paso**: el bug `known_renderers = {}` duplicado en
  `app/pages/user_stories.py:562-564` (residuo de merge, sin efecto, confirmado con grep que
  `test_case_specs.py` solo lo tiene una vez).

### DUP-2 🟡 `report_designer.py`: dos editores de árbol drag&drop completos en el mismo archivo
El árbol principal (Encabezado/Cuerpo/Pie: `drag_state`, `_drop`, `_render_node`/`_render_children`, `_tree`,
`_inspector_panel`, `_all_sibling_lists`, `_palette`) y el árbol de "Secciones y campos"
(`attrs_drag_state`, `_attrs_drop`, `_attrs_card`/`_attrs_grid`, `_canvas_rows`, `_attrs_inspector`,
`_attrs_sibling_lists`, `_attrs_palette`) son ~300 líneas estructuralmente iguales (mismo
`dragover.prevent`/`drop`, mismo cálculo de `insert_at`, mismo recorrido recursivo de hermanos).
- **Archivos**: `app/pages/report_designer.py` (rangos 612-1288 vs 978-1069, aprox.).
- **Hecho cuando**: existe una factory compartida (p. ej. `make_drag_tree_editor(state, siblings_root, ...)`)
  que ambos árboles instancian.

### DUP-3 🟡 `suites.py`/`suite_groups.py`: `_show_batch_result` y diálogos de progreso duplicados
`_show_batch_result` es idéntica carácter por carácter entre ambos archivos. `run_suite`/`run_group` y
`run_many_suites`/`run_many_groups` son el mismo patrón (diálogo persistente, botón cancelar, `ui.timer`,
cierre, `show_run`) con nombres de claves distintos (`suite_name`/`group_name`, `case_ids`/`members`).
- **Archivos**: `app/pages/suites.py:56-70,490-640(aprox.)`, `app/pages/suite_groups.py:35-48` (rangos
  equivalentes).
- **Hecho cuando**: `_show_batch_result` vive en `common.py`; existe un helper genérico tipo
  `run_with_progress_dialog(title, total, coro_factory)` que ambos usan.

### DUP-4 🟢 `llm.py`: patrón "generar JSON con reintento" copiado 5 veces
`generate_spec`, `generate_user_story`, `generate_test_cases`, `refine_spec_item`, `generate_from_source`
repiten la misma máquina de estados (`for attempt in range(...)` → `ask()` → `_extract_json()` → validar →
limpiar → `_retry_prompt()` si falla).
- **Archivos**: `app/llm.py:369-387,721-739,802-817,842-861,976-995`.
- **Hecho cuando**: existe `_generate_with_retry(system, user, validate, clean, attempts)` y las 5 funciones
  quedan como wrappers de una línea.

### DUP-5 🟢 `persistent_env` literal duplicada entre `chat_page.py` y `workspace_page.py`
Mismo cuerpo, línea por línea.
- **Archivos**: `app/pages/chat_page.py:89-92`, `app/pages/workspace_page.py:108-111`.
- **Hecho cuando**: vive una sola vez en `app/workspace.py` (el módulo de lógica sin UI que ya existe para
  este propósito) y ambas páginas la importan.

### DUP-6 🟢 `cases.py`/`ui_cases.py`: guardado/ejecución con control de conflicto optimista repetido
No es copy-paste literal (los campos propios de API vs UI difieren), pero el esqueleto de "guardar con
`expected_updated_at`" + "guardar y ejecutar con spinner + `run.io_bound` + `show_run`" sí es idéntico.
- **Archivos**: `app/pages/cases.py`, `app/pages/ui_cases.py`.
- **Hecho cuando**: ese esqueleto se extrae a `common.py` (al lado de `show_run`, que ya vive ahí).

---

## Complejidad / legibilidad

### CPLX-1 🟡 `app/pages/report_designer.py::report_designer_edit` — ~1150 líneas en una sola función
Decenas de `nonlocal`, closures anidadas 3-4 niveles, mezcla persistencia + dos árboles de edición +
inspector de 8 tipos de nodo + exportación + sync con el dominio.
- **Hecho cuando**: se divide en al menos: estado/persistencia, árbol principal, panel "Secciones y campos",
  inspector por tipo de nodo (el `if/elif` de 9 ramas en `_inspector_panel`, ~330 líneas, pasa a ser una
  función nombrada por rama).
- **Depende de / se beneficia de**: hacerlo después de DUP-2 (unificar los árboles) reduce aún más el tamaño
  resultante.

### CPLX-2 🟡 `app/pages/chat_page.py` — 1720 líneas, todo dentro de una sola `build()`
Mezcla render de UI, lógica de negocio (`save_turn_as_case`, `save_all_pending`,
`_build_exploration_path`), orquestación de IA (`run_ai_conversation`, `run_tree_branches`,
`ask_ai_verdict`, `handle_assistant_message`) y persistencia/sesión, todo como closures del mismo `build()`.
- **Hecho cuando**: existe un `chat_session.py` (sin NiceGUI) con persist/load/`_build_exploration_path`/
  `save_turn_as_case`, y `chat_page.py` solo importa y renderiza.

### CPLX-3 🟢 `app/pages/modules.py::module_detail` — ~610 líneas, closures anidadas hasta 7 niveles
P. ej. `offer_tags_then_attach` → `confirm_attach` → `do_attach` → `explore` → `tick`, todas compartiendo
variables de clausura mutables (`box`, `module`, flags).
- **Hecho cuando**: al menos el flujo de "adjuntar contrato + explorar" se extrae a funciones nombradas con
  parámetros explícitos en vez de clausura compartida.

### CPLX-4 🟢 `app/automation.py` — 819 líneas mezclando 4 dominios sin estado compartido
Runner de Casos UI (Playwright), motor de Suites/Suite-groups, exploración de vistas (`check_view`/
`discover_views`) y el scheduler completo (`SchedulerLock`, `dispatch_due`, `serve_scheduler`) — el
scheduler ni siquiera necesita Playwright.
- **Hecho cuando**: se parte en `ui_runner.py`, `suite_runner.py`, `view_probe.py`, `scheduler.py`.
- **Incluye**: `execute_ui` (177 líneas, 4 niveles de anidación) se divide en preparar contexto de browser /
  ejecutar un paso / cerrar y recolectar evidencia; y la rama `_execute_ui_mcp` (ramas ad-hoc nativo/live/MCP
  intercaladas) se separa en `_run_native`/`_run_live`/`_run_mcp` con un wrapper común.

### CPLX-5 🟢 `app/pages/common.py` (1192 líneas) mezcla 5 responsabilidades no relacionadas
Layout/nav de toda la app + auth/sesión + diálogos genéricos (éstos sí transversales, quedan) + motor de
render de plantillas de entrada (bien ubicado, lo usan HU/TC) + ~400 líneas de evidencias/reportes/capturas
de pantalla (`render_evidence`, `render_health_report`, `show_run`, captura con html2canvas) que
conceptualmente son de "Pruebas/Historial", no de "Especificación".
- **Hecho cuando**: la sección de evidencias/capturas se mueve a un módulo propio (p. ej.
  `app/pages/run_evidence.py`).

---

## Limpieza (código muerto o sobre-construido sin conectar)

### LIMP-1 🟢 `app/domain/element_schema.py`: `RenderSpec`/`AttributeSpec`/`SemanticTag` sin ningún consumidor
`domain_render.py::_element_to_block` reimplementa a mano exactamente lo que `RenderSpec.block_factory`
debería resolver declarativamente; `AttributeSpec`/`SemanticTag` no los lee ningún validador ni renderer.
- **Decisión pendiente**: conectarlos de verdad (que `domain_render.py` lea `ELEMENT_SCHEMA[kind].render` en
  vez de tener ramas a mano) o retirarlos. No dejarlos acumulando superficie sin dueño.

### LIMP-2 🟢 `app/domain/ports.py`: `FieldValueValidator`/`FieldCalculator` sin implementación real
`domain_resolve.py`/`report_tree.py` resuelven lo equivalente sin pasar por estos Protocols. Mismo tipo de
decisión que LIMP-1: conectar o retirar.

### LIMP-3 🟢 `app/explorer.py::diff_module`/`stale_cases` — probados, documentados, nunca conectados
Ninguna página (ni `modules.py`, que usa el resto de `explorer.py`) los invoca.
- **Decisión pendiente**: engancharlos en `modules.py` (al reimportar un contrato) o retirarlos junto con su
  test.

### LIMP-4 🟢 `core.attach_contract_from_url` — solo lo ejercita un test
`app/pages/modules.py:886-898` reimplementa la misma secuencia (`fetch_openapi` + `attach_contract`) a mano
en vez de llamarla.
- **Hecho cuando**: `modules.py` llama a la función existente, o se borra si no vale la pena mantenerla.

### LIMP-5 🟢 Código heredado de `spec_templates.py` varado en `common.py` con comentario desactualizado
`KNOWN_FIELD_LABELS`, `CUSTOM_SENTINEL`, `ICON_SEP`/`GROUP_ICON_OPTIONS`, `slugify_node_label`,
`radio_options_editor`, `new_field_node`/`new_group_node` (`common.py:589-657`) — el comentario dice
"compartido entre el editor de Plantillas (ya retirado) y el Diseñador", pero el editor de Plantillas ya no
existe: hoy tienen un solo consumidor real, `report_designer.py`.
- **Hecho cuando**: se mueven a `report_designer.py` (o a un módulo propio de edición de árbol de plantilla)
  y el comentario deja de mentir.

### LIMP-6 🟢 `core.peek_named_sequence` — sin pantalla propia (documentado como deliberado en el CHANGELOG)
No es descuido, pero confirmar antes de construir la pantalla que lo use, para no encontrar sorpresas.

---

## Decisiones de arquitectura pendientes (no son "tareas", son calls a hacer antes de seguir sumando)

### ARQ-1 Terminar o abandonar la migración de "reportes de salida" al dominio nuevo
Ya en curso (ver conversación previa sobre `spec_templates` kind='output'). COR-1 es la pieza que lo
bloquea — sin unificar los dos motores de resolución, cualquier trabajo nuevo en el Diseñador para
reportes de salida profundiza la divergencia.

### ARQ-2 `core.py` como módulo de 4636 líneas / ~242 funciones
No es un bug puntual, es el costo estructural de la migración a medio camino: casi toda la lógica de negocio
(incluida la de módulos que ya tienen hogar tipado en `app/domain/`) sigue pasando por acá. No amerita un
ítem de backlog por sí solo, pero cada ítem de arriba que toque `core.py` es una oportunidad de mover esa
porción a donde corresponda en vez de sumarle una función más.

### ARQ-3 Falta una capa compartida para "páginas hermanas" (editor de HU vs TC, Caso API vs UI, Suite vs
Suite-group)
DUP-1, DUP-2, DUP-3 y DUP-6 son síntomas del mismo problema de fondo: no existe un "scaffold" de página
(layout + Asistente + export + guardado con conflicto optimista) sobre el que cada editor construya. Vale la
pena resolver DUP-1 primero como piloto y, si el patrón resultante generaliza bien, reusarlo para los demás
en vez de diseñar 4 soluciones puntuales distintas.

---

## Orden sugerido (no obligatorio)

1. SEG-1 (seguridad, aislado, bajo riesgo de romper algo)
2. COR-2 (aislado, bajo riesgo)
3. COR-1 (habilita COR-3 y reduce el alcance de CPLX-1)
4. DUP-1 como piloto de ARQ-3
5. El resto, según lo que más estorbe en el trabajo del día a día.
