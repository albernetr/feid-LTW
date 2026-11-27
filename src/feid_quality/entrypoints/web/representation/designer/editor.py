"""The template Designer (E5.4): one editor for capture schemas (`FieldSchema`, the «Secciones y campos» of an
input template) and output documents (`DocumentTemplate`: header, body and footer). Moved from the v1
`app/pages/report_designer.py`: the canvas, the palette and the inspector are the same; what changed is the
edge — it talks only to capabilities (R4) through its host (`host.py`), and previews render with a data photo
the host supplies (option A)."""
import base64
import re

from nicegui import ui

from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard
from feid_quality.entrypoints.web.design_system.components.documents import doc_typography, live_doc_html, typography_button
from feid_quality.entrypoints.web.design_system.components.editors import (
    custom_list_editor, custom_table_editor, radio_options_editor as _radio_options_editor, read_upload, save_file)
from feid_quality.entrypoints.web.design_system.components.preferences import remembered
from feid_quality.entrypoints.web.design_system.layouts import Panel, RailAction, workspace_layout

from .host import host
from .nodes import (
    CUSTOM_FIELD_TYPE_LABELS, CUSTOM_SENTINEL, GROUP_ICON_OPTIONS, ICON_SEP as _ICON_SEP, KNOWN_FIELD_LABELS,
    KNOWN_FIELDS_BY_APPLIES_TO, custom_field_type_catalog, element_from_node, fields_from_nodes, iter_template_fields,
    clean_layout_region, layout_from_nodes, new_field_node as _new_field_node, new_group_node as _new_group_node, node_from_element,
    nodes_from_layout, normalize_template_body, set_builtin_fields, slugify_node_label as _slug, template_from_schema, uid)

ROUTE = '/report-designer'
# What a design is about: the v1 «Aplica a» values and the document target / schema type each one is.
APPLIES_TO_LABELS = {'user_story': 'Historia de usuario', 'test_case': 'Caso de prueba', 'report': 'Reporte',
                     'suite': 'Suite', 'executable_case': 'Caso ejecutable', 'evidence': 'Evidencia',
                     'traceability_matrix': 'Matriz de trazabilidad'}
TARGET_OF = {'user_story': 'USER_STORY', 'test_case': 'TEST_CASE', 'report': 'SPECIFICATION', 'suite': 'SUITE',
             'executable_case': 'EXECUTABLE_CASE', 'evidence': 'EVIDENCE', 'traceability_matrix': 'TRACEABILITY_MATRIX'}
APPLIES_TO_OF = {v: k for k, v in TARGET_OF.items()}
SCHEMA_TYPE_OF = {'user_story': 'REQUIREMENT', 'test_case': 'TEST_SPECIFICATION'}
APPLIES_TO_OF_SCHEMA = {v: k for k, v in SCHEMA_TYPE_OF.items()}
_ELEMENT_KINDS = ('CONTAINER', 'LINE', 'TABLE', 'TEXT', 'IMAGE', 'LIST', 'CHECKLIST', 'FIELD', 'REPEAT', 'RELATED')
_WIDTH_TO_COL_SPAN = {'half': 6, 'full': 12}


def node_col_span(node):
    return node.get('col_span') or _WIDTH_TO_COL_SPAN.get(node.get('width', 'full'), 12)


def _invoke(capability, payload=None, project_id=None):
    return host().invoke(capability, payload, project_id=project_id)


def _load_builtin_fields(pid):
    """The requirement base and the story fields, as the built-in schemas declare them (R4: through capabilities),
    so a story template saved here always carries them."""
    base = _invoke('representation.schemas.get', {'key': 'requirement'}, pid)['field_schema']['fields']
    story = _invoke('representation.schemas.get', {'key': 'user_story'}, pid)['field_schema']['fields']
    base_keys = {f['key'] for f in base}
    set_builtin_fields(base, [f for f in story if f['key'] not in base_keys])


def _schema_templates(applies_to, pid):
    """The input templates (schemas) the project sees for `applies_to`, in the editing format."""
    if applies_to not in SCHEMA_TYPE_OF:
        return []
    found = _invoke('representation.schemas.list', {'artifact_type': SCHEMA_TYPE_OF[applies_to]}, pid)['schemas']
    return [template_from_schema(s, applies_to) for s in found if s['status'] != 'ARCHIVED']


# "Aplica a" sale de las 7 Category reales (ver render_general) -- este dict ya NO decide sus opciones, pero
# sigue siendo la referencia legible de qué significa cada valor legacy, usado en comentarios/docstrings de
# este archivo.
# Tipo (Entrada/Salida/Mixta) -- PROPIO del Diseñador (ver core.REPORT_LAYOUT_KINDS), nunca el
# `spec_templates.KIND_LABELS` de 2 opciones que usa Plantillas (que no se toca).
TEMPLATE_KIND_LABELS = {'input': 'Entrada (esquema de captura)', 'output': 'Salida (documento)'}
WIDTH_OPTIONS = {12: 'Completo (12/12)', 6: 'Mitad (6/12)', 4: 'Tercio (4/12)', 3: 'Cuarto (3/12)'}
# Tabla del proyecto donde viven los registros reales para previsualizar un 'field' con su valor real (en vez
# de lorem ipsum) -- 'report' no tiene una tabla única (Suite/Caso/Evidencia/HU/TC/Matriz comparten el pool
# KNOWN_REPORT_FIELDS sin un resolvedor único), así que esa combinación siempre usa placeholders por ahora.
PREVIEW_TABLE_BY_APPLIES_TO = {'user_story': 'user_stories', 'test_case': 'test_case_specs'}
_NODE_ICON = {'container': 'crop_din', 'line': 'horizontal_rule', 'table': 'table_chart', 'text': 'text_fields',
             'image': 'image', 'list': 'format_list_bulleted', 'checklist': 'checklist', 'field': 'data_object',
             'repeat': 'repeat', 'related': 'fact_check'}
# Campos propios de un Caso de prueba (ver core.KNOWN_TEST_CASE_FIELDS/spec_templates.KNOWN_FIELD_LABELS) +
# dos sintéticos (nunca existen como campo de datos, se calculan de su última corrida real vía
# core.story_coverage) -- catálogo de un 'field' hijo de un 'related' (ver _node_to_block/_resolve_related_value).
RELATED_EXTRA_FIELD_LABELS = {'_last_run_status': 'Estado de la última corrida', '_last_run_at': 'Fecha de la última corrida'}
# Etiqueta de paleta por `ElementKind` -- CONTAINER queda afuera a propósito: no es "un kind, un ítem", son
# 2 PRESETS del mismo kind (fila/columna, ver _new_node) para arrastrar ya con esa `direction` puesta, no una
# variante nueva del catálogo (coherente con que `direction` es solo un atributo, no un `kind` aparte).
_KIND_PALETTE_LABEL = {
    'LINE': 'Línea',
    'TABLE': 'Tabla',
    'TEXT': 'Texto',
    'IMAGE': 'Imagen',
    'LIST': 'Lista',
    'CHECKLIST': 'Checklist',
    'FIELD': 'Campo',
    'REPEAT': 'Repetir filas (campo Tabla)',
    'RELATED': 'Casos de prueba de la HU',
}
# Generada a partir de `domain.ElementKind` (el catálogo real), no una lista paralela a mano -- un `kind`
# nuevo en el dominio que no tenga su entrada en `_KIND_PALETTE_LABEL` falla acá mismo (KeyError), en vez de
# quedar silenciosamente ausente de la paleta.
PALETTE_ITEMS = [
    ('container-row', 'Contenedor (fila)', 'view_column'),
    ('container-column', 'Contenedor (columna)', 'view_agenda'),
] + [
    (kind.lower(), _KIND_PALETTE_LABEL[kind], _NODE_ICON[kind.lower()])
    for kind in _ELEMENT_KINDS if kind != 'CONTAINER'
]
_REGIONS = (('header', 'Encabezado'), ('body', 'Cuerpo'), ('footer', 'Pie de página'))


def _new_node(new_kind):
    if new_kind == 'container-row':
        return {'id': uid(), 'kind': 'container', 'direction': 'row', 'col_span': 12, 'gap': 16, 'background': None, 'border': False, 'children': []}
    if new_kind == 'container-column':
        return {'id': uid(), 'kind': 'container', 'direction': 'column', 'col_span': 12, 'gap': 16, 'background': None, 'border': False, 'children': []}
    if new_kind == 'line':
        return {'id': uid(), 'kind': 'line', 'col_span': 12, 'orientation': 'horizontal', 'thickness': 1, 'color': '#d1d5db'}
    if new_kind == 'table':
        return {'id': uid(), 'kind': 'table', 'col_span': 12, 'mode': 'literal', 'headers': ['Columna 1', 'Columna 2'], 'rows': []}
    if new_kind == 'text':
        return {'id': uid(), 'kind': 'text', 'col_span': 12, 'value': 'Texto', 'heading': False, 'level': 2}
    if new_kind == 'image':
        return {'id': uid(), 'kind': 'image', 'col_span': 12, 'file': None, 'label': 'Imagen'}
    if new_kind == 'list':
        return {'id': uid(), 'kind': 'list', 'col_span': 12, 'items': ['Elemento 1'], 'ordered': False}
    if new_kind == 'checklist':
        return {'id': uid(), 'kind': 'checklist', 'col_span': 12, 'items': [{'label': 'Opción 1', 'checked': False}]}
    if new_kind == 'repeat':
        return {'id': uid(), 'kind': 'repeat', 'col_span': 12, 'field_key': '', 'children': []}
    if new_kind == 'related':
        return {'id': uid(), 'kind': 'related', 'col_span': 12, 'children': []}
    return {'id': uid(), 'kind': 'field', 'col_span': 12, 'source': 'fixed', 'field_key': '', 'label': ''}


def _node_label(node):
    kind = node['kind']
    if kind == 'container':
        return f"Contenedor ({'Fila' if node.get('direction') == 'row' else 'Columna'})"
    if kind == 'line':
        return 'Línea'
    if kind == 'table':
        if node.get('mode') == 'field':
            return f"Tabla (campo: {node.get('label') or node.get('field_key') or 'sin elegir'})"
        if node.get('mode') == 'listing':
            return f"Tabla (listado: {len(node.get('columns') or [])} columna(s))"
        return f"Tabla ({len(node.get('rows') or [])} fila(s))"
    if kind == 'text':
        return f"Texto ({node.get('value') or '(vacío)'})"[:40]
    if kind == 'image':
        file_ref = node.get('file')
        return f"Imagen ({file_ref['filename']})" if file_ref else 'Imagen (sin subir)'
    if kind == 'list':
        return f"Lista ({len(node.get('items') or [])} elemento(s))"
    if kind == 'checklist':
        return f"Checklist ({len(node.get('items') or [])} opción(es))"
    if kind == 'repeat':
        return f"Repetir filas (campo: {node.get('field_key') or 'sin elegir'})"
    if kind == 'related':
        return 'Casos de prueba de la HU'
    # 'field'
    if node.get('source') == 'row':
        return f"Campo (fila: {node.get('label') or 'columna sin elegir'})"
    if node.get('source') == 'related':
        return f"Campo (TC relacionado: {node.get('label') or 'sin elegir'})"
    return f"Campo ({node.get('label') or node.get('field_key') or 'sin elegir'})"


