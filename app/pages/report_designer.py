"""Diseñador visual de reportes (Reportería, pieza NUEVA y separada de spec_templates.py, que no se toca):
contenedores en fila/columna (estilo Dreamweaver/Webflow — nunca x/y de píxeles) dentro de tres regiones
fijas Encabezado/Cuerpo/Pie. Fase 1: 'container'/'line'/'table' (literal). Fase 2: 'text'/'image' (fijos) y
'list'/'checklist'. Fase 3: 'field' (dinámico) y `table` en modo 'field' -- ver core.LAYOUT_NODE_KINDS.
Fase 4: 'repeat' (clona sus hijos una vez por fila real de un campo propio tipo Tabla, con más libertad
visual que una celda de tabla -- un 'field' hijo con source='row' saca su valor de esa fila) y `table` en
modo 'listing' (una fila por cada registro REAL del proyecto -- HU o Caso de prueba completos, no filas de
un campo de un solo registro -- para un reporte simple tipo "listado" de todas las Historias de usuario).
Fase 5: 'related' (clona sus hijos una vez por cada Caso de prueba REAL asociado a la Historia de usuario del
registro -- reusa core.story_coverage, ya usado por la Matriz de pruebas -- con un 'field' hijo con
source='related' que saca Título/Precondición/Pasos/Resultado esperado/Prioridad/Tipo del Caso de prueba, o
el estado/fecha de su última corrida real; solo tiene sentido con "Aplica a: Historia de usuario"). Fase 6
(por estrangulamiento, hacia unificar con spec_templates.py), incremento 1: un 'field' con source='template'
ya no SIEMPRE cae a texto plano -- si el campo propio elegido declara un tipo rico (Lista/Tabla/Imagen/
Adjunto, ver core.CUSTOM_FIELD_TYPES), se resuelve con report_tree.content_to_blocks (el mismo motor que ya
usa el reporte EXPORTADO de spec_templates.py), nunca un resolvedor propio nuevo. Incremento 2: un 'field'
(o una columna de Tabla en modo 'listing') puede tener source='manual' -- field_key tipeado a mano, Tipo
explícito y un valor de `example` propio, útil para adelantar el diseño de un reporte ANTES de que exista o
se asocie la Plantilla de entrada real; si más adelante una Plantilla real declara ese mismo field_key con
un valor compatible, el dato real gana solo sobre `example` (mismo orden de prioridad que 'template', ver
_node_to_block)."""
import json
import re
import tempfile
from pathlib import Path
from nicegui import ui, run
from .. import core, domain, domain_bootstrap as db_bootstrap, domain_render, report_doc as rd, report_render, report_tree, spec_report
from ..infrastructure import SqliteTemplateRepository
from .common import (frame, guard, confirm, empty_state, require_project, protected_page, custom_table_editor,
                     custom_list_editor, read_upload, remembered, doc_typography, live_doc_html, typography_button,
                     KNOWN_FIELD_LABELS, CUSTOM_SENTINEL, ICON_SEP as _ICON_SEP, GROUP_ICON_OPTIONS,
                     slugify_node_label as _slug, radio_options_editor as _radio_options_editor,
                     new_field_node as _new_field_node, new_group_node as _new_group_node)
from feid_quality.entrypoints.web.design_system.layouts import Panel, RailAction, workspace_layout

# "Aplica a" sale de las 7 Category reales (ver render_general) -- este dict ya NO decide sus opciones, pero
# sigue siendo la referencia legible de qué significa cada valor legacy, usado en comentarios/docstrings de
# este archivo.
# Tipo (Entrada/Salida/Mixta) -- PROPIO del Diseñador (ver core.REPORT_LAYOUT_KINDS), nunca el
# `spec_templates.KIND_LABELS` de 2 opciones que usa Plantillas (que no se toca).
TEMPLATE_KIND_LABELS = {'input': 'Entrada', 'output': 'Salida', 'mixed': 'Mixta'}
# Edit route por origen legacy (ver domain_bootstrap.split_legacy_ref) -- el detalle de cada uno sigue
# siendo su editor de siempre, sin cambios; acá solo se decide A CUÁL de los dos redirigir.
_LEGACY_EDIT_ROUTE = {'spec_templates': '/spec-templates/edit', 'report_layouts': '/report-designer/edit'}
# Las únicas 2 categorías con "plantilla por defecto" (ver core.set_default_template) -- mismo límite de hoy.
_CATEGORY_TO_DEFAULT_APPLIES_TO = {'category_user_story': 'user_story', 'category_test_case': 'test_case'}
WIDTH_OPTIONS = {12: 'Completo (12/12)', 6: 'Mitad (6/12)', 4: 'Tercio (4/12)', 3: 'Cuarto (3/12)'}
# Tabla del proyecto donde viven los registros reales para previsualizar un 'field' con su valor real (en vez
# de lorem ipsum) -- 'report' no tiene una tabla única (Suite/Caso/Evidencia/HU/TC/Matriz comparten el pool
# KNOWN_REPORT_FIELDS sin un resolvedor único), así que esa combinación siempre usa placeholders por ahora.
PREVIEW_TABLE_BY_APPLIES_TO = {'user_story': 'user_stories', 'test_case': 'test_case_specs'}
_LOREM = 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.'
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
    domain.ElementKind.LINE: 'Línea',
    domain.ElementKind.TABLE: 'Tabla',
    domain.ElementKind.TEXT: 'Texto',
    domain.ElementKind.IMAGE: 'Imagen',
    domain.ElementKind.LIST: 'Lista',
    domain.ElementKind.CHECKLIST: 'Checklist',
    domain.ElementKind.FIELD: 'Campo',
    domain.ElementKind.REPEAT: 'Repetir filas (campo Tabla)',
    domain.ElementKind.RELATED: 'Casos de prueba de la HU',
}
# Generada a partir de `domain.ElementKind` (el catálogo real), no una lista paralela a mano -- un `kind`
# nuevo en el dominio que no tenga su entrada en `_KIND_PALETTE_LABEL` falla acá mismo (KeyError), en vez de
# quedar silenciosamente ausente de la paleta.
PALETTE_ITEMS = [
    ('container-row', 'Contenedor (fila)', 'view_column'),
    ('container-column', 'Contenedor (columna)', 'view_agenda'),
] + [
    (kind.value.lower(), _KIND_PALETTE_LABEL[kind], _NODE_ICON[kind.value.lower()])
    for kind in domain.ElementKind if kind != domain.ElementKind.CONTAINER
]
_REGIONS = (('header', 'Encabezado'), ('body', 'Cuerpo'), ('footer', 'Pie de página'))


def _new_node(new_kind):
    if new_kind == 'container-row':
        return {'id': core.uid(), 'kind': 'container', 'direction': 'row', 'col_span': 12, 'gap': 16, 'background': None, 'border': False, 'children': []}
    if new_kind == 'container-column':
        return {'id': core.uid(), 'kind': 'container', 'direction': 'column', 'col_span': 12, 'gap': 16, 'background': None, 'border': False, 'children': []}
    if new_kind == 'line':
        return {'id': core.uid(), 'kind': 'line', 'col_span': 12, 'orientation': 'horizontal', 'thickness': 1, 'color': '#d1d5db'}
    if new_kind == 'table':
        return {'id': core.uid(), 'kind': 'table', 'col_span': 12, 'mode': 'literal', 'headers': ['Columna 1', 'Columna 2'], 'rows': []}
    if new_kind == 'text':
        return {'id': core.uid(), 'kind': 'text', 'col_span': 12, 'value': 'Texto', 'heading': False, 'level': 2}
    if new_kind == 'image':
        return {'id': core.uid(), 'kind': 'image', 'col_span': 12, 'file': None, 'label': 'Imagen'}
    if new_kind == 'list':
        return {'id': core.uid(), 'kind': 'list', 'col_span': 12, 'items': ['Elemento 1'], 'ordered': False}
    if new_kind == 'checklist':
        return {'id': core.uid(), 'kind': 'checklist', 'col_span': 12, 'items': [{'label': 'Opción 1', 'checked': False}]}
    if new_kind == 'repeat':
        return {'id': core.uid(), 'kind': 'repeat', 'col_span': 12, 'field_key': '', 'children': []}
    if new_kind == 'related':
        return {'id': core.uid(), 'kind': 'related', 'col_span': 12, 'children': []}
    return {'id': core.uid(), 'kind': 'field', 'col_span': 12, 'source': 'fixed', 'field_key': '', 'label': ''}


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


# --- Puente con el backend nuevo (Template/Region/Element -- ver docs/design/plantillas-dominio.md) --------
# El árbol que edita esta pantalla sigue siendo el mismo dict legacy de siempre (paleta/drag&drop/panel de
# propiedades, sin cambios) -- lo que pasa a persistirse de verdad en el backend nuevo es el CONTENIDO, vía
# los adaptadores de domain_bootstrap.py (compartidos con la migración de `sync_legacy_templates()`), sin
# pérdida (`Element.attributes` es un dict plano, igual que el nodo legacy menos 'id'/'kind'/'children').
# `report_layouts` (core.py) sigue siendo la tabla que leen reports.py y el resto de la app -- este sync es
# adicional, no un reemplazo, hasta que se migre también ese consumidor.
def _sync_layout_to_domain(layout_row, header, body, footer):
    """Persiste el mismo contenido recién guardado en `report_layouts` también como Template/Region/Element
    -- mismo esquema de id que ya usa domain_bootstrap (`report_layouts:<id>`), para que quede disponible para
    quien consuma el backend nuevo (hoy: esta misma pantalla, al releer; no reemplaza `report_layouts`)."""
    tid = f"report_layouts:{layout_row['id']}"
    category_repo = db_bootstrap.ensure_builtin_categories()
    category = category_repo.get_by_code(db_bootstrap.LEGACY_APPLIES_TO_TO_CATEGORY.get(layout_row['applies_to'], 'category_report'))
    template_repo = SqliteTemplateRepository(category_repo)
    existing = template_repo.get(tid)   # reusar los ids de Region que ya existían -- ver domain_bootstrap._reuse_id
    template_repo.save(domain.Template(
        id=tid, name=layout_row['name'], description=layout_row.get('description') or None, entity_type=tid,
        type=domain.TemplateType.OUTPUT, category=category, status=domain.TemplateStatus.ACTIVE,
        project_id=layout_row.get('project_id'), is_builtin=False, cloned_from=None,
        header=db_bootstrap._optional_region(header, existing.header if existing else None, tid, domain.RegionName.HEADER),
        body=db_bootstrap._body_region(body, existing.body if existing else None, tid),
        footer=db_bootstrap._optional_region(footer, existing.footer if existing else None, tid, domain.RegionName.FOOTER),
    ))


def _load_layout_content(layout_row):
    """Header/body/footer para editar -- del backend nuevo si ya está sincronizado (prueba real de que lo
    maneja), si no (no debería pasar ya que `sync_legacy_templates()` migra TODO `report_layouts` en cada
    carga del listado, pero por las dudas) de `report_layouts` directo, sincronizando de paso."""
    tid = f"report_layouts:{layout_row['id']}"
    template = SqliteTemplateRepository(db_bootstrap.ensure_builtin_categories()).get(tid)
    if template is not None:
        return (db_bootstrap.legacy_nodes_from_region(template.header), db_bootstrap.legacy_nodes_from_region(template.body),
               db_bootstrap.legacy_nodes_from_region(template.footer))
    header = list(layout_row.get('header') or [])
    body = list(layout_row.get('body') or [])
    footer = list(layout_row.get('footer') or [])
    _sync_layout_to_domain(layout_row, header, body, footer)
    return header, body, footer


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
        for node in core.iter_template_fields(input_template.get('body')):
            if node.get('field_type'):
                options.setdefault(node['field_key'], node.get('label') or node['field_key'])
    return options


def _field_types_for(input_template_ids):
    """field_key -> field_type de las Plantillas de entrada asociadas al diseño (o {} sin ninguna elegida) --
    para que un 'field' con source='template' sepa si resolver como texto plano o con
    report_tree.content_to_blocks (ver _node_to_block). Mismo criterio "la primera de la lista gana" que
    _field_catalog ante un field_key repetido."""
    field_types = {}
    for input_template_id in (input_template_ids or []):
        template = core.get('spec_templates', input_template_id)
        if template:
            for key, field_type in core.custom_field_type_catalog(template.get('body')).items():
                field_types.setdefault(key, field_type)
    return field_types