def _field_catalog(applies_to, input_templates):
    """Campos elegibles para un 'field' (o para el selector de una Tabla en modo 'campo', ver
    _table_field_catalog): el fijo de KNOWN_FIELD_LABELS[applies_to] + los campos propios (field_type
    declarado) de las Plantillas de entrada asociadas al diseño, si hay alguna -- `input_templates` es una
    lista (ver _input_template_row, ahora de selección múltiple); si dos plantillas declaran el mismo
    field_key, gana la PRIMERA de la lista (el orden en que se asociaron) -- la colisión en sí no es un
    problema (cada plantilla sigue teniendo su propio Template.list_attributes en el dominio nuevo, ver
    render_linked_story), pero esta vista aplanada para el selector de 'field' sí necesita elegir una sola."""
    options = dict(KNOWN_FIELD_LABELS.get(applies_to, {}))
    for input_template in (input_templates or []):
        for node in iter_template_fields(input_template.get('body')):
            if node.get('field_type'):
                options.setdefault(node['field_key'], node.get('label') or node['field_key'])
    return options


def _field_types_for(input_templates):
    """field_key -> field_type de las Plantillas de entrada asociadas al diseño (o {} sin ninguna elegida) --
    para que un 'field' con source='template' sepa si resolver como texto plano o con
    rendering.content_to_blocks (ver _node_to_block). Mismo criterio "la primera de la lista gana" que
    _field_catalog ante un field_key repetido."""
    field_types = {}
    for template in input_templates or []:
        for key, field_type in custom_field_type_catalog(template.get('body')).items():
            field_types.setdefault(key, field_type)
    return field_types


def _template_only_field_keys(input_templates):
    return {n['field_key'] for input_template in (input_templates or [])
           for n in iter_template_fields(input_template.get('body')) if n.get('field_type')}


def _table_field_catalog(input_templates):
    """Campos propios TIPO TABLA de las Plantillas de entrada asociadas -- sin ninguna asociada, o sin
    ninguno de ese tipo, no hay nada para elegir (una Tabla en modo 'campo' sin field_key se descarta al
    guardar, ver core._clean_layout_node). Mismo criterio "la primera de la lista gana" que _field_catalog."""
    table_fields = {}
    for input_template in (input_templates or []):
        for n in iter_template_fields(input_template.get('body')):
            if n.get('field_type') == 'table':
                table_fields.setdefault(n['field_key'], n.get('label') or n['field_key'])
    return table_fields




def _related_field_catalog():
    """Catálogo de un 'field' hijo de un 'related': los campos propios de un Caso de prueba (reusa
    KNOWN_FIELD_LABELS['test_case'], ya existente) + los 2 sintéticos de la última corrida real."""
    return {**KNOWN_FIELD_LABELS.get('test_case', {}), **RELATED_EXTRA_FIELD_LABELS}


def _resolve_related_value(field_key, related):
    """Valor real de un 'field' con source='related': `related` es UN row de `core.story_coverage(hu_id)`
    (`{'spec', 'last_run', 'automated'}`) -- None fuera de un 'related' (o si ese Caso de prueba no tiene
    corrida todavía, para los 2 campos sintéticos de corrida se devuelve un texto real igual, nunca None,
    porque "sin corridas" ES el dato real, no una ausencia de dato)."""
    if related is None:
        return None
    if field_key in ('_last_run_status', '_last_run_at'):
        last_run = related.get('last_run')
        if not last_run:
            return 'Sin corridas'
        if field_key == '_last_run_status':
            return {'passed': 'Aprobado', 'failed': 'Fallido', 'error': 'Error'}.get(last_run.get('status'), last_run.get('status'))
        return last_run.get('started_at') or 'Sin corridas'
    value = (related.get('spec') or {}).get(field_key)
    if isinstance(value, (list, dict)) or value in (None, ''):
        return None
    return str(value)






def _manual_example_editor(node, on_change, key='example'):
    """Valor de EJEMPLO/`elementData` -- se usa en la vista previa/exportación en vez de lorem ipsum (o en vez
    del placeholder vacío) cuando no hay dato real todavía. Reusa los mismos editores que ya existen para
    datos reales (common.custom_table_editor/custom_list_editor), nunca un editor en paralelo -- `node` sirve
    directo de `values` (ya tiene su propia clave, `key`: `'example'` para una columna de listado,
    `'element_data'` para un `field` -- ver `_field_inspector`/`_table_inspector`)."""
    field_type = node.get('field_type') or 'text'
    ui.label('Valor de ejemplo (se usa en la vista previa/exportación en vez de lorem ipsum cuando no hay '
             'dato real):').classes('text-xs text-gray-500 mt-2')
    if field_type in ('text', 'textarea'):
        widget = ui.textarea if field_type == 'textarea' else ui.input
        widget(value=node.get(key) or '').props('outlined dense').classes('w-full') \
            .on_value_change(lambda e, node=node: (node.__setitem__(key, e.value), on_change()))
    elif field_type == 'table':
        if not isinstance(node.get(key), dict):
            node[key] = {'headers': ['Columna 1', 'Columna 2'], 'rows': []}
        custom_table_editor(node, key, on_change)
    elif field_type in ('bullet_list', 'checklist', 'list'):
        if not isinstance(node.get(key), list):
            node[key] = []
        custom_list_editor(node, key, on_change, with_done=(field_type != 'bullet_list'))
    elif field_type == 'radio':
        ui.input(value=node.get(key) or '').props('outlined dense').classes('w-64') \
            .on_value_change(lambda e, node=node: (node.__setitem__(key, e.value), on_change()))
    else:
        ui.label('Sin ejemplo configurable para Imagen/Adjunto -- se usa el placeholder de texto si no hay '
                 'dato real.').classes('text-xs text-gray-400')




def designer_list():
    """Every template the project sees: capture schemas and output documents, global and its own."""
    with host().frame('Diseñador de plantillas', ROUTE, doc_style=True):
        if not host().require_project():
            return
        pid = host().active_project_id()
        ui.label('Esquemas de captura (los campos de una Historia o un Caso de prueba) y documentos de salida '
                 '(reportes). Los incorporados se clonan para adaptarlos.').classes('text-sm text-gray-500')
        ui.button('Nuevo diseño', icon='add', on_click=lambda: ui.navigate.to(f'{ROUTE}/edit')).props('color=primary')
        project = _invoke('projects.get', {}, pid)
        defaults = (project.get('settings') or {}).get('default_templates') or {}

        def act(action, done):
            try:
                action()
                ui.notify(done, type='positive')
                ui.navigate.reload()
            except Exception as exc:
                ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)

        def row(label, kind, key, item, applies_to):
            own = item.get('project_id') == pid
            route = f'{ROUTE}/edit?{kind}={key}'
            with ui.row().classes('items-center gap-2 w-full no-wrap cursor-pointer hover:bg-gray-50') \
                    .on('click', lambda _, route=route: ui.navigate.to(route)):
                ui.badge('Del sistema' if item.get('is_builtin') else ('Propia' if own else 'Global'),
                         color='primary' if item.get('is_builtin') else ('grey-7' if own else 'blue-grey-6'))
                ui.label(item['name']).classes('text-sm font-medium')
                ui.label(f'— {label}').classes('text-xs text-gray-400')
                if kind == 'schema':
                    ui.label(f'v{item["version"]} · {item["records"]} registro(s)').classes('text-xs text-gray-400')
                ui.space()
                if kind == 'schema' and applies_to in ('user_story', 'test_case'):
                    is_default = defaults.get(applies_to) == key
                    ui.button(icon='star' if is_default else 'star_outline',
                              on_click=None if is_default else (lambda _, key=key, applies_to=applies_to: act(
                                  lambda: _invoke('projects.update', {'settings': {'default_templates': dict(defaults, **{applies_to: key})}}, pid),
                                  'Plantilla por defecto actualizada'))) \
                        .props(f'flat dense round color={"amber-8" if is_default else "grey-7"}') \
                        .tooltip('Es la plantilla por defecto' if is_default else 'Usar por defecto en este proyecto') \
                        .on('click.stop', lambda: None).mark(f'designer-default-{key}')
                ui.button(icon='content_copy', on_click=lambda _, kind=kind, key=key: act(
                    lambda: _invoke(f'representation.{"schemas" if kind == "schema" else "documents"}.clone', {'key': key}, pid),
                    'Copia creada en este proyecto')) \
                    .props('flat dense round color=primary').tooltip('Clonar a este proyecto').on('click.stop', lambda: None) \
                    .mark(f'designer-clone-{key}')
                if own:
                    def remove(kind=kind, key=key, name=item['name']):
                        capability = 'representation.schemas.archive' if kind == 'schema' else 'representation.documents.delete'
                        confirm(f'¿{"Archivar" if kind == "schema" else "Eliminar"} «{name}»?',
                                lambda: act(lambda: _invoke(capability, {'key': key}, pid), 'Listo'),
                                'Archivar' if kind == 'schema' else 'Eliminar')
                    ui.button(icon='delete', on_click=lambda _, remove=remove: remove()) \
                        .props('flat dense round color=negative').tooltip('Archivar' if kind == 'schema' else 'Eliminar') \
                        .on('click.stop', lambda: None).mark(f'designer-remove-{key}')

        schemas = [s for s in _invoke('representation.schemas.list', {}, pid)['schemas'] if s['status'] != 'ARCHIVED']
        documents = _invoke('representation.documents.list', {}, pid)['documents']
        with ui.card().classes('w-full'):
            ui.label(f'Esquemas de captura ({len(schemas)})').classes('font-semibold')
            if not schemas:
                empty_state('Nada acá todavía.')
            for item in schemas:
                applies_to = APPLIES_TO_OF_SCHEMA.get(item['artifact_type'])
                row(APPLIES_TO_LABELS.get(applies_to, item['artifact_type']), 'schema', item['key'], item, applies_to)
        with ui.card().classes('w-full'):
            ui.label(f'Documentos ({len(documents)})').classes('font-semibold')
            if not documents:
                empty_state('Nada acá todavía.')
            for item in documents:
                applies_to = APPLIES_TO_OF.get(item['target'])
                row(APPLIES_TO_LABELS.get(applies_to, item['target']), 'doc', item['key'], item, applies_to)