def _template_only_field_keys(input_templates):
    return {n['field_key'] for input_template in (input_templates or [])
           for n in core.iter_template_fields(input_template.get('body')) if n.get('field_type')}


def _table_field_catalog(input_templates):
    """Campos propios TIPO TABLA de las Plantillas de entrada asociadas -- sin ninguna asociada, o sin
    ninguno de ese tipo, no hay nada para elegir (una Tabla en modo 'campo' sin field_key se descarta al
    guardar, ver core._clean_layout_node). Mismo criterio "la primera de la lista gana" que _field_catalog."""
    table_fields = {}
    for input_template in (input_templates or []):
        for n in core.iter_template_fields(input_template.get('body')):
            if n.get('field_type') == 'table':
                table_fields.setdefault(n['field_key'], n.get('label') or n['field_key'])
    return table_fields


def _resolve_field_value(field_key, source, record, row=None, column_index=None):
    """Valor real de un 'field'. Con `source='row'` no se mira `record` en absoluto: se resuelve contra la
    fila actual que un 'repeat' ancestro está clonando (`row`, una lista de celdas) usando `column_index` --
    None si no hay fila (fuera de un 'repeat', o sin datos reales todavía) o la fila tiene menos columnas que
    `column_index` (cae al lorem ipsum, mismo criterio que cualquier otro 'field' sin dato). Con
    'fixed'/'template', None si no hay registro, el campo está vacío, o tiene una forma compleja (lista/
    tabla/adjunto) que esta fase no intenta mostrar como texto plano (cae al lorem ipsum también)."""
    if source == 'row':
        if row is None or column_index is None or column_index >= len(row):
            return None
        value = row[column_index]
        return str(value) if value not in (None, '') else None
    if record is None or not field_key:
        return None
    value = (record.get('custom_fields') or {}).get(field_key) if source == 'template' else record.get(field_key)
    if isinstance(value, (list, dict)) or value in (None, ''):
        return None
    return str(value)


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


def _resolve_table_field_value(field_key, record):
    if record is None or not field_key:
        return None
    value = (record.get('custom_fields') or {}).get(field_key)
    if isinstance(value, dict) and isinstance(value.get('headers'), list) and value['headers']:
        return value
    return None


def _file_url(file_ref):
    return f'/evidence/{file_ref["id"]}/{file_ref["id"]}-{file_ref["filename"]}'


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


def layout_to_blocks(nodes, record=None, row=None, applies_to=None, project_id=None, related=None, field_types=None):
    """Punto de entrada: empaqueta HERMANOS en filas de 12 columnas (core.pack_grid_rows -- el mismo motor que
    ya usan report_tree.py y el editor de Plantillas) antes de convertir a bloques, así el ancho (col_span) de
    un elemento SUELTO (sin envolverlo a mano en un Contenedor fila) ya alcanza para que quede en línea con
    sus vecinos -- "poder colocar elementos en línea" sin que haga falta un contenedor explícito para eso.
    `record`: la Historia/Caso de prueba elegida para previsualizar (o None) -- ver _resolve_field_value.
    `row`: la fila actual que un 'repeat' ancestro está clonando (o None fuera de uno) -- se enhebra sin
    tocarla hasta un 'field' hijo con source='row'. `applies_to`/`project_id`: el tipo y proyecto del DISEÑO
    (no del registro de previsualización) -- solo los usa una `table` en modo 'listing' (ver
    _listing_table_block), que es siempre del proyecto completo, independiente de cualquier registro elegido.
    `related`: el Caso de prueba actual que un 'related' ancestro está clonando (`{'spec','last_run',
    'automated'}`, un row de core.story_coverage) -- se enhebra sin tocarla hasta un 'field' hijo con
    source='related', igual criterio que `row`. `field_types`: field_key -> field_type de la Plantilla de
    entrada asociada al diseño (core.custom_field_type_catalog, calculado UNA vez por el caller) -- lo usa un
    'field' con source='template' para saber si resolver como texto plano o con report_tree.content_to_blocks
    (Lista/Tabla/Imagen/Adjunto)."""
    blocks = []
    for row_nodes in core.pack_grid_rows(nodes or []):
        if len(row_nodes) == 1:
            blocks.append(_node_to_block(row_nodes[0], record, row, applies_to, project_id, related, field_types))
        else:
            cells = [{'span': core.node_col_span(n), 'children': [_node_to_block(n, record, row, applies_to, project_id, related, field_types)]} for n in row_nodes]
            blocks.append(rd.row(cells))
    return blocks


def _resolve_listing_cell(col, record):
    """Valor de UNA celda de una Tabla-listado. Una columna 'manual' (Fase 6, incremento 2) puede declarar
    cualquiera de los 8 Tipos -- pero una celda de tabla es siempre texto plano, así que un valor de forma
    rica (Lista/Tabla/Imagen/Adjunto) se vuelca como JSON en vez de intentar mostrar su forma real (que acá
    no cabe) -- trade-off explícito, aceptado para no restringir qué Tipo puede usarse en una columna."""
    if col.get('source') == 'manual':
        field_type = col.get('field_type') or 'text'
        raw_value = (record.get('custom_fields') or {}).get(col['field_key']) if record else None
        value = report_tree.validate_custom_value(raw_value, field_type)
        if value is None:
            value = col.get('example')
        if value is None:
            return None
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return _resolve_field_value(col['field_key'], col['source'], record)


def _listing_table_block(node, applies_to, project_id):
    """Tabla 'listing': una fila por cada registro REAL del proyecto (todas las Historias de usuario o Casos
    de prueba, según `applies_to` del DISEÑO) -- a diferencia de 'field' (los datos de UN registro elegido),
    acá siempre son los datos reales del proyecto completo, nunca un placeholder/lorem ipsum (no hay "sin
    dato" posible: si el proyecto no tiene registros, la tabla sale con encabezados y sin filas, igual que
    cualquier listado vacío)."""
    columns = node.get('columns') or []
    labels = [c['label'] for c in columns] or ['Columna']
    table = PREVIEW_TABLE_BY_APPLIES_TO.get(applies_to)
    if not table or not project_id:
        return rd.table(labels, [])
    records = core.list_project_items(table, project_id)
    rows = [[_resolve_listing_cell(c, record) or '—' for c in columns] for record in records]
    return rd.table(labels, rows)


def _node_to_block(node, record=None, row=None, applies_to=None, project_id=None, related=None, field_types=None):
    """Traduce UN nodo a su bloque de report_doc.py -- casi no hace falta un renderer nuevo, un contenedor
    fila/columna ES `rd.row`/`rd.group` (ver el plan de la sesión)."""
    kind = node.get('kind')
    if kind == 'container':
        children = node.get('children') or []
        if node.get('direction') == 'row':
            # Fila EXPLÍCITA (pedida a propósito, no por empaquetado automático): todos los hijos van en una
            # sola fila con el ancho que cada uno declare, sin re-empaquetar -- a diferencia de 'column', que
            # sí vuelve a pasar por layout_to_blocks (empaquetado automático también puertas adentro).
            cells = [{'span': c.get('col_span', 12), 'children': [_node_to_block(c, record, row, applies_to, project_id, related, field_types)]} for c in children]
            return rd.row(cells, background=node.get('background'), border=bool(node.get('border')), gap=node.get('gap', 16))
        return rd.group(layout_to_blocks(children, record, row, applies_to, project_id, related, field_types), background=node.get('background'), border=bool(node.get('border')))
    if kind == 'line':
        return rd.divider(node.get('orientation', 'horizontal'), node.get('thickness', 1), node.get('color', '#d1d5db'))
    if kind == 'table':
        if node.get('mode') == 'field':
            table_value = _resolve_table_field_value(node.get('field_key'), record)
            if table_value:
                return rd.table(table_value['headers'], table_value.get('rows') or [])
            label = node.get('label') or node.get('field_key') or 'Tabla'
            return rd.table([label, label], [])
        if node.get('mode') == 'listing':
            return _listing_table_block(node, applies_to, project_id)
        return rd.table(node.get('headers') or [], node.get('rows') or [])
    if kind == 'text':
        value = node.get('value') or ''
        return rd.heading(value, node.get('level', 2)) if node.get('heading') else rd.text(value)
    if kind == 'image':
        file_ref = node.get('file')
        if file_ref:
            return rd.file(_file_url(file_ref), node.get('label') or file_ref['filename'], image=True,
                           path=str(core.ARTIFACTS / f'{file_ref["id"]}-{file_ref["filename"]}'))
        return rd.text(f'[{node.get("label") or "Imagen"} -- sin subir]')
    if kind == 'list':
        return rd.bullet_list(node.get('items') or [], ordered=bool(node.get('ordered')))
    if kind == 'checklist':
        return rd.checks([{'label': i['label'], 'ok': bool(i.get('checked'))} for i in (node.get('items') or [])])
    if kind == 'repeat':
        # Clona `children` una vez por fila REAL del campo tipo Tabla elegido -- sin registro, o sin filas
        # todavía, una sola pasada de los hijos con row=None (cada 'field' hijo source='row' cae a su lorem
        # ipsum, igual que cualquier 'field' sin dato: nunca una sección vacía/oculta, ver el plan).
        children = node.get('children') or []
        table_value = _resolve_table_field_value(node.get('field_key'), record)
        rows = table_value.get('rows') if table_value else None
        if not rows:
            return rd.group(layout_to_blocks(children, record, row, applies_to, project_id, related, field_types))
        cloned = []
        for i, row_cells in enumerate(rows):
            if i:
                cloned.append(rd.divider('horizontal', 1, '#e5e7eb'))
            cloned += layout_to_blocks(children, record, row_cells, applies_to, project_id, related, field_types)
        return rd.group(cloned)
    if kind == 'related':
        # Clona `children` una vez por cada Caso de prueba REAL asociado a la Historia de usuario del
        # registro -- reusa core.story_coverage (el mismo que ya usa la Matriz de pruebas), nunca un
        # resolvedor propio. Solo tiene sentido con applies_to=='user_story'; sin eso, o sin registro
        # elegido, una sola pasada placeholder (related=None, cada 'field' hijo cae a su lorem ipsum).
        children = node.get('children') or []
        rows = core.story_coverage(record['id'])['rows'] if (applies_to == 'user_story' and record) else None
        if not rows:
            return rd.group(layout_to_blocks(children, record, row, applies_to, project_id, None, field_types))
        cloned = []
        for i, rel in enumerate(rows):
            if i:
                cloned.append(rd.divider('horizontal', 1, '#e5e7eb'))
            cloned += layout_to_blocks(children, record, row, applies_to, project_id, rel, field_types)
        return rd.group(cloned)
    if kind == 'field' and node.get('source') == 'related':
        field_key = node.get('field_key')
        if field_key == 'steps':
            steps = (related or {}).get('spec', {}).get('steps') or []
            if steps:
                return rd.bullet_list([f'{s.get("action", "")} → {s.get("expected", "")}' for s in steps], ordered=True)
            return rd.text(_LOREM)
        value = _resolve_related_value(field_key, related)
        return rd.text(value if value is not None else _LOREM)
    if kind == 'field' and node.get('source') == 'manual':
        # Campo manual (Fase 6, incremento 2): field_key tipeado a mano, sin Plantilla asociada (o la
        # Plantilla asociada no declara este field_key todavía). Dato real primero (si existe y matchea el
        # Tipo declarado acá), después el `example` que cargó quien diseñó el reporte, recién al final lorem
        # ipsum -- así, el día que una Plantilla real declare este mismo field_key con un valor compatible,
        # el dato real empieza a ganar solo, sin tocar este nodo.
        field_type = node.get('field_type') or 'text'
        raw_value = (record.get('custom_fields') or {}).get(node['field_key']) if record else None
        valid_value = report_tree.validate_custom_value(raw_value, field_type)
        if valid_value is None:
            valid_value = node.get('example')
        if valid_value is not None:
            return rd.group(report_tree.content_to_blocks(valid_value, field_type))
        return rd.text(_LOREM)
    if kind == 'field' and node.get('source') == 'template':
        field_type = (field_types or {}).get(node.get('field_key'))
        if field_type and field_type not in ('text', 'textarea'):
            # Campo propio de tipo rico (Lista/Tabla/Imagen/Adjunto): se resuelve con el mismo motor que ya
            # usa el reporte EXPORTADO de Plantillas (report_tree.py), nunca un resolvedor propio nuevo --
            # lorem ipsum (como cualquier otro 'field') si no hay registro, o el valor no matchea su tipo.
            raw_value = (record.get('custom_fields') or {}).get(node['field_key']) if record else None
            valid_value = report_tree.validate_custom_value(raw_value, field_type)
            if valid_value is not None:
                return rd.group(report_tree.content_to_blocks(valid_value, field_type))
            return rd.text(_LOREM)
    # 'field': dato real si hay registro elegido y el campo tiene valor; lorem ipsum como respaldo -- nunca
    # una sección vacía/oculta por falta de dato (ese era justo el problema del editor viejo, ver el plan).
    value = _resolve_field_value(node.get('field_key'), node.get('source'), record, row, node.get('column_index'))
    return rd.text(value if value is not None else _LOREM)