def designer_edit(doc: str = '', schema: str = ''):
    title_text = 'Diseño de plantilla' if (doc or schema) else 'Nuevo diseño de plantilla'
    with host().frame(title_text, ROUTE, full_width=True, doc_style=True):
        if not host().require_project():
            return
        pid = host().active_project_id()
        current = _load(doc, schema, pid)
        if (doc or schema) and current is None:
            with ui.column().classes('w-full p-4 gap-2'):
                ui.link('← Volver al Diseñador de plantillas', ROUTE).classes('text-sm')
                ui.label('Este diseño ya no existe.').classes('text-amber-700')
            return

        header, body, footer = (current['header'], current['body'], current['footer']) if current else ([], [], [])
        d = {'header': header, 'body': body, 'footer': footer}
        drag_state = {'kind': None, 'siblings': None, 'index': None, 'new_kind': None}
        selected = {'node': None}
        # Encabezado/Pie son OPCIONALES de verdad (Template.header/footer: Optional[Region], igual que ya
        # decidimos en el modelo de dominio) -- 'has_header'/'has_footer' hacen esa decisión explícita en vez
        # de inferirla de "¿tiene contenido?" (un diseño nuevo arranca sin ninguno de los dos; uno existente
        # arranca en el estado que ya tenía). Ver render_general (Configuración) y _tree (Lienzo).
        # `input_template_ids`: lista (antes un solo id) -- un diseño puede combinar campos propios de varias
        # Plantillas de entrada. Compatibilidad hacia atrás: un diseño guardado ANTES de este cambio solo
        # tiene la clave vieja `input_template_id` (un solo id, o None); se adopta como lista de 0 o 1.
        state = {'input_template_ids': list((current or {}).get('input_template_ids') or []),
                'preview_record_id': None, 'has_header': bool(header), 'has_footer': bool(footer)}
        version = (current or {}).get('version', 1)
        d['attrs'] = list((current or {}).get('attrs') or [])
        # A test case form echoes these fields of its linked story's template ({schema key: [field_key, …]}).
        d['linked_story_fields'] = dict((current or {}).get('linked_story_fields') or {})

        def get_pref(key, default):
            # Primera vez que se abre el diseñador (nada guardado todavía): arranca en 'split' -- Lienzo y
            # Documento son los 2 paneles MAYORES del área de diseño, se ven juntos por defecto -- en vez del
            # 'tabs' por defecto de workspace_layout (pensado para cuando el centro es documento + asistente,
            # un caso distinto). Una vez que el usuario lo cambia a mano, esa elección queda y se respeta.
            if key == 'report_designer_center_mode':
                default = 'split'
            return remembered(key, default)[0]

        def set_pref(key, value):
            remembered(key)[1](value)

        workspace_handle = {'value': None}

        def toggle_center_mode_ui():
            workspace_handle['value'].toggle_center_mode()
            center_mode_button.refresh()

        @ui.refreshable
        def center_mode_button():
            mode = get_pref('report_designer_center_mode', 'split')
            ui.button(icon='vertical_split' if mode == 'tabs' else 'view_column', on_click=toggle_center_mode_ui) \
                .props('flat round dense').mark('layout-toggle-center-mode') \
                .tooltip('Ver el Lienzo y el Documento lado a lado' if mode == 'tabs' else 'Ver el Lienzo y el Documento en pestañas, uno a la vez')

        attrs_preview_state = {'open': False}

        def toggle_attrs_preview():
            # "Vista previa (campos)" (ver attrs_document_view) -- un ANCLA DE CENTRO más, NUNCA aparece sola
            # en el riel (ver workspace_layout) -- este botón es la única forma de abrirla/cerrarla, para
            # poder cambiar entre la vista previa legacy (Secciones y campos, recién migrada) y la nativa del
            # Diseñador (Lienzo/Documento) mientras ambas conviven, sin dejarla abierta siempre por defecto.
            if attrs_preview_state['open']:
                workspace_handle['value'].remove_from_center('attrs_document')
            else:
                workspace_handle['value'].add_to_center('attrs_document')
            attrs_preview_state['open'] = not attrs_preview_state['open']
            attrs_preview_button.refresh()

        def _on_attrs_preview_removed():
            # El panel también se puede cerrar con su propia "x" (ver Panel.on_remove) -- sin esto, el botón
            # de arriba quedaría pensando que sigue abierto y el próximo clic intentaría "cerrarlo" de nuevo
            # (ya cerrado, sin efecto) en vez de reabrirlo.
            attrs_preview_state['open'] = False
            attrs_preview_button.refresh()

        @ui.refreshable
        def attrs_preview_button():
            ui.button(icon='visibility' if not attrs_preview_state['open'] else 'visibility_off', on_click=toggle_attrs_preview) \
                .props('flat round dense').mark('layout-toggle-attrs-preview') \
                .tooltip('Cerrar la vista previa de «Secciones y campos»' if attrs_preview_state['open']
                        else 'Ver la vista previa de «Secciones y campos» (mismo motor que Plantillas)')

        with ui.row().classes('items-center justify-end gap-2 w-full no-wrap'):
            attrs_preview_button()
            center_mode_button()
            typography_button(lambda: document_view.refresh())

        name = kind = applies_to = description = None
        # "Secciones y campos" (render_sections, más abajo): mismos nonlocal que spec_templates.py usa para
        # sus dos vistas (lista/lienzo) + "Historias relacionadas" -- 'list' por defecto, igual que ahí.
        attrs_body_rows = attrs_canvas_rows = attrs_linked_story_panel = attrs_sections_panel = None
        attrs_view_mode = {'value': 'list'}

        def _attrs_refresh():
            if attrs_body_rows:
                attrs_body_rows.refresh()
            if attrs_canvas_rows:
                attrs_canvas_rows.refresh()
            attrs_document_view.refresh()

        def _attrs_panels_refresh():
            # Gatillado cuando cambian Tipo/Aplica a (ver _on_applies_to_change y kind.on_value_change más
            # abajo): a diferencia de _attrs_refresh (solo el contenido de un panel ya abierto), esto
            # recalcula si el panel entero debe mostrarse o no (su condición "solo aplica a...").
            if attrs_sections_panel:
                attrs_sections_panel.refresh()
            if attrs_linked_story_panel:
                attrs_linked_story_panel.refresh()
            attrs_document_view.refresh()

        @ui.refreshable
        def _input_template_row():
            # Sale de la tabla `templates` real (no de spec_templates directo) -- tipo INPUT/MIXED, misma
            # Category que "Aplica a" (ver LEGACY_APPLIES_TO_TO_CATEGORY). Filtra a `entity_type` que empiece
            # con 'spec_templates:' -- un report_layouts con Tipo Entrada/Mixta todavía no tiene un árbol de
            # captura real (su Region/Element es el mismo de siempre, sin noción de "campo propio"), así que
            # no sirve todavía como Plantilla de entrada asociada, aunque ya aparezca con ese Tipo. Selección
            # MÚLTIPLE: un diseño puede combinar campos propios de varias Plantillas de entrada a la vez (ver
            # _field_catalog/_field_types_for/_table_field_catalog, que ya agregan sobre una lista).
            options = {t['id']: t['name'] for t in _schema_templates(applies_to.value, pid)}
            current_ids = [i for i in state['input_template_ids'] if i in options]

            def on_change(e):
                state['input_template_ids'] = list(e.value or [])
                _refresh(tree=True, inspector=True, document=True)
            ui.select(options, multiple=True, clearable=True, value=current_ids,
                     label='Plantillas de entrada asociadas (amplían el catálogo de Campo con sus campos propios)') \
                .props('outlined dense use-chips').classes('w-full').mark('layout-input-template').on_value_change(on_change)

        @ui.refreshable
        def _preview_record_row():
            records = host().preview_records(applies_to.value, pid)
            if not records and applies_to.value not in PREVIEW_TABLE_BY_APPLIES_TO:
                ui.label('Vista previa con dato real: no disponible para este «Aplica a» en esta fase -- '
                         'elegí Historia de usuario o Caso de prueba.').classes('text-xs text-gray-400')
                return
            options = {'': 'Ninguno (usar el valor de ejemplo / lorem ipsum)'}
            options.update({r['id']: (r.get('title') or r['id'][:8]) for r in records})
            current_id = state['preview_record_id'] if state['preview_record_id'] in options else ''

            def on_change(e):
                state['preview_record_id'] = e.value or None
                _refresh(document=True)
            ui.select(options, value=current_id, label='Vista previa con dato real (registro a previsualizar)') \
                .props('outlined dense').classes('w-full').mark('layout-preview-record').on_value_change(on_change)

        def _on_applies_to_change(e):
            state['preview_record_id'] = None
            state['input_template_ids'] = []
            _input_template_row.refresh()
            _preview_record_row.refresh()
            _refresh(tree=True, inspector=True, document=True)
            _attrs_panels_refresh()

        def render_general():
            # Mismo panel "Configuración" en el riel que ya usan Plantillas/Historias de usuario/Casos de
            # prueba (ver spec_templates.py::render_general) -- homologado acá: Nombre/Tipo/Aplica a/
            # Descripción eran los únicos campos que quedaban sueltos arriba del lienzo, sin seguir ese
            # patrón compartido. `kind` ('input'/'output'/'mixed') es nuevo -- hoy solo una etiqueta (nada en
            # ElementKind distingue todavía un árbol de captura de uno de reporte), pero necesaria para que
            # domain_bootstrap.sync_legacy_templates() derive el Template.type real en vez de asumir OUTPUT
            # siempre (ver docs/design/plantillas-dominio.md, fusión Plantillas/Diseñador). A diferencia de
            # spec_templates.py (que NO se toca: sigue validando/ofreciendo solo 'input'/'output'), acá se usa
            # el eje PROPIO `core.REPORT_LAYOUT_KINDS`/`REPORT_LAYOUT_APPLIES_TO` -- nunca el compartido
            # `TEMPLATE_KINDS`/`TEMPLATE_APPLIES_TO` que Plantillas también valida.
            nonlocal name, kind, applies_to, description
            name = ui.input('Nombre', value=(current or {}).get('name', '')).props('outlined dense').classes('w-full').mark('layout-name')
            ui.label(f'Versión: {version}').classes('text-xs text-gray-400')
            description = ui.textarea('Descripción (opcional)', value=(current or {}).get('description', '')) \
                .props('outlined dense autogrow').classes('w-full').mark('layout-description')
            with ui.row().classes('w-full gap-3'):
                kind = ui.select(TEMPLATE_KIND_LABELS, value=(current or {}).get('kind', 'output'), label='Tipo') \
                    .props('outlined dense').classes('grow').mark('layout-kind') \
                    .on_value_change(lambda e: _attrs_panels_refresh())
                if current:   # a schema and a document are different things: the kind is chosen once
                    kind.disable()
                # "Aplica a" sale de las 7 Category REALES del sistema (ver domain_bootstrap.CATEGORY_SEEDS),
                # no de un dict suelto -- cada una guarda su propio valor legacy vía CATEGORY_CODE_TO_APPLIES_TO
                # (la inversa de LEGACY_APPLIES_TO_TO_CATEGORY, que ya usa sync_legacy_templates()).
                applies_to_options = dict(APPLIES_TO_LABELS)
                applies_to = ui.select(applies_to_options, value=(current or {}).get('applies_to', 'user_story'), label='Aplica a') \
                    .props('outlined dense').classes('grow').mark('layout-applies-to')
            with ui.row().classes('w-full gap-3'):
                def on_has_header_change(e):
                    state['has_header'] = e.value
                    if not e.value:
                        d['header'] = []
                    _refresh(tree=True, document=True)

                def on_has_footer_change(e):
                    state['has_footer'] = e.value
                    if not e.value:
                        d['footer'] = []
                    _refresh(tree=True, document=True)
                ui.checkbox('Incluye Encabezado', value=state['has_header']).mark('layout-has-header').on_value_change(on_has_header_change)
                ui.checkbox('Incluye Pie de página', value=state['has_footer']).mark('layout-has-footer').on_value_change(on_has_footer_change)
            _input_template_row()
            _preview_record_row()
            # Nombre/Descripción NO refrescan `document_view` -- a diferencia de spec_templates.py, acá
            # ninguno de los dos aparece en la vista previa (el título del documento exportado lee
            # `name.value` recién al exportar, ver _export) -- refrescar en cada tecla no cambiaría nada y
            # arriesgaría el mismo problema de foco que perder un refreshable en pleno tecleo (ver memoria
            # de sesión).
            applies_to.on_value_change(_on_applies_to_change)

        # --- "Secciones y campos" / "Historias relacionadas" -- PUERTO FIEL de spec_templates.py::
        # render_sections/render_linked_story (mismo árbol legacy 'field'/'group', mismas vistas lista/
        # lienzo, mismo catálogo CUSTOM_FIELD_TYPES, mismo radio-options-editor): se edita exactamente igual
        # (`d['attrs']` en vez de `d['body']`), para GARANTIZAR el mismo comportamiento -- la única diferencia
        # es dónde aterriza al GUARDAR (botón «Guardar» del riel, ver save() más abajo): Template.list_attributes/
        # list_external_attributes (dominio nuevo, DATOS) en vez de spec_templates.body (legacy). Nunca
        # Template.body/header/footer -- eso es presentación (un diseño de SALIDA), un concepto distinto.
        def render_sections():
            nonlocal attrs_sections_panel

            @ui.refreshable
            def _sections_panel():
                _render_sections_body()
            attrs_sections_panel = _sections_panel
            _sections_panel()

        def _render_sections_body():
            if kind.value not in ('input', 'mixed'):
                ui.label('Esto solo aplica a una plantilla de ENTRADA o MIXTA.').classes('text-sm text-gray-400')
                return
            nonlocal attrs_body_rows, attrs_canvas_rows
            with ui.row().classes('items-center justify-between w-full'):
                ui.label('Secciones y campos').classes('font-semibold')
                ui.icon('info', size='xs', color='grey').classes('cursor-help').tooltip(
                    'Campos propios de ESTA plantilla (se guardan en Template.list_attributes, no en '
                    'spec_templates.body) -- mismo editor que Plantillas, lista o lienzo arrastrable.')
            ui.toggle({'list': 'Vista de lista', 'canvas': 'Vista de lienzo'}, value=attrs_view_mode['value']) \
                .props('dense no-caps').mark('layout-attrs-view-mode') \
                .on_value_change(lambda e: (attrs_view_mode.__setitem__('value', e.value), _attrs_refresh()))

            def _field_catalog():
                known = KNOWN_FIELDS_BY_APPLIES_TO.get(applies_to.value, ())
                labels = KNOWN_FIELD_LABELS.get(applies_to.value, {})
                return known, labels

            @ui.refreshable
            def _body_rows():
                if attrs_view_mode['value'] != 'list':
                    return
                known, labels = _field_catalog()

                def render_node(node, siblings, index, depth):
                    def move(delta, siblings=siblings, index=index):
                        j = index + delta
                        if 0 <= j < len(siblings):
                            siblings[index], siblings[j] = siblings[j], siblings[index]
                            _attrs_refresh()

                    with ui.column().classes('w-full gap-1').style(f'margin-left:{depth * 28}px'):
                        with ui.row().classes('items-center gap-2 w-full no-wrap'):
                            ui.icon((node.get('icon') or 'folder') if node['kind'] == 'group' else 'description', size='sm', color='grey')
                            ui.input('Etiqueta', value=node.get('label', '')).props('outlined dense').classes('grow') \
                                .mark('layout-attr-label').on_value_change(lambda e, node=node: node.__setitem__('label', e.value))
                            if node['kind'] == 'group':
                                icon_options = {k: f'{k}{_ICON_SEP}{v}' for k, v in GROUP_ICON_OPTIONS.items()}
                                icon_select = ui.select(icon_options, value=node.get('icon') or 'folder', label='Ícono') \
                                    .props('outlined dense').classes('w-44').mark('layout-attr-icon') \
                                    .on_value_change(lambda e, node=node: (node.__setitem__('icon', e.value), _attrs_refresh()))
                                icon_select.add_slot('option', '''
                                    <q-item v-bind="props.itemProps">
                                        <q-item-section avatar><q-icon :name="props.opt.label.split('@@')[0]" /></q-item-section>
                                        <q-item-section><q-item-label>{{ props.opt.label.split('@@')[1] }}</q-item-label></q-item-section>
                                    </q-item>
                                ''')
                                icon_select.add_slot('selected-item', '''
                                    <div class="row items-center no-wrap">
                                        <q-icon :name="props.opt.label.split('@@')[0]" class="q-mr-xs" />
                                        <div>{{ props.opt.label.split('@@')[1] }}</div>
                                    </div>
                                ''')
                            if node['kind'] == 'field':
                                options = {k: labels.get(k, k) for k in known}
                                options[CUSTOM_SENTINEL] = 'Campo nuevo (definido por esta plantilla)'
                                choice = node['field_key'] if node['field_key'] in known else CUSTOM_SENTINEL

                                def on_choice(e, node=node):
                                    if e.value == CUSTOM_SENTINEL:
                                        if node['field_key'] in known:
                                            node['field_key'] = _slug(node.get('label'))
                                        node['field_type'] = node.get('field_type') or 'text'
                                    else:
                                        node['field_key'] = e.value
                                        node['field_type'] = None
                                    _attrs_refresh()
                                ui.select(options, value=choice, label='Campo').props('outlined dense').classes('w-64') \
                                    .mark('layout-attr-field').on_value_change(on_choice)
                                if choice == CUSTOM_SENTINEL:
                                    ui.select(CUSTOM_FIELD_TYPE_LABELS, value=node.get('field_type') or 'text', label='Tipo') \
                                        .props('outlined dense').classes('w-40').mark('layout-attr-type') \
                                        .on_value_change(lambda e, node=node: (node.__setitem__('field_type', e.value), _attrs_refresh()))
                                    if node.get('field_type') == 'radio':
                                        _radio_options_editor(node)
                            ui.select({'full': 'Completo', 'half': 'Mitad'}, value=node.get('width', 'full'), label='Ancho') \
                                .props('outlined dense').classes('w-32').mark('layout-attr-width') \
                                .on_value_change(lambda e, node=node: (node.__setitem__('width', e.value), _attrs_refresh()))
                            if node['kind'] == 'group':
                                ui.checkbox('Pestaña en el visor', value=bool(node.get('as_tab'))).mark('layout-attr-as-tab') \
                                    .on_value_change(lambda e, node=node: node.__setitem__('as_tab', e.value))
                            ui.button(icon='arrow_upward', on_click=lambda: move(-1)).props('flat round dense').mark('layout-attr-up')
                            ui.button(icon='arrow_downward', on_click=lambda: move(1)).props('flat round dense').mark('layout-attr-down')
                            ui.button(icon='delete', on_click=lambda node=node: (siblings.remove(node), _attrs_refresh())) \
                                .mark('layout-attr-delete').props('flat round dense color=negative')
                        if node['kind'] == 'group':
                            children = node.setdefault('children', [])
                            for child_index, child in enumerate(children):
                                render_node(child, children, child_index, depth + 1)
                            with ui.row().classes('gap-2').style(f'margin-left:{(depth + 1) * 28}px'):
                                ui.button('Agregar campo', icon='add', on_click=lambda children=children: (children.append(_new_field_node()), _attrs_refresh())) \
                                    .props('flat dense color=primary').mark('layout-attr-add-child-field')
                                ui.button('Agregar grupo', icon='add', on_click=lambda children=children: (children.append(_new_group_node()), _attrs_refresh())) \
                                    .props('flat dense color=primary').mark('layout-attr-add-child-group')

                if not d['attrs']:
                    ui.label('Ninguno todavía.').classes('text-sm text-gray-400')
                for i, node in enumerate(d['attrs']):
                    render_node(node, d['attrs'], i, 0)
            attrs_body_rows = _body_rows
            attrs_body_rows()

            # ---------------------------------------------------------------- Vista de lienzo (mismo patrón
            # de arrastre que spec_templates.py -- grilla de 12 columnas, drag&drop, panel de propiedades).
            attrs_drag_state = {'kind': None, 'siblings': None, 'index': None, 'field_key': None}
            attrs_selected = {'node': None}

            def _attrs_drop(target_siblings, target_index):
                if attrs_drag_state['kind'] == 'move' and attrs_drag_state['siblings'] is not None:
                    origin_siblings, origin_index = attrs_drag_state['siblings'], attrs_drag_state['index']
                    node = origin_siblings.pop(origin_index)
                    insert_at = target_index - 1 if origin_siblings is target_siblings and origin_index < target_index else target_index
                    target_siblings.insert(max(0, insert_at), node)
                    attrs_selected['node'] = node
                elif attrs_drag_state['kind'] == 'new':
                    _, labels = _field_catalog()
                    node = _new_field_node()
                    if attrs_drag_state['field_key'] != CUSTOM_SENTINEL:
                        node['field_key'], node['field_type'] = attrs_drag_state['field_key'], None
                        node['label'] = labels.get(attrs_drag_state['field_key'], attrs_drag_state['field_key'])
                    target_siblings.insert(target_index, node)
                    attrs_selected['node'] = node
                attrs_drag_state['kind'] = None
                _attrs_refresh()

            def _attrs_inspector():
                node = attrs_selected['node']
                if not node:
                    ui.label('Hacé clic en una tarjeta para editarla.').classes('text-sm text-gray-400')
                    return
                with ui.row().classes('items-center gap-2 w-full no-wrap'):
                    ui.input('Etiqueta', value=node.get('label', '')).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('label', e.value), _attrs_refresh()))
                    ui.select(WIDTH_OPTIONS, value=node_col_span(node), label='Ancho').props('outlined dense').classes('w-36') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('col_span', e.value), _attrs_refresh()))

                    def remove_selected(node=node):
                        for siblings in _attrs_sibling_lists():
                            if node in siblings:
                                siblings.remove(node)
                                break
                        attrs_selected['node'] = None
                        _attrs_refresh()
                    ui.button(icon='delete', on_click=remove_selected).props('flat round dense color=negative')
                if node['kind'] == 'field':
                    known, labels = _field_catalog()
                    bound = labels.get(node.get('field_key'), node.get('field_key')) if node.get('field_type') is None \
                        else f'Campo propio ({CUSTOM_FIELD_TYPE_LABELS.get(node.get("field_type"), node.get("field_type"))})'
                    ui.label(f'Campo: {bound} — para cambiarlo, usá la Vista de lista').classes('text-xs text-gray-400')

            def _attrs_sibling_lists():
                def _siblings_in(nodes):
                    yield nodes
                    for n in nodes:
                        if n.get('kind') == 'group':
                            yield from _siblings_in(n.get('children') or [])
                yield from _siblings_in(d['attrs'])

            def _attrs_card(node, siblings, index):
                span = node_col_span(node)
                with ui.element('div').style(f'grid-column:span {span};min-width:0') \
                        .on('dragover.prevent', lambda: None).on('drop', lambda s=siblings, i=index: _attrs_drop(s, i)):
                    with ui.card().classes('w-full p-2 gap-0').style('cursor:pointer') \
                            .on('click', lambda node=node: (attrs_selected.__setitem__('node', node), attrs_canvas_rows.refresh())):
                        with ui.row().classes('items-center gap-1 no-wrap w-full'):
                            handle = ui.icon('drag_indicator', size='xs', color='grey').classes('cursor-grab')
                            handle.props(f'draggable=true ondragstart="event.dataTransfer.setData(\'text/plain\',\'{node["id"]}\')"') \
                                .on('dragstart', lambda s=siblings, i=index: attrs_drag_state.update(kind='move', siblings=s, index=i, field_key=None))
                            ui.icon('folder' if node['kind'] == 'group' else 'description', size='xs', color='grey')
                            ui.label(node.get('label') or '(sin etiqueta)').classes('text-sm font-medium ellipsis')
                        ui.label(f'{span}/12').classes('text-xs text-gray-400')
                    if node['kind'] == 'group':
                        with ui.column().classes('w-full').style('margin-left:12px;border-left:2px solid #e5e7eb;padding-left:10px'):
                            _attrs_grid(node.setdefault('children', []))

            def _attrs_grid(nodes):
                with ui.element('div').style('display:grid;grid-template-columns:repeat(12,1fr);gap:8px;width:100%'):
                    for index, node in enumerate(nodes):
                        _attrs_card(node, nodes, index)
                    with ui.element('div').style('grid-column:span 12;min-height:30px;border:1px dashed #d1d5db;border-radius:6px;display:flex;align-items:center;justify-content:center') \
                            .on('dragover.prevent', lambda: None).on('drop', lambda s=nodes: _attrs_drop(s, len(s))):
                        ui.label('Soltar acá para agregar al final').classes('text-xs text-gray-400')

            def _attrs_palette():
                known, labels = _field_catalog()
                with ui.column().classes('gap-1').style('width:220px;flex-shrink:0'):
                    ui.label('Campos (arrastrá al lienzo)').classes('text-xs text-gray-500 font-semibold')
                    for key in known:
                        chip = ui.chip(labels.get(key, key), icon='drag_indicator').props('outline dense square')
                        chip.props(f'draggable=true ondragstart="event.dataTransfer.setData(\'text/plain\',\'{key}\')"') \
                            .on('dragstart', lambda key=key: attrs_drag_state.update(kind='new', field_key=key, siblings=None))
                    chip = ui.chip('Campo nuevo (propio)', icon='add').props('outline dense square color=primary')
                    chip.props(f'draggable=true ondragstart="event.dataTransfer.setData(\'text/plain\',\'{CUSTOM_SENTINEL}\')"') \
                        .on('dragstart', lambda: attrs_drag_state.update(kind='new', field_key=CUSTOM_SENTINEL, siblings=None))

            @ui.refreshable
            def _canvas_rows():
                if attrs_view_mode['value'] != 'canvas':
                    return
                with ui.row().classes('w-full gap-4 items-start no-wrap'):
                    with ui.column().classes('grow gap-2').style('min-width:0'):
                        if not d['attrs']:
                            ui.label('Ninguno todavía — arrastrá un campo de la derecha.').classes('text-sm text-gray-400')
                        _attrs_grid(d['attrs'])
                    _attrs_palette()
                ui.separator()
                _attrs_inspector()
            attrs_canvas_rows = _canvas_rows
            attrs_canvas_rows()

            ui.button('Agregar campo', icon='add', on_click=lambda: (d['attrs'].append(_new_field_node()), _attrs_refresh())) \
                .props('outline dense color=primary mt-2').mark('layout-attr-add-field')
            ui.button('Agregar sección', icon='add', on_click=lambda: (d['attrs'].append(_new_group_node()), _attrs_refresh())) \
                .props('outline dense color=primary mt-2').mark('layout-attr-add-group')

        def render_linked_story():
            nonlocal attrs_linked_story_panel

            @ui.refreshable
            def _panel():
                if not (applies_to.value == 'test_case' and kind.value in ('input', 'mixed')):
                    ui.label('Esto solo aplica a una plantilla de ENTRADA/MIXTA de Caso de prueba.').classes('text-sm text-gray-400')
                    return
                ui.label('Por cada plantilla de Historia de usuario del proyecto, elegí qué campos suyos se '
                         'muestran en el previsualizador del Caso de prueba cuando está ligado a una Historia que la usa — '
                         'sin elegir ninguno, no se muestra nada de la Historia más allá de su título.').classes('text-sm text-gray-500')
                parents = _schema_templates('user_story', pid)
                if not parents:
                    empty_state('Este proyecto no tiene plantillas de Historia de usuario todavía.')
                    return
                for parent in parents:
                    fields = list(iter_template_fields(parent.get('body')))
                    if not fields:
                        continue
                    options = {f['field_key']: f.get('label') or f['field_key'] for f in fields}
                    current_keys = [k for k in d['linked_story_fields'].get(parent['id'], []) if k in options]
                    ui.select(options, multiple=True, clearable=True, value=current_keys, label=parent['name']) \
                        .props('outlined dense use-chips').classes('w-full').mark(f'layout-linked-story-{parent["id"]}') \
                        .on_value_change(lambda e, parent=parent: d['linked_story_fields'].__setitem__(parent['id'], e.value))
            attrs_linked_story_panel = _panel
            _panel()

        # Vista previa de "Secciones y campos" (ver _attrs_refresh/render_sections arriba) -- un ANCLA DE
        # CENTRO extra ("Vista previa (campos)"), separada de "Documento" (que sigue resolviendo
        # Encabezado/Cuerpo/Pie del Lienzo, el diseño de SALIDA). `d['attrs']` todavía no se renderiza con
        # datos reales (eso -- conectar HU/TC al dominio nuevo -- es el siguiente incremento grande, ver
        # memoria de sesión); mientras tanto, reusa el MISMO previsualizador que ya usa spec_templates.py
        # (spec_report.build_template_preview/render_spec_html, con lorem ipsum/placeholders) para poder
        # comparar ambos (el legacy recién traído y el nativo) hasta que todo se homologue. Es un documento
        # HTML completo (HTML_CSS propio, no la tipografía del Diseñador) -- se embebe en un <iframe srcdoc>
        # en vez de con live_doc_html (que espera un FRAGMENTO, no un documento completo).
        @ui.refreshable
        def attrs_document_view():
            # build_template_preview solo sabe previsualizar 'user_story'/'test_case' como plantilla de
            # ENTRADA (cualquier otro "Aplica a" cae a build_story_report_data, pensado para un diseño de
            # SALIDA 'report' de spec_templates.py, no para esto) -- coherente con que "Secciones y campos"
            # solo tiene sentido declarando campos propios de una Historia o un Caso de prueba.
            if applies_to.value not in ('user_story', 'test_case'):
                ui.label('Vista previa de «Secciones y campos» disponible solo para "Aplica a: Historia de '
                         'usuario" o "Caso de prueba".').classes('text-sm text-gray-400 p-4')
                return
            if current is None:
                ui.label('Guardá el diseño primero (botón «Guardar» del riel) para ver esta vista previa.') \
                    .classes('text-sm text-gray-400 p-4')
                return
            # Un documento HTML COMPLETO (HTML_CSS propio, no la tipografía del Diseñador) no cabe como
            # `ui.html(..., sanitize=False)` (eso espera un FRAGMENTO, ver live_doc_html) -- se escribe a disco
            # y se embebe por <iframe src=...>, mismo mecanismo que ya sirve evidencias (core.evidence_path
            # exige que el nombre empiece con el id real, nunca 'draft'). `?v=` fuerza al iframe a recargar en
            # cada refresh (si no, el navegador cachearía la primera versión server-side al no cambiar la URL).
            attrs_preview_state['version'] = attrs_preview_state.get('version', 0) + 1
            draft = {'name': name.value or 'Vista previa', 'applies_to': applies_to.value, 'body': d['attrs']}
            url = host().serve_html(current['id'], 'attrs-preview.html', host().input_preview_html(draft))
            ui.html(f'<iframe style="width:100%;height:100%;min-height:70vh;border:none" '
                   f'src="{url}?v={attrs_preview_state["version"]}"></iframe>', sanitize=False).classes('w-full h-full')

        def _loaded_input_templates():
            chosen = set(state['input_template_ids'])
            return [t for t in _schema_templates(applies_to.value, pid) if t['id'] in chosen]

        def _get_preview_record():
            if not state['preview_record_id']:
                return None
            return host().preview_record(applies_to.value, state['preview_record_id'])

        def _all_sibling_lists():
            def _siblings_in(nodes):
                yield nodes
                for n in nodes:
                    if n.get('kind') in ('container', 'repeat', 'related'):
                        yield from _siblings_in(n.get('children') or [])
            for region_key, _ in _REGIONS:
                yield from _siblings_in(d[region_key])

        def _find_ancestor_repeatable(node_id):
            """El 'repeat' o 'related' ancestro más cercano de `node_id` (o None si no está dentro de
            ninguno de los dos) -- para que el panel de Propiedades de un 'field' sepa qué origen extra
            ofrecer: "Columna de la fila" bajo un 'repeat', "Dato del Caso de prueba relacionado" bajo un
            'related'."""
            def _search(nodes, current):
                for n in nodes:
                    next_current = n if n['kind'] in ('repeat', 'related') else current
                    if n['id'] == node_id:
                        return current
                    found = _search(n.get('children') or [], next_current)
                    if found is not None:
                        return found
                return None
            for region_key, _ in _REGIONS:
                found = _search(d[region_key], None)
                if found is not None:
                    return found
            return None

        def _refresh(tree=False, inspector=False, document=False):
            """Las 3 áreas (árbol/propiedades/vista previa) son paneles SEPARADOS de workspace_layout ahora --
            cada una se refresca a demanda, nunca todas juntas por reflejo. Esto es, de hecho, lo que resuelve
            el bug de foco perdido al tipear (ver core memoria de sesión): refrescar `document_view` en cada
            tecla es seguro porque vive en otro panel/otro árbol del DOM que el input que se está editando."""
            if tree:
                _tree.refresh()
            if inspector:
                _inspector_panel.refresh()
            if document:
                document_view.refresh()

        def _drop(target_siblings, target_index):
            if drag_state['kind'] == 'move' and drag_state['siblings'] is not None:
                origin_siblings, origin_index = drag_state['siblings'], drag_state['index']
                node = origin_siblings.pop(origin_index)
                insert_at = target_index - 1 if origin_siblings is target_siblings and origin_index < target_index else target_index
                target_siblings.insert(max(0, insert_at), node)
                selected['node'] = node
            elif drag_state['kind'] == 'new':
                node = _new_node(drag_state['new_kind'])
                target_siblings.insert(target_index, node)
                selected['node'] = node
            drag_state['kind'] = None
            _refresh(tree=True, inspector=True, document=True)

        def _render_node(node, siblings, index):
            span = node.get('col_span', 12)
            with ui.element('div').style(f'grid-column:span {span};min-width:0') \
                    .on('dragover.prevent', lambda: None).on('drop', lambda s=siblings, i=index: _drop(s, i)):
                border = '2px solid #2563eb' if selected['node'] is node else '1px solid #e5e7eb'
                with ui.card().classes('w-full p-2 gap-0').style(f'cursor:pointer;border:{border}') \
                        .on('click', lambda node=node: (selected.__setitem__('node', node), _refresh(tree=True, inspector=True))):
                    with ui.row().classes('items-center gap-1 no-wrap w-full'):
                        handle = ui.icon('drag_indicator', size='xs', color='grey').classes('cursor-grab')
                        handle.props(f'draggable=true ondragstart="event.dataTransfer.setData(\'text/plain\',\'{node["id"]}\')"') \
                            .on('dragstart', lambda s=siblings, i=index: drag_state.update(kind='move', siblings=s, index=i, new_kind=None))
                        ui.icon(_NODE_ICON.get(node['kind'], 'crop_square'), size='xs', color='grey')
                        ui.label(_node_label(node)).classes('text-sm font-medium ellipsis')
                    ui.label(f'{span}/12').classes('text-xs text-gray-400')
                if node['kind'] in ('container', 'repeat', 'related'):
                    with ui.column().classes('w-full').style('margin-left:10px;border-left:2px solid #e5e7eb;padding-left:8px;padding-top:6px'):
                        _render_children(node.setdefault('children', []))

        def _render_children(nodes):
            """SIEMPRE la misma grilla de 12 columnas, sea un Contenedor fila/columna o una región de primer
            nivel (Encabezado/Cuerpo/Pie): el `col_span` de cada hijo decide si queda en línea con el
            siguiente o pasa a una fila nueva (el grid de CSS empaqueta solo, sin que haga falta envolver a
            mano en un Contenedor fila) -- layout_to_blocks (core.pack_grid_rows) hace exactamente lo mismo
            del lado del documento exportado, así que el lienzo y la vista previa siempre quedan de acuerdo."""
            with ui.element('div').style('display:grid;grid-template-columns:repeat(12,1fr);gap:8px;width:100%'):
                for index, node in enumerate(nodes):
                    _render_node(node, nodes, index)
                with ui.element('div').style('grid-column:span 12;min-height:28px;border:1px dashed #d1d5db;border-radius:6px;'
                                              'display:flex;align-items:center;justify-content:center') \
                        .on('dragover.prevent', lambda: None).on('drop', lambda s=nodes: _drop(s, len(s))):
                    ui.label('Soltar acá').classes('text-xs text-gray-400')

        def _draggable_palette_item(new_kind, label, icon, tooltip_only=False):
            """UN elemento arrastrable de la paleta -- `tooltip_only=True` (estilo 'solo íconos') muestra nada
            más el ícono, con el nombre como tooltip; si no, ícono + etiqueta corta dentro del mismo botón."""
            base = 'flex items-center justify-center gap-1' if tooltip_only else 'flex flex-col items-center justify-center gap-1'
            with ui.element('div').classes(f'{base} rounded-borders cursor-grab hover:bg-blue-50 transition-colors') \
                    .style('border:1px solid #d1d5db;padding:8px;min-height:56px;color:#1976d2') \
                    .props(f'draggable=true ondragstart="event.dataTransfer.setData(\'text/plain\',\'{new_kind}\')"') as el:
                el.on('dragstart', lambda new_kind=new_kind: drag_state.update(kind='new', new_kind=new_kind, siblings=None))
                ui.icon(icon).classes('text-xl')
                if not tooltip_only:
                    ui.label(label).classes('text-xs text-center leading-tight')
            if tooltip_only:
                el.tooltip(label)
            return el

        _PALETTE_STYLE_KEY = 'report_designer_palette_style'

        @ui.refreshable
        def _palette():
            # Panel del riel lateral ("Elementos") -- a propósito separado del Lienzo: éste solo tiene
            # Encabezado/Cuerpo/Pie, nada más (pedido explícito del usuario). Dos estilos intercambiables
            # (recordado por usuario, mismo mecanismo `remembered` que el resto de la página): 'compact'
            # (ícono + etiqueta corta, grilla de 2) e 'icons' (solo ícono, grilla de 4, nombre en tooltip).
            style, set_style = remembered(_PALETTE_STYLE_KEY, 'compact')

            def toggle_style():
                set_style('icons' if style == 'compact' else 'compact')
                _palette.refresh()
            with ui.row().classes('items-center justify-between w-full no-wrap'):
                ui.label('Elementos').classes('text-xs text-gray-500 font-semibold')
                ui.button(icon='apps' if style == 'compact' else 'view_comfy', on_click=toggle_style) \
                    .props('flat round dense').mark('palette-style-toggle') \
                    .tooltip('Ver solo íconos' if style == 'compact' else 'Ver íconos con etiqueta')
            ui.label('(arrastrá a una región)').classes('text-xs text-gray-400 -mt-1')
            cols = 2 if style == 'compact' else 4
            with ui.element('div').classes('w-full').style(f'display:grid;grid-template-columns:repeat({cols},1fr);gap:6px'):
                for new_kind, label, icon in PALETTE_ITEMS:
                    _draggable_palette_item(new_kind, label, icon, tooltip_only=(style == 'icons'))

        @ui.refreshable
        def _tree():
            with ui.column().classes('w-full gap-2'):
                for region_key, region_label in _REGIONS:
                    # Encabezado/Pie solo se muestran si el toggle de "Configuración" los activó -- de verdad
                    # opcionales (ver state['has_header']/['has_footer']), no solo "vacíos si no se usan".
                    # Cuerpo siempre se muestra (Template.body es obligatorio).
                    if region_key == 'header' and not state['has_header']:
                        continue
                    if region_key == 'footer' and not state['has_footer']:
                        continue
                    with ui.card().classes('w-full p-3'):
                        ui.label(region_label).classes('text-sm font-semibold text-gray-600')
                        _render_children(d[region_key])

        @ui.refreshable
        def _inspector_panel():
            node = selected['node']
            if not node:
                ui.label('Hacé clic en un elemento del árbol para editarlo.').classes('text-sm text-gray-400')
                return
            with ui.row().classes('items-center gap-2 w-full no-wrap'):
                ui.select(WIDTH_OPTIONS, value=node.get('col_span', 12), label='Ancho (dentro de una fila)').props('outlined dense').classes('w-56') \
                    .on_value_change(lambda e, node=node: (node.__setitem__('col_span', e.value), _refresh(tree=True, document=True)))

                def remove_selected(node=node):
                    for siblings in _all_sibling_lists():
                        if node in siblings:
                            siblings.remove(node)
                            break
                    selected['node'] = None
                    _refresh(tree=True, inspector=True, document=True)
                ui.button(icon='delete', on_click=remove_selected).props('flat round dense color=negative')
            if node['kind'] == 'container':
                with ui.row().classes('items-center gap-2 w-full no-wrap mt-2'):
                    ui.select({'row': 'Fila', 'column': 'Columna'}, value=node.get('direction', 'column'), label='Dirección') \
                        .props('outlined dense').classes('w-32') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('direction', e.value), _refresh(tree=True, document=True)))
                    ui.number('Separación (px)', value=node.get('gap', 16), min=0, max=64).props('outlined dense').classes('w-36') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('gap', int(e.value or 0)), _refresh(document=True)))
                    ui.input('Color de fondo', value=node.get('background') or '').props('outlined dense').classes('w-40') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('background', (e.value or '').strip() or None), _refresh(document=True)))
                    ui.checkbox('Borde', value=bool(node.get('border'))) \
                        .on_value_change(lambda e, node=node: (node.__setitem__('border', e.value), _refresh(document=True)))
            elif node['kind'] == 'line':
                with ui.row().classes('items-center gap-2 w-full no-wrap mt-2'):
                    ui.select({'horizontal': 'Horizontal', 'vertical': 'Vertical'}, value=node.get('orientation', 'horizontal'), label='Orientación') \
                        .props('outlined dense').classes('w-36') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('orientation', e.value), _refresh(document=True)))
                    ui.number('Grosor (px)', value=node.get('thickness', 1), min=1, max=20).props('outlined dense').classes('w-32') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('thickness', int(e.value or 1)), _refresh(document=True)))
                    ui.input('Color', value=node.get('color') or '#d1d5db').props('outlined dense').classes('w-32') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('color', (e.value or '').strip() or '#d1d5db'), _refresh(document=True)))
            elif node['kind'] == 'table':
                input_templates = _loaded_input_templates()
                with ui.row().classes('items-center gap-2 w-full no-wrap mt-2'):
                    ui.select({'literal': 'Contenido literal (lo escribo yo)', 'field': 'Campo de la plantilla asociada (tipo Tabla)',
                              'listing': 'Listado de registros del proyecto (una fila por cada uno)'},
                             value=node.get('mode', 'literal'), label='Origen de los datos').props('outlined dense').classes('w-80') \
                        .on_value_change(lambda e, node=node: (node.__setitem__('mode', e.value), _refresh(tree=True, inspector=True, document=True)))
                if node.get('mode') == 'field':
                    table_catalog = _table_field_catalog(input_templates)
                    if not table_catalog:
                        ui.label('Las Plantillas de entrada asociadas (arriba) no definen ningún campo propio tipo Tabla todavía.') \
                            .classes('text-xs text-amber-700 mt-2')
                    else:
                        current_key = node.get('field_key') if node.get('field_key') in table_catalog else None

                        def on_table_field_change(e, node=node, catalog=table_catalog):
                            node['field_key'] = e.value or ''
                            node['label'] = catalog.get(e.value, e.value or '')
                            _refresh(tree=True, document=True)
                        ui.select(table_catalog, value=current_key, label='Campo (tipo Tabla)').props('outlined dense').classes('w-72 mt-2') \
                            .on_value_change(on_table_field_change)
                    # "Valor de ejemplo" (`elementData`) -- misma idea que en 'field': útil para previsualizar
                    # antes de que exista o se asocie la Plantilla real con ese campo tipo Tabla. Fijo en
                    # 'table' (este modo siempre resuelve a una tabla, no hace falta elegir Tipo como en
                    # 'field', que puede resolver a cualquiera de los 8).
                    node['field_type'] = 'table'
                    _manual_example_editor(node, lambda: _refresh(document=True), key='element_data')
                elif node.get('mode') == 'listing':
                    if not PREVIEW_TABLE_BY_APPLIES_TO.get(applies_to.value):
                        ui.label('Listado: no disponible para "Aplica a: Reporte" en esta fase -- elegí Historia de usuario o Caso de prueba.') \
                            .classes('text-xs text-amber-700 mt-2')
                    else:
                        catalog = _field_catalog(applies_to.value, input_templates)
                        template_only = _template_only_field_keys(input_templates)
                        ui.label('Columnas (en orden, una fila real por cada registro del proyecto):').classes('text-xs text-gray-500 mt-2')

                        def open_example_dialog(col, node=node):
                            # Ojo: NO refrescar _listing_columns_rows en cada tecla acá -- esa refreshable vive
                            # en el panel de atrás (el diálogo no es su hijo), pero igual interfiere con el
                            # input abierto si se la hace reconstruirse en cada keystroke (mismo gotcha que
                            # feedback_nicegui_refreshable_keystroke_loses_focus). Nada en la fila de columnas
                            # depende del `example`, así que no hace falta refrescarla desde acá.
                            with ui.dialog() as dialog, ui.card().classes('w-96'):
                                _manual_example_editor(col, lambda: _refresh(document=True))
                                ui.button('Cerrar', on_click=dialog.close).props('flat')
                            dialog.open()

                        @ui.refreshable
                        def _listing_columns_rows(node=node):
                            columns = node.setdefault('columns', [])
                            for i, col in enumerate(columns):
                                with ui.row().classes('items-center gap-2 w-full no-wrap'):
                                    ui.label(col.get('label') or col.get('field_key')).classes('grow text-sm')
                                    if col.get('source') == 'manual':
                                        ui.icon('tune').classes('text-xs text-gray-400').tooltip(
                                            CUSTOM_FIELD_TYPE_LABELS.get(col.get('field_type'), col.get('field_type')))
                                        ui.button(icon='edit', on_click=lambda col=col: open_example_dialog(col)) \
                                            .props('flat round dense').tooltip('Editar valor de ejemplo')
                                    ui.button(icon='delete', on_click=lambda columns=columns, i=i: (
                                        columns.pop(i), _listing_columns_rows.refresh(), _refresh(tree=True, document=True))) \
                                        .props('flat round dense color=negative')
                        _listing_columns_rows()

                        if not catalog:
                            ui.label('No hay campos para elegir todavía: usá "Agregar columna manual" abajo.') \
                                .classes('text-xs text-amber-700 mt-2')
                        else:
                            def on_add_column(e, node=node, catalog=catalog, template_only=template_only):
                                if not e.value:
                                    return
                                columns = node.setdefault('columns', [])
                                columns.append({'field_key': e.value, 'source': 'template' if e.value in template_only else 'fixed',
                                               'label': catalog.get(e.value, e.value)})
                                add_column.set_value(None)
                                _listing_columns_rows.refresh()
                                _refresh(tree=True, document=True)
                            add_column = ui.select(catalog, value=None, label='Agregar columna').props('outlined dense').classes('w-72 mt-2') \
                                .on_value_change(on_add_column)

                        with ui.row().classes('items-center gap-2 mt-2'):
                            manual_key = ui.input('Clave manual (field_key)').props('outlined dense').classes('w-48')
                            manual_type = ui.select(CUSTOM_FIELD_TYPE_LABELS, value='text', label='Tipo').props('outlined dense').classes('w-44')

                            def on_add_manual_column(node=node, manual_key=manual_key, manual_type=manual_type):
                                key = (manual_key.value or '').strip()
                                if not key:
                                    return
                                columns = node.setdefault('columns', [])
                                columns.append({'field_key': key, 'source': 'manual', 'field_type': manual_type.value,
                                               'label': key, 'example': None})
                                manual_key.set_value('')
                                _listing_columns_rows.refresh()
                                _refresh(tree=True, document=True)
                            ui.button('Agregar columna manual', icon='add', on_click=on_add_manual_column).props('outline dense')
                        node['field_type'] = 'table'
                        ui.label('Filas de ejemplo (se usan directo como filas de la tabla en la vista previa cuando '
                                 'no hay registros reales todavía -- usá como encabezado el mismo texto de las '
                                 'columnas de arriba):').classes('text-xs text-gray-500 mt-2')
                        _manual_example_editor(node, lambda: _refresh(document=True), key='element_data')
                else:
                    ui.label('Contenido de la tabla:').classes('text-xs text-gray-500 mt-2')
                    custom_table_editor({'data': node}, 'data', lambda: document_view.refresh())
            elif node['kind'] == 'text':
                with ui.row().classes('items-center gap-2 w-full no-wrap mt-2'):
                    ui.checkbox('Es un título', value=bool(node.get('heading'))) \
                        .on_value_change(lambda e, node=node: (node.__setitem__('heading', e.value), _refresh(inspector=True, document=True)))
                    if node.get('heading'):
                        ui.number('Nivel', value=node.get('level', 2), min=1, max=4).props('outlined dense').classes('w-24') \
                            .on_value_change(lambda e, node=node: (node.__setitem__('level', int(e.value or 2)), _refresh(document=True)))
                # Sin _refresh(tree=True)/refrescarse a sí mismo acá: recrear el árbol o este mismo panel en
                # cada tecla le borraría el foco al textarea (ver core memoria de sesión) -- la etiqueta del
                # nodo en el árbol queda desactualizada hasta el próximo refresh real (cosmético, aceptado).
                # document_view SÍ se refresca en cada tecla: al vivir en otro panel, no le afecta el foco.
                ui.textarea('Contenido', value=node.get('value', '')).props('outlined dense').classes('w-full mt-2') \
                    .on_value_change(lambda e, node=node: (node.__setitem__('value', e.value), document_view.refresh()))
            elif node['kind'] == 'image':
                ui.input('Etiqueta', value=node.get('label', '')).props('outlined dense').classes('w-64 mt-2') \
                    .on_value_change(lambda e, node=node: (node.__setitem__('label', e.value), document_view.refresh()))
                file_ref = node.get('file')
                ui.label(f'Archivo: {file_ref["filename"]}' if file_ref else 'Ningún archivo todavía.').classes('text-xs text-gray-500')

                async def on_upload(event, node=node):
                    try:
                        raw = await read_upload(event)
                        node['file'] = save_file(raw, event.file.name, event.file.content_type)
                        _refresh(tree=True, document=True)
                    except Exception as exc:
                        ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
                ui.upload(on_upload=on_upload, auto_upload=True).props('flat bordered accept="image/*"').classes('w-full')
            elif node['kind'] == 'list':
                ui.checkbox('Numerada', value=bool(node.get('ordered'))) \
                    .on_value_change(lambda e, node=node: (node.__setitem__('ordered', e.value), document_view.refresh()))

                @ui.refreshable
                def _list_rows(node=node):
                    items = node.setdefault('items', [])
                    for i, item in enumerate(items):
                        with ui.row().classes('items-center gap-2 w-full no-wrap'):
                            ui.input(value=item).props('outlined dense').classes('grow') \
                                .on_value_change(lambda e, items=items, i=i: (items.__setitem__(i, e.value), document_view.refresh()))
                            ui.button(icon='delete', on_click=lambda items=items, i=i: (items.pop(i), _list_rows.refresh(), _refresh(tree=True, document=True))) \
                                .props('flat round dense color=negative')
                _list_rows()
                ui.button('Agregar elemento', icon='add', on_click=lambda node=node: (node.setdefault('items', []).append('Elemento'), _list_rows.refresh(), _refresh(tree=True, document=True))) \
                    .props('outline dense color=primary')
            elif node['kind'] == 'checklist':
                @ui.refreshable
                def _checklist_rows(node=node):
                    items = node.setdefault('items', [])
                    for i, item in enumerate(items):
                        with ui.row().classes('items-center gap-2 w-full no-wrap'):
                            ui.checkbox(value=bool(item.get('checked'))) \
                                .on_value_change(lambda e, item=item: (item.__setitem__('checked', e.value), document_view.refresh()))
                            ui.input(value=item.get('label', '')).props('outlined dense').classes('grow') \
                                .on_value_change(lambda e, item=item: (item.__setitem__('label', e.value), document_view.refresh()))
                            ui.button(icon='delete', on_click=lambda items=items, i=i: (items.pop(i), _checklist_rows.refresh(), _refresh(tree=True, document=True))) \
                                .props('flat round dense color=negative')
                _checklist_rows()
                ui.button('Agregar opción', icon='add',
                         on_click=lambda node=node: (node.setdefault('items', []).append({'label': 'Opción', 'checked': False}), _checklist_rows.refresh(), _refresh(tree=True, document=True))) \
                    .props('outline dense color=primary')
            elif node['kind'] == 'repeat':
                input_templates = _loaded_input_templates()
                table_catalog = _table_field_catalog(input_templates)
                if not table_catalog:
                    ui.label('Las Plantillas de entrada asociadas (arriba) no definen ningún campo propio tipo Tabla todavía.') \
                        .classes('text-xs text-amber-700 mt-2')
                else:
                    current_key = node.get('field_key') if node.get('field_key') in table_catalog else None

                    def on_repeat_field_change(e, node=node):
                        node['field_key'] = e.value or ''
                        _refresh(tree=True, document=True)
                    ui.select(table_catalog, value=current_key, label='Campo (tipo Tabla) a repetir por fila').props('outlined dense').classes('w-80 mt-2') \
                        .on_value_change(on_repeat_field_change)
                ui.label('Arrastrá elementos acá adentro: se clonan una vez por cada fila real de ese campo. '
                         'Un Campo hijo con origen "Columna de la fila" saca su valor de esa fila.').classes('text-xs text-gray-500 mt-2')
                node['field_type'] = 'table'
                ui.label('Filas de ejemplo (simulan las repeticiones en la vista previa cuando no hay dato real -- '
                         'un Campo hijo con origen "Columna de la fila" lee su valor de la columna correspondiente):') \
                    .classes('text-xs text-gray-500 mt-2')
                _manual_example_editor(node, lambda: _refresh(document=True), key='element_data')
            elif node['kind'] == 'related':
                if applies_to.value != 'user_story':
                    ui.label('Solo disponible con "Aplica a: Historia de usuario".').classes('text-xs text-amber-700 mt-2')
                else:
                    ui.label('Arrastrá elementos acá adentro: se clonan una vez por cada Caso de prueba real asociado '
                             'a la Historia de usuario del registro de previsualización. Un Campo hijo con origen '
                             '"Dato del Caso de prueba relacionado" saca Título/Pasos/etc. de ese Caso de prueba, o '
                             'el estado/fecha de su última corrida real.').classes('text-xs text-gray-500 mt-2')
                    node['field_type'] = 'table'
                    ui.label('Casos de ejemplo (simulan los Casos de prueba relacionados en la vista previa cuando no '
                             'hay dato real -- usá como encabezado la MISMA "Clave del campo" que elegiste en los '
                             'Campos hijos con origen "Dato del Caso de prueba relacionado"):') \
                        .classes('text-xs text-gray-500 mt-2')
                    _manual_example_editor(node, lambda: _refresh(document=True), key='element_data')
            elif node['kind'] == 'field':
                input_templates = _loaded_input_templates()
                catalog = _field_catalog(applies_to.value, input_templates)
                template_only = _template_only_field_keys(input_templates)
                ancestor = _find_ancestor_repeatable(node['id'])
                ancestor_kind = ancestor['kind'] if ancestor else None
                if ancestor_kind:
                    origin_options = {'record': 'Campo del registro'}
                    if ancestor_kind == 'repeat':
                        origin_options['row'] = 'Columna de la fila (este Repetir filas)'
                    else:
                        origin_options['related'] = 'Dato del Caso de prueba relacionado'

                    def on_origin_change(e, node=node):
                        if e.value == 'row':
                            node['source'] = 'row'
                            node['column_index'] = node.get('column_index', 0)
                            node['field_key'] = ''
                            node['label'] = f"Columna {node['column_index'] + 1}"
                        elif e.value == 'related':
                            node['source'] = 'related'
                            node['field_key'] = ''
                            node['label'] = ''
                            node.pop('column_index', None)
                        else:
                            node['source'] = 'fixed'
                            node['field_key'] = ''
                            node['label'] = ''
                            node.pop('column_index', None)
                        _refresh(tree=True, inspector=True, document=True)
                    current_origin = node.get('source') if node.get('source') in ('row', 'related') else 'record'
                    ui.select(origin_options, value=current_origin, label='Origen') \
                        .props('outlined dense').classes('w-80 mt-2').on_value_change(on_origin_change)
                if node.get('source') == 'row':
                    column_options = {i: f'Columna {i + 1}' for i in range(10)}
                    current_index = node.get('column_index', 0)

                    def on_column_change(e, node=node):
                        node['column_index'] = e.value
                        node['label'] = f'Columna {e.value + 1}'
                        _refresh(tree=True, document=True)
                    ui.select(column_options, value=current_index, label='Columna (según el orden real de la tabla)').props('outlined dense').classes('w-72 mt-2') \
                        .on_value_change(on_column_change)
                elif node.get('source') == 'related':
                    related_catalog = _related_field_catalog()
                    current_key = node.get('field_key') if node.get('field_key') in related_catalog else None

                    def on_related_field_change(e, node=node, catalog=related_catalog):
                        node['field_key'] = e.value or ''
                        node['label'] = catalog.get(e.value, e.value or '')
                        _refresh(tree=True, document=True)
                    ui.select(related_catalog, value=current_key, label='Dato del Caso de prueba').props('outlined dense').classes('w-72 mt-2') \
                        .on_value_change(on_related_field_change)
                else:
                    def on_manual_toggle(e, node=node):
                        # field_type/element_data NO se tocan acá -- dejaron de ser exclusivos de 'manual'
                        # (ver el editor de "Valor de ejemplo" más abajo, siempre visible), así que alternar
                        # este checkbox ya no los borra ni los fuerza.
                        if e.value:
                            node['source'] = 'manual'
                            node['field_key'] = node.get('field_key') or ''
                        else:
                            node['source'] = 'fixed'
                            node['field_key'] = ''
                            node['label'] = ''
                        _refresh(tree=True, inspector=True, document=True)
                    ui.checkbox('Campo manual (sin Plantilla)', value=node.get('source') == 'manual') \
                        .classes('mt-2').on_value_change(on_manual_toggle)
                    if node.get('source') == 'manual':
                        ui.input('Clave del campo (field_key)', value=node.get('field_key', '')).props('outlined dense').classes('w-64 mt-2') \
                            .on_value_change(lambda e, node=node: (node.__setitem__('field_key', e.value), node.__setitem__('label', e.value), _refresh(tree=True, document=True)))
                    elif not catalog:
                        ui.label('No hay campos para elegir todavía: "Aplica a" no tiene campos fijos conocidos y no hay '
                                 'Plantillas de entrada asociadas (arriba) con campos propios.').classes('text-xs text-amber-700 mt-2')
                    else:
                        current_key = node.get('field_key') if node.get('field_key') in catalog else None

                        def on_field_change(e, node=node, catalog=catalog, template_only=template_only):
                            node['field_key'] = e.value or ''
                            node['source'] = 'template' if e.value in template_only else 'fixed'
                            node['label'] = catalog.get(e.value, e.value or '')
                            _refresh(tree=True, document=True)
                        ui.select(catalog, value=current_key, label='Campo').props('outlined dense').classes('w-72 mt-2') \
                            .on_value_change(on_field_change)
                # "Valor de ejemplo" (`elementData`) -- ya NO exclusivo de 'manual': cualquier 'field', sea
                # cual sea su origen, puede tener uno (útil para previsualizar una Plantilla de entrada/salida
                # que todavía no tiene conexión real o está vacía). Mismo patrón prioridad que ya existía:
                # dato real (a futuro, cuando exista el resolutor) -> elementData -> lorem ipsum.
                ui.select(CUSTOM_FIELD_TYPE_LABELS, value=node.get('field_type') or 'text', label='Tipo (del valor de ejemplo)') \
                    .props('outlined dense').classes('w-56 mt-3') \
                    .on_value_change(lambda e, node=node: (node.__setitem__('field_type', e.value), _refresh(inspector=True, document=True)))
                _manual_example_editor(node, lambda: _refresh(document=True), key='element_data')

        def _render(regions=('header', 'body', 'footer')):
            """The three regions by `representation.documents.render`, with the data photo of the chosen record."""
            record = _get_preview_record()
            payload = {r: [element_from_node(n) for n in d[r]] for r in regions}
            payload.update(target=applies_to.value, field_types=_field_types_for(_loaded_input_templates()),
                           snapshot=host().snapshot(record, applies_to.value, pid))
            return _invoke('representation.documents.render', payload, pid)

        @ui.refreshable
        def document_view():
            rendered = _render()
            if not (rendered['header'] or rendered['body'] or rendered['footer']):
                ui.label('Arrastrá elementos al árbol (riel de la derecha) para ver la vista previa acá.').classes('text-sm text-gray-400')
                return
            parts = []
            if rendered['header']:
                parts.append('<div style="padding-bottom:12px;border-bottom:1px dashed #d1d5db;margin-bottom:16px">'
                             + rendered['html']['header'] + '</div>')
            parts.append(rendered['html']['body'])
            if rendered['footer']:
                parts.append('<div style="padding-top:12px;border-top:1px dashed #d1d5db;margin-top:16px">'
                             + rendered['html']['footer'] + '</div>')
            ui.html(live_doc_html(''.join(parts), doc_typography()[0]), sanitize=False).classes('w-full')

        async def _export(fmt):
            record = _get_preview_record()
            payload = {r: [element_from_node(n) for n in d[r]] for r in ('header', 'body', 'footer')}
            payload.update(target=applies_to.value, field_types=_field_types_for(_loaded_input_templates()),
                           snapshot=host().snapshot(record, applies_to.value, pid), format=fmt,
                           title=name.value or 'Diseño')
            answer = _invoke('representation.documents.export', payload, pid)
            ui.download(base64.b64decode(answer['content_base64']), answer['filename'])
            ui.notify('Exportado', type='positive')

        def save():
            if kind.value == 'input':
                if applies_to.value not in SCHEMA_TYPE_OF:
                    raise ValueError('Una plantilla de entrada es de Historia de usuario o de Caso de prueba')
                _load_builtin_fields(pid)
                nodes = normalize_template_body(d['attrs'], applies_to.value)
                linked = d['linked_story_fields'] if applies_to.value == 'test_case' else None
                payload = {'name': name.value or '', 'description': description.value or '',
                           'fields': fields_from_nodes(nodes, applies_to.value),
                           'capture_layout': layout_from_nodes(nodes, linked)}
                if current:
                    answer = _invoke('representation.schemas.update', dict(payload, key=current['key']), pid)
                    if answer.get('new_version'):
                        lost = ', '.join(answer['removed'] + [r['key'] for r in answer['retyped']])
                        ui.notify(f'Versión {answer["field_schema"]["version"]}: los {answer["records_on_previous"]} '
                                  'registro(s) existentes conservan la anterior' + (f' (cambia: {lost})' if lost else ''),
                                  type='info', multi_line=True)
                    key = current['key']
                else:
                    key = _invoke('representation.schemas.create',
                                  dict(payload, artifact_type=SCHEMA_TYPE_OF[applies_to.value]), pid)['key']
                ui.notify('Plantilla guardada', type='positive')
                ui.navigate.to(f'{ROUTE}/edit?schema={key}')
                return
            regions = {r: ([element_from_node(n) for n in clean_layout_region(d[r])] if (r == 'body' or state[f'has_{r}']) else None)
                       for r in ('header', 'body', 'footer')}
            regions['body'] = regions['body'] or []
            payload = dict(regions, name=name.value or '', description=description.value or '',
                           target=TARGET_OF[applies_to.value], schema_refs=list(state['input_template_ids']))
            if current:
                key = _invoke('representation.documents.update', dict(payload, key=current['key']), pid)['key']
            else:
                key = _invoke('representation.documents.create', payload, pid)['key']
            ui.notify('Diseño guardado', type='positive')
            ui.navigate.to(f'{ROUTE}/edit?doc={key}')

        def render_export():
            ui.button('HTML', icon='download', on_click=guard(lambda: _export('html'))).props('outline dense color=primary').classes('w-full')
            ui.button('PDF', icon='picture_as_pdf', on_click=guard(lambda: _export('pdf'))).props('outline dense color=primary').classes('w-full')
            ui.button('Word', icon='description', on_click=guard(lambda: _export('docx'))).props('outline dense color=primary').classes('w-full')

        read_only = bool(current) and (current.get('is_builtin') or current.get('project_id') != pid)
        rail_actions = [] if read_only else [RailAction('save', 'Guardar cambios' if current else 'Crear diseño', guard(save), mark='layout-save')]
        if current and not current.get('is_builtin') and current.get('project_id') == pid:
            def remove():
                capability = 'representation.schemas.archive' if current['kind'] == 'input' else 'representation.documents.delete'
                _invoke(capability, {'key': current['key']}, pid)
                ui.notify('Listo', type='positive')
                ui.navigate.to(ROUTE)
            rail_actions.append(RailAction('delete', 'Eliminar diseño',
                                           lambda: confirm(f'¿Eliminar el diseño «{current["name"]}»? No se puede deshacer.', remove), color='negative', mark='layout-delete'))

        # Mismo bloque Nivel 1 (`workspace_layout`) que ya usan Historias de usuario/Casos de prueba -- acá con
        # DOS anclas de centro (Lienzo y Documento, los 2 paneles MAYORES del área de diseño): por defecto se
        # ven lado a lado (center_mode='split', ver get_pref de arriba), con un botón para alternar a pestañas
        # (verlos de a uno). El Lienzo solo tiene Encabezado/Cuerpo/Pie -- "Configuración" (homologado con
        # spec_templates.py), "Elementos" (la paleta para arrastrar) y "Propiedades" (el detalle del nodo
        # seleccionado) son las pestañas del riel lateral. `workspace_layout` renderiza TODOS los side_panels
        # en la misma pasada (Quasar oculta los inactivos con CSS, no es lazy) -- 'general' va primero para
        # que `name`/`kind`/`applies_to`/`description` (nonlocal, asignados recién quando render_general()
        # corre) ya existan para cuando el resto de los paneles y el Lienzo/Documento los lean.
        # center_footer (Propiedades fijo abajo del centro) se probó y se descartó: ese contenedor usa
        # overflow:hidden, así que una tabla con muchas filas lo recorta sin dejar forma de hacer scroll hasta
        # verlo -- una pestaña aparte, con su propio scroll interno, no tiene ese problema.
        with ui.element('div').classes('w-full').style('height: calc(100vh - 230px)'):
            workspace_handle['value'] = workspace_layout(
                side_panels=[Panel('general', 'Configuración', 'tune', render_general),
                            Panel('sections', 'Secciones y campos', 'account_tree', render_sections),
                            Panel('linked_story', 'Historias relacionadas', 'link', render_linked_story),
                            Panel('palette', 'Elementos', 'add_box', _palette), Panel('inspector', 'Propiedades', 'edit', _inspector_panel),
                            Panel('export', 'Exportar', 'download', render_export)],
                center_anchors=[Panel('tree', 'Lienzo', 'account_tree', _tree), Panel('document', 'Documento', 'description', document_view),
                               Panel('attrs_document', 'Vista previa (campos)', 'visibility', attrs_document_view,
                                    draggable=False, on_remove=_on_attrs_preview_removed)],
                prefix='report_designer', get_pref=get_pref, set_pref=set_pref,
                side_title='Configuración', side_icon='tune', rail_actions=rail_actions,
                fill_height=True,
            )
        workspace_handle['value'].add_to_center('document')