def _stem(text_value):
    return re.sub(r'[\\/:*?"<>|]+', '_', text_value or 'diseno').replace(' ', '_')


@protected_page('/report-designer')
def report_designer_list():
    with frame('Diseños de plantilla', '/report-designer', doc_style=True):
        if not require_project():
            return
        pid = core.get_active_project_id()
        ui.label('Biblioteca global (compartida entre proyectos) y las propias de este proyecto -- sobre la '
                 'misma estructura de Categoría/Plantilla que Plantillas, fusionando acá además los diseños '
                 'visuales (Dreamweaver/Webflow) de este Diseñador.').classes('text-sm text-gray-500')
        ui.button('Nuevo diseño', icon='add', on_click=lambda: ui.navigate.to('/report-designer/edit')).props('color=primary')

        templates, categories_by_code = db_bootstrap.list_merged_templates()
        global_templates = sorted([t for t in templates if t.project_id is None], key=lambda t: t.name)
        local_templates = sorted([t for t in templates if t.project_id == pid], key=lambda t: t.name)

        def goto(t):
            table, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
            ui.navigate.to(f'{_LEGACY_EDIT_ROUTE[table]}?id={legacy_id}')

        def template_row(t, badge_label, badge_color, actions=()):
            # Mismo patrón que spec_templates.py::template_row -- `actions`: lista de dicts {name, icon,
            # tooltip, color, on_click, disabled}, siempre el mismo ui.button (con o sin handler/disable) para
            # que el tamaño no cambie entre filas.
            with ui.row().classes('items-center gap-2 w-full no-wrap cursor-pointer hover:bg-gray-50') \
                    .on('click', lambda _, t=t: goto(t)):
                ui.badge(badge_label, color=badge_color)
                ui.label(t.name).classes('text-sm font-medium')
                _, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
                n = core.count_template_usage(legacy_id)
                ui.label(f'— {n}').classes('text-xs text-gray-400').tooltip('Historias/Casos de prueba que la tienen asignada')
                ui.space()
                for a in actions:
                    ui.button(icon=a['icon'], on_click=(lambda _, t=t, fn=a['on_click']: fn(t)) if a.get('on_click') else None) \
                        .props(f'flat dense round color={a["color"]}' + (' disable' if a.get('disabled') else '')) \
                        .tooltip(a['tooltip']).on('click.stop', lambda: None).mark(f'report-designer-row-{a["name"]}-{t.id}')

        def do_adopt(t):
            _, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
            core.adopt_template(legacy_id, pid)
            ui.notify(f'«{t.name}» adoptada a este proyecto', type='positive')
            ui.navigate.reload()

        def do_promote(t):
            _, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
            core.promote_template(legacy_id)
            ui.notify(f'Copia de «{t.name}» publicada en la biblioteca global', type='positive')
            ui.navigate.reload()

        def do_set_default(t):
            _, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
            applies_to = _CATEGORY_TO_DEFAULT_APPLIES_TO[t.category.code]
            core.set_default_template(pid, applies_to, legacy_id)
            ui.notify(f'«{t.name}» es ahora la plantilla por defecto', type='positive')
            ui.navigate.reload()

        def do_remove(t, inherited):
            table, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)

            def remove():
                core.delete_spec_template(legacy_id) if table == 'spec_templates' else core.delete_report_layout(legacy_id)
                ui.notify('Plantilla desvinculada de este proyecto' if inherited else 'Eliminada', type='positive')
                ui.navigate.reload()
            message = (f'¿Desvincular «{t.name}» de este proyecto? No se borra ningún contenido -- sigue '
                      f'disponible en la Biblioteca global, la podés volver a adoptar cuando quieras.' if inherited
                      else f'¿Eliminar «{t.name}»? No se puede deshacer.')
            confirm(message, remove, confirm_label='Desvincular' if inherited else 'Eliminar')

        def tabbed_templates(templates, row_actions, storage_key):
            tab_key, set_tab_key = remembered(storage_key, default=db_bootstrap.CATEGORY_ORDER[0])
            with ui.tabs(value=tab_key, on_change=lambda e: set_tab_key(e.value)).props('dense no-caps').classes('w-full') as tabs:
                for cat_id in db_bootstrap.CATEGORY_ORDER:
                    label = categories_by_code[cat_id].name
                    ui.tab(cat_id, label=f'{label} ({sum(1 for t in templates if t.category.code == cat_id)})')
            with ui.tab_panels(tabs, value=tab_key).classes('w-full'):
                for cat_id in db_bootstrap.CATEGORY_ORDER:
                    with ui.tab_panel(cat_id).classes('p-0'):
                        rows = [t for t in templates if t.category.code == cat_id]
                        if not rows:
                            empty_state('Nada acá todavía.')
                        for t in rows:
                            template_row(t, *row_actions(t))

        with ui.card().classes('w-full'):
            ui.label(f'Disponibles en este proyecto ({len(local_templates)})').classes('font-semibold')

            def local_row(t):
                table, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
                if table == 'report_layouts':
                    n = core.count_template_usage(legacy_id)
                    actions = [{'name': 'remove', 'icon': 'delete', 'tooltip': 'Eliminar', 'color': 'negative',
                               'on_click': lambda t: do_remove(t, False)}]
                    return ('Propia', 'grey-7', actions)
                inherited = bool(t.cloned_from)
                actions = []
                if not inherited:   # promover solo tiene sentido para una plantilla de verdad propia
                    actions.append({'name': 'promote', 'icon': 'publish', 'tooltip': 'Promover a la biblioteca global', 'color': 'primary', 'on_click': do_promote})
                if t.category.code in _CATEGORY_TO_DEFAULT_APPLIES_TO:
                    applies_to = _CATEGORY_TO_DEFAULT_APPLIES_TO[t.category.code]
                    if core.get_default_template_id(pid, applies_to) == legacy_id:
                        actions.append({'name': 'default', 'icon': 'star', 'tooltip': 'Es la plantilla por defecto', 'color': 'amber-8'})
                    else:
                        actions.append({'name': 'default', 'icon': 'star_outline', 'tooltip': 'Establecer como plantilla por defecto', 'color': 'grey-7', 'on_click': do_set_default})
                n = core.count_template_usage(legacy_id)
                remove_tooltip = ('Desvincular de este proyecto' if inherited else 'Eliminar') if n == 0 else \
                    (f'No se puede {"desvincular" if inherited else "eliminar"}: {n} Historia(s)/Caso(s) de prueba la tienen asignada -- '
                     f'no es posible mientras esté en uso, para esta versión.')
                actions.append({'name': 'remove', 'icon': 'link_off' if inherited else 'delete', 'tooltip': remove_tooltip, 'color': 'negative',
                               'on_click': (lambda t, inherited=inherited: do_remove(t, inherited)) if n == 0 else None, 'disabled': n > 0})
                return ('Heredada' if inherited else 'Propia', 'blue-grey-6' if inherited else 'grey-7', actions)
            tabbed_templates(local_templates, local_row, 'report_designer_tab')

        with ui.card().classes('w-full'):
            ui.label('Biblioteca global').classes('font-semibold')

            def global_row(t):
                return ('Del sistema' if t.is_builtin else 'Global', 'primary',
                       [{'name': 'adopt', 'icon': 'get_app', 'tooltip': 'Adoptar a este proyecto', 'color': 'primary', 'on_click': do_adopt}])
            tabbed_templates(global_templates, global_row, 'report_designer_tab')


@protected_page('/report-designer/edit')
def report_designer_edit(id: str = ''):
    title_text = 'Diseño de plantilla' if id else 'Nuevo diseño de plantilla'
    with frame(title_text, '/report-designer', full_width=True, doc_style=True):
        if not require_project():
            return
        pid = core.get_active_project_id()
        current = core.get('report_layouts', id) if id else None
        if id and current is None:
            with ui.column().classes('w-full p-4 gap-2'):
                ui.link('← Volver a Diseños de plantilla', '/report-designer').classes('text-sm')
                ui.label('Este diseño ya no existe.').classes('text-amber-700')
            return

        if current:
            header, body, footer = _load_layout_content(current)
        else:
            header, body, footer = [], [], []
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
        state = {'input_template_ids': list((current or {}).get('input_template_ids')
                                            or ([current['input_template_id']] if (current or {}).get('input_template_id') else [])),
                'preview_record_id': None, 'has_header': bool(header), 'has_footer': bool(footer)}
        template_repo = SqliteTemplateRepository(db_bootstrap.ensure_builtin_categories())
        tid = f"report_layouts:{current['id']}" if current else None
        # `version` (Entity.version, ver app/domain/entity.py): hoy es solo lectura -- nada todavía lo
        # incrementa en cada guardado (ver docs/design/plantillas-dominio.md); se muestra tal cual existe en
        # el Template ya sincronizado, nunca se calcula acá.
        synced_template = template_repo.get(tid) if tid else None
        version = synced_template.version if synced_template else 1
        # "Secciones y campos"/"Historias relacionadas" (ver render_sections/render_linked_story más abajo):
        # MISMO árbol/comportamiento que spec_templates.py hoy (nodo legacy 'field'/'group' con label/
        # field_key/field_type/width/as_tab/icon), editado acá igual que `d['body']` de ese archivo -- lo
        # único que cambia es dónde aterriza al guardar: Template.list_attributes/list_external_attributes
        # (dominio nuevo, DATOS) en vez de spec_templates.body (legacy) -- nunca Template.body/header/footer
        # (eso es presentación, de un diseño de SALIDA, un concepto distinto). `d['attrs']` usa
        # db_bootstrap.legacy_nodes_from_attributes (adaptador sin pérdida, mismo patrón que
        # legacy_nodes_from_region) para poder reusar el editor de spec_templates.py sin cambiarle una línea.
        d['attrs'] = db_bootstrap.legacy_nodes_from_attributes(synced_template.list_attributes if synced_template else [])
        # E5.2: the fields of a story input template live in its schema (representation); read them from there.
        if current and current.get('kind') == 'input' and current.get('applies_to') == 'user_story':
            from_schema = core.designer_story_schema_nodes(current['id'])
            if from_schema is not None:
                d['attrs'] = from_schema
        # linked_story_fields: {parent_spec_template_id: [field_key, ...]} -- mismo formato en memoria que
        # spec_templates.py, reconstruido de Template.list_external_attributes (cada ExternalAttribute ya
        # guarda sus Attribute reales, field_key incluido).
        d['linked_story_fields'] = {ext.template_id: [a.field_key for a in ext.attributes]
                                    for ext in (synced_template.list_external_attributes if synced_template else [])}

        def _visible_templates_by_category(category_code, types=(domain.TemplateType.INPUT, domain.TemplateType.MIXED)):
            """Templates (dominio nuevo) visibles para este proyecto de una Category/Tipo dados -- mismo
            criterio de visibilidad (propia del proyecto, o global sin adoptar) que ya usaba _input_template_row
            sobre `spec_templates:*`, generalizado acá para servir también a render_linked_story (que mira
            CUALQUIER Template con list_attributes propios, venga de spec_templates o de este Diseñador)."""
            db_bootstrap.sync_legacy_templates()
            candidates = [t for t in template_repo.list() if t.type in types and t.category.code == category_code]
            adopted_from = {t.cloned_from for t in candidates if t.project_id == pid and t.cloned_from}
            return [t for t in candidates if t.project_id == pid or (t.project_id is None and t.id not in adopted_from)]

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
            category_code = db_bootstrap.LEGACY_APPLIES_TO_TO_CATEGORY.get(applies_to.value, 'category_report')
            visible = [t for t in _visible_templates_by_category(category_code) if t.entity_type.startswith('spec_templates:')]
            options = {}
            for t in visible:
                _, legacy_id = db_bootstrap.split_legacy_ref(t.entity_type)
                options[legacy_id] = t.name
            current_ids = [i for i in state['input_template_ids'] if i in options]

            def on_change(e):
                state['input_template_ids'] = list(e.value or [])
                _refresh(tree=True, inspector=True, document=True)
            ui.select(options, multiple=True, clearable=True, value=current_ids,
                     label='Plantillas de entrada asociadas (amplían el catálogo de Campo con sus campos propios)') \
                .props('outlined dense use-chips').classes('w-full').mark('layout-input-template').on_value_change(on_change)

        @ui.refreshable
        def _preview_record_row():
            table = PREVIEW_TABLE_BY_APPLIES_TO.get(applies_to.value)
            if not table:
                ui.label('Vista previa con dato real: no disponible para "Aplica a: Reporte" en esta fase -- '
                         'elegí Historia de usuario o Caso de prueba.').classes('text-xs text-gray-400')
                return
            records = core.list_project_items(table, pid)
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
                # "Aplica a" sale de las 7 Category REALES del sistema (ver domain_bootstrap.CATEGORY_SEEDS),
                # no de un dict suelto -- cada una guarda su propio valor legacy vía CATEGORY_CODE_TO_APPLIES_TO
                # (la inversa de LEGACY_APPLIES_TO_TO_CATEGORY, que ya usa sync_legacy_templates()).
                categories = db_bootstrap.ensure_builtin_categories().list()
                applies_to_options = {db_bootstrap.CATEGORY_CODE_TO_APPLIES_TO[c.code]: c.name
                                      for c in categories if c.code in db_bootstrap.CATEGORY_CODE_TO_APPLIES_TO}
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
                known = core.KNOWN_FIELDS_BY_APPLIES_TO.get(applies_to.value, ())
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
                                    ui.select(core.CUSTOM_FIELD_TYPE_LABELS, value=node.get('field_type') or 'text', label='Tipo') \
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
                    ui.select(WIDTH_OPTIONS, value=core.node_col_span(node), label='Ancho').props('outlined dense').classes('w-36') \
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
                        else f'Campo propio ({core.CUSTOM_FIELD_TYPE_LABELS.get(node.get("field_type"), node.get("field_type"))})'
                    ui.label(f'Campo: {bound} — para cambiarlo, usá la Vista de lista').classes('text-xs text-gray-400')

            def _attrs_sibling_lists():
                def _siblings_in(nodes):
                    yield nodes
                    for n in nodes:
                        if n.get('kind') == 'group':
                            yield from _siblings_in(n.get('children') or [])
                yield from _siblings_in(d['attrs'])

            def _attrs_card(node, siblings, index):
                span = core.node_col_span(node)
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
                parents = core.visible_templates('input', 'user_story', pid)
                if not parents:
                    empty_state('Este proyecto no tiene plantillas de Historia de usuario todavía.')
                    return
                for parent in parents:
                    fields = list(core.iter_template_fields(parent.get('body')))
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
            html_text = spec_report.render_spec_html(spec_report.build_template_preview(draft))
            filename = f'{current["id"]}-attrs-preview.html'
            (core.ARTIFACTS / filename).write_text(html_text, encoding='utf-8')
            ui.html(f'<iframe style="width:100%;height:100%;min-height:70vh;border:none" '
                   f'src="/evidence/{current["id"]}/{filename}?v={attrs_preview_state["version"]}"></iframe>',
                   sanitize=False).classes('w-full h-full')

        def _loaded_input_templates():
            return [t for t in (core.get('spec_templates', i) for i in state['input_template_ids']) if t]

        def _get_preview_record():
            table = PREVIEW_TABLE_BY_APPLIES_TO.get(applies_to.value)
            if not table or not state['preview_record_id']:
                return None
            return core.get(table, state['preview_record_id'])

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
                                            core.CUSTOM_FIELD_TYPE_LABELS.get(col.get('field_type'), col.get('field_type')))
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
                            manual_type = ui.select(core.CUSTOM_FIELD_TYPE_LABELS, value='text', label='Tipo').props('outlined dense').classes('w-44')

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
                        node['file'] = core.save_custom_field_file(raw, event.file.name, event.file.content_type)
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
                ui.select(core.CUSTOM_FIELD_TYPE_LABELS, value=node.get('field_type') or 'text', label='Tipo (del valor de ejemplo)') \
                    .props('outlined dense').classes('w-56 mt-3') \
                    .on_value_change(lambda e, node=node: (node.__setitem__('field_type', e.value), _refresh(inspector=True, document=True)))
                _manual_example_editor(node, lambda: _refresh(document=True), key='element_data')

        def _region_blocks(nodes):
            """Puente hacia el backend nuevo para la vista previa/exportación: convierte el árbol legacy que
            edita esta pantalla a `Element`/`ElementSlot` (mismo adaptador que usa la persistencia, ver
            `_sync_layout_to_domain`) y lo renderiza con `domain_render.py` -- que ahora SÍ resuelve datos
            reales (`domain_resolve.py`) del registro elegido en `_preview_record_row` antes de caer a
            `element_data`/lorem ipsum, igual que `layout_to_blocks` hacía (ese camino viejo sigue sin
            usarse, pero su lógica ya está portada)."""
            slots = [db_bootstrap._make_slot(i, db_bootstrap.element_from_legacy_node(n)) for i, n in enumerate(nodes or [])]
            ctx = domain_render.RenderContext(record=_get_preview_record(), project_id=pid, applies_to=applies_to.value,
                                              field_types=_field_types_for(state['input_template_ids']))
            return domain_render._slots_to_blocks(slots, ctx)

        @ui.refreshable
        def document_view():
            header_blocks = _region_blocks(d['header'])
            body_blocks = _region_blocks(d['body'])
            footer_blocks = _region_blocks(d['footer'])
            if not (header_blocks or body_blocks or footer_blocks):
                ui.label('Arrastrá elementos al árbol (riel de la derecha) para ver la vista previa acá.').classes('text-sm text-gray-400')
                return
            parts = []
            if header_blocks:
                parts.append('<div style="padding-bottom:12px;border-bottom:1px dashed #d1d5db;margin-bottom:16px">'
                             + report_render.render_html_fragment(header_blocks) + '</div>')
            parts.append(report_render.render_html_fragment(body_blocks))
            if footer_blocks:
                parts.append('<div style="padding-top:12px;border-top:1px dashed #d1d5db;margin-top:16px">'
                             + report_render.render_html_fragment(footer_blocks) + '</div>')
            ui.html(live_doc_html(''.join(parts), doc_typography()[0]), sanitize=False).classes('w-full')

        async def _export(fmt):
            header_blocks = _region_blocks(d['header'])
            body_blocks = _region_blocks(d['body'])
            footer_blocks = _region_blocks(d['footer'])
            title = name.value or 'Diseño'
            if fmt == 'pdf':
                body_doc = rd.doc(title, body_blocks)
                with tempfile.TemporaryDirectory() as folder:
                    target = Path(folder) / 'r.pdf'
                    await run.io_bound(report_render.render_layout_pdf, header_blocks, body_doc, footer_blocks, target)
                    ui.download(target.read_bytes(), f'{_stem(title)}.pdf')
            elif fmt == 'docx':
                body_doc = rd.doc(title, body_blocks)
                content = await run.io_bound(report_render.render_layout_docx, header_blocks, body_doc, footer_blocks)
                ui.download(content, f'{_stem(title)}.docx')
            else:
                full_doc = rd.doc(title, header_blocks + body_blocks + footer_blocks)
                ui.download(report_render.render_html(full_doc).encode('utf-8'), f'{_stem(title)}.html')
            ui.notify('Exportado', type='positive')

        def _save_attrs(layout_id):
            """Persiste `d['attrs']`/`d['linked_story_fields']` (editados exactamente como en spec_templates.py)
            en Template.list_attributes/list_external_attributes -- se llama DESPUÉS de _sync_layout_to_domain
            (que ya creó/actualizó el Template para este layout_id), nunca antes. `core.normalize_template_body`
            es la MISMA función que limpia `spec_templates.body` al guardar (auto-completa field_key desde la
            etiqueta, valida field_type, descarta nodos vacíos) -- reusada acá tal cual, nunca reimplementada,
            para garantizar la misma limpieza/comportamiento."""
            if kind.value == 'input' and applies_to.value == 'user_story':
                # E5.2: a story input template's fields are a schema of the catalog, versioned there.
                answer = core.save_designer_story_schema(layout_id, name.value, description.value or '', d['attrs'])
                if answer and answer.get('new_version'):
                    lost = ', '.join(answer['removed'] + [r['key'] for r in answer['retyped']])
                    ui.notify(f'Versión {answer["field_schema"]["version"]} del esquema: las {answer["records_on_previous"]} '
                              'historia(s) existentes conservan la anterior' + (f' (cambia: {lost})' if lost else ''),
                              type='info', multi_line=True)
                return
            template = template_repo.get(f"report_layouts:{layout_id}")
            clean_attrs = core.normalize_template_body(d['attrs'], applies_to.value)
            template.list_attributes = db_bootstrap.attributes_from_legacy_nodes(clean_attrs)
            external = []
            for parent_id, field_keys in d['linked_story_fields'].items():
                if not field_keys:
                    continue
                parent = core.get('spec_templates', parent_id)
                if not parent:
                    continue
                nodes_by_key = {n['field_key']: n for n in core.iter_template_fields(parent.get('body'))}
                attrs = [db_bootstrap.attribute_from_legacy_node(nodes_by_key[k]) for k in field_keys if k in nodes_by_key]
                if attrs:
                    external.append(domain.ExternalAttribute(template_id=parent_id, attributes=attrs))
            template.list_external_attributes = external
            template_repo.save(template)

        def save():
            if current:
                core.update_report_layout(current['id'], name.value, applies_to.value, d['header'], d['body'], d['footer'],
                                          description.value or '', input_template_ids=state['input_template_ids'], kind=kind.value)
                _sync_layout_to_domain(core.get('report_layouts', current['id']), d['header'], d['body'], d['footer'])
                _save_attrs(current['id'])
                ui.notify('Diseño actualizado', type='positive')
                ui.navigate.to(f'/report-designer/edit?id={current["id"]}')
            else:
                layout = core.create_report_layout(name.value, applies_to.value, pid, d['header'], d['body'], d['footer'],
                                                   description.value or '', input_template_ids=state['input_template_ids'], kind=kind.value)
                _sync_layout_to_domain(layout, d['header'], d['body'], d['footer'])
                _save_attrs(layout['id'])
                ui.notify('Diseño creado', type='positive')
                ui.navigate.to(f'/report-designer/edit?id={layout["id"]}')

        def render_export():
            ui.button('HTML', icon='download', on_click=guard(lambda: _export('html'))).props('outline dense color=primary').classes('w-full')
            ui.button('PDF', icon='picture_as_pdf', on_click=guard(lambda: _export('pdf'))).props('outline dense color=primary').classes('w-full')
            ui.button('Word', icon='description', on_click=guard(lambda: _export('docx'))).props('outline dense color=primary').classes('w-full')

        rail_actions = [RailAction('save', 'Guardar cambios' if current else 'Crear diseño', guard(save), mark='layout-save')]
        if current:
            def remove():
                core.delete_report_layout(current['id'])
                # Template.delete() borra sus Regions en cascada (son de su propiedad exclusiva).
                SqliteTemplateRepository(db_bootstrap.ensure_builtin_categories()).delete(f"report_layouts:{current['id']}")
                ui.notify('Diseño eliminado', type='positive')
                ui.navigate.to('/report-designer')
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