def _load(doc: str, schema: str, pid: str) -> dict | None:
    """The design being edited, in the Designer's editing format (v1 nodes), or None."""
    try:
        if schema:
            found = _invoke('representation.schemas.get', {'key': schema}, pid)['field_schema']
            applies_to = APPLIES_TO_OF_SCHEMA.get(found['artifact_type'], 'user_story')
            layout = found.get('capture_layout') or {}
            return {'id': found['id'], 'key': found['key'], 'name': found['name'], 'description': found['description'],
                    'kind': 'input', 'applies_to': applies_to, 'version': found['version'],
                    'is_builtin': found['is_builtin'], 'project_id': found['project_id'],
                    'header': [], 'body': [], 'footer': [], 'attrs': nodes_from_layout(layout),
                    'linked_story_fields': layout.get('linked_story_fields') or {}, 'input_template_ids': []}
        if doc:
            found = _invoke('representation.documents.get', {'key': doc}, pid)
            return {'id': found['id'], 'key': found['key'], 'name': found['name'], 'description': found['description'],
                    'kind': 'output', 'applies_to': APPLIES_TO_OF.get(found['target'], 'report'),
                    'version': found['version'], 'is_builtin': found['is_builtin'], 'project_id': found['project_id'],
                    'header': [node_from_element(e) for e in found['header'] or []],
                    'body': [node_from_element(e) for e in found['body'] or []],
                    'footer': [node_from_element(e) for e in found['footer'] or []],
                    'attrs': [], 'linked_story_fields': {}, 'input_template_ids': list(found['schema_refs'])}
    except ValueError:
        return None
    return None
