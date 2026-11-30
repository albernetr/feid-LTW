"""The Designer's editing format (E5.4): the v1 template tree of 'group'/'field' nodes — how it is cleaned, which
fields it can place, and how it translates to a `FieldSchema` (typed fields + capture layout) and to a
`DocumentTemplate` (Element trees). Moved here from `app/core.py`, `app/pages/common.py` and `app/v2_templates.py`;
pure (no NiceGUI, no persistence), so the v1 can still import it while it exists."""
from __future__ import annotations

import re
import uuid

from feid_quality.shared_kernel.widget_values import validate_custom_value


def uid() -> str:
    return str(uuid.uuid4())


# The requirement base and the user story fields, as the representation built-ins declare them. The Designer reads
# them through `representation.schemas.get` (R4); the v1 registers the same definitions at import (see core).
BASE_FIELD_DEFS: list[dict] = []
STORY_FIELD_DEFS: list[dict] = []
DEFECT_FIELD_DEFS: list[dict] = []


def set_builtin_fields(base: list[dict], story: list[dict], defect: list[dict] = ()) -> None:
    BASE_FIELD_DEFS[:] = base
    STORY_FIELD_DEFS[:] = story
    DEFECT_FIELD_DEFS[:] = defect


# Eje PROPIO de `report_layouts` -- spec_templates.py (Plantillas) NO SE TOCA, así que no amplía
# TEMPLATE_APPLIES_TO/TEMPLATE_KINDS (create_spec_template/update_spec_template los validan contra esos dos,
# y Plantillas comparte este módulo -- ensancharlos le cambiaría la validación sin tocar su archivo). Los 7
# son el mismo eje que las 7 Category del sistema (ver domain_bootstrap.CATEGORY_SEEDS/
# LEGACY_APPLIES_TO_TO_CATEGORY); 'report' se mantiene por compatibilidad con datos ya guardados (antes de
# que Suite/Caso ejecutable/Evidencia/Matriz de trazabilidad tuvieran su propio valor).
REPORT_LAYOUT_APPLIES_TO = ('user_story', 'test_case', 'report', 'suite', 'executable_case', 'evidence', 'traceability_matrix')
REPORT_LAYOUT_KINDS = ('input', 'output', 'mixed')
CUSTOM_FIELD_TYPES = ('text', 'textarea', 'list', 'bullet_list', 'checklist', 'table', 'image', 'attachment', 'radio')


# 'list' se mantiene en CUSTOM_FIELD_TYPES (compatibilidad: valida/renderiza igual que siempre para datos YA
# guardados) pero se retira de CUSTOM_FIELD_TYPE_LABELS -- deja de ofrecerse en el selector "Tipo" para campos
# NUEVOS. 'checklist' es su reemplazo (misma forma [{'text','done'}], mismo render con casillas); 'bullet_list'
# ("Lista") es genuinamente nuevo: viñetas simples, sin casillas, forma [str, ...].
CUSTOM_FIELD_TYPE_LABELS = {'text': 'Texto corto', 'textarea': 'Texto largo', 'bullet_list': 'Lista',
                            'checklist': 'Check', 'table': 'Tabla', 'image': 'Imagen', 'attachment': 'Adjunto',
                            'radio': 'Radio (opción única)'}


# Tipos cuya declaración en la Plantilla necesita config extra más allá de field_key/field_type/label -- hoy
# solo 'radio' (sus opciones fijas, ver _clean_template_node).
CUSTOM_FIELD_TYPES_WITH_OPTIONS = ('radio',)


# Campos FIJOS de cada `applies_to`: los que ya tienen su propio editor/renderer especializado, no un `field_type`
# genérico. Una plantilla puede referenciar cualquiera de estos (field_type=None) además de definir los suyos.
# Incluye los METADATOS de registro (title/feature_id/priority/status/story_points/assigned_to/depends_on para
# HU; title/story_id/feature_id/priority/type/linked_case_id para Caso de prueba) — ya no están fuera de toda
# plantilla: son campos conocidos más, que cada plantilla ubica donde quiera (las 4 por defecto los agrupan en
# su propio grupo "General", ver DEFAULT_SPEC_TEMPLATES más abajo).
KNOWN_STORY_FIELDS = ('title', 'feature_id', 'priority', 'status', 'as_a', 'i_want', 'so_that', 'content', 'criteria',
                      'given', 'when', 'then', 'definition_of_ready', 'definition_of_done', 'business_rules',
                      'assumptions', 'risks', 'out_of_scope', 'story_points', 'assigned_to', 'depends_on',
                      'linked_test_cases')   # slot de solo-UI: gestión de Casos de prueba ligados — no es un


KNOWN_TEST_CASE_FIELDS = ('title', 'story_id', 'feature_id', 'linked_case_id', 'preconditions', 'steps', 'expected', 'priority', 'type')
KNOWN_REPORT_FIELDS = ('story', 'as_a', 'i_want', 'so_that', 'content', 'criteria', 'definition_of_ready', 'definition_of_done',
                       'business_rules', 'assumptions', 'business_risks', 'out_of_scope', 'dependencies', 'test_cases',
                       'traceability', 'matrix', 'summary', 'coverage', 'risks', 'story_points', 'assigned_to',
                       'preconditions', 'steps', 'expected', 'priority', 'type',
                       # how a suite or an executable test has done, and the evidence of a run
                       'suite_status', 'suite_kpis', 'suite_trend', 'suite_members',
                       'case_status', 'case_target', 'case_kpis', 'case_trend', 'case_recent_runs',
                       'evidence_status', 'evidence_summary', 'evidence_verdict', 'evidence_steps')


# What every defect has, and what the built-in schema declares (a template may leave any of these out).
KNOWN_DEFECT_FIELDS = ('title', 'severity', 'priority', 'description', 'steps_to_reproduce', 'expected_result',
                       'actual_result', 'impact', 'workaround')
KNOWN_FIELDS_BY_APPLIES_TO = {'user_story': KNOWN_STORY_FIELDS, 'test_case': KNOWN_TEST_CASE_FIELDS, 'report': KNOWN_REPORT_FIELDS,
                              'defect': KNOWN_DEFECT_FIELDS}


def _slugify_field_key(label):
    return re.sub(r'[^a-z0-9]+', '_', (label or '').strip().lower()).strip('_') or uid()


def _clean_template_node(entry, known):
    """Normaliza UN nodo del árbol — recursivo para 'group'. Devuelve None si el nodo queda vacío (se descarta).
    Un nodo viejo (plano, sin 'kind') se sube de versión a un campo que referencia un field_key fijo conocido
    (field_type=None) — nunca se le inventa un tipo, porque las plantillas de antes de este esquema solo
    señalaban campos fijos, nunca definían uno propio."""
    if not isinstance(entry, dict):
        return None
    label = (entry.get('label') or '').strip()
    kind = entry.get('kind')
    width = entry.get('width') if entry.get('width') in ('full', 'half') else 'full'
    # col_span (1-12, Fase 2: diseñador visual): aditivo a `width` — ver core.node_col_span. Un valor fuera de
    # rango o ausente se descarta acá (None), y node_col_span lo deriva de `width` al leerlo.
    col_span = entry.get('col_span')
    col_span = col_span if isinstance(col_span, int) and 1 <= col_span <= 12 else None
    if kind not in ('field', 'group'):
        field_key = (entry.get('field') or '').strip()
        if not field_key and not label:
            return None
        return {'id': entry.get('id') or uid(), 'kind': 'field', 'label': label or field_key,
               'field_key': field_key or _slugify_field_key(label), 'field_type': None, 'width': width, 'col_span': col_span,
               'options': None}
    node_id = entry.get('id') or uid()
    if kind == 'group':
        children = [n for n in (_clean_template_node(c, known) for c in (entry.get('children') or [])) if n]
        if not label and not children:
            return None
        icon = (entry.get('icon') or '').strip() or None
        return {'id': node_id, 'kind': 'group', 'label': label or 'Sección', 'width': width, 'col_span': col_span,
               'icon': icon, 'as_tab': bool(entry.get('as_tab')), 'children': children}
    # kind == 'field'
    field_key = (entry.get('field_key') or entry.get('field') or '').strip()
    if not field_key and not label:
        return None
    field_key = field_key or _slugify_field_key(label)
    field_type = entry.get('field_type')
    # field_type=None SIEMPRE se acepta sin validar field_key contra `known` — es la misma confianza que ya le
    # da la rama de arriba a un nodo plano viejo (sin 'kind'): el resolvedor de siempre (_resolve_field/
    # _resolve_test_case_field) ya tolera cualquier nombre, devolviendo None en silencio si no lo reconoce, así
    # que no hace falta (ni conviene) que el validador sea más estricto que el resolvedor. Esto también es lo
    # que mantiene idempotente volver a limpiar un nodo YA limpio (promote_template/adopt_template/re-seed) —
    # si se exigiera que field_key esté en `known`, un campo fijo legítimo pero fuera de la lista (algo que la
    # plantilla original ya traía antes de este esquema) se rompería recién en la SEGUNDA pasada, no en la
    # primera. Solo cuando se declara un field_type CUSTOM de verdad hace falta la colisión: ahí sí define un
    # campo nuevo, y ese nuevo campo no puede pisar la clave de uno fijo.
    if field_type is not None:
        if field_type not in CUSTOM_FIELD_TYPES:
            raise ValueError(f'El campo «{field_key}» declara un field_type inválido — debe ser uno de: {", ".join(CUSTOM_FIELD_TYPES)}')
        if field_key in known:
            raise ValueError(f'«{field_key}» ya es un campo fijo — no puede declarar un tipo propio (field_type)')
    # 'options' (lista fija de opciones): solo tiene sentido para field_type en CUSTOM_FIELD_TYPES_WITH_OPTIONS
    # (hoy, 'radio') -- siempre presente en el nodo devuelto (None para cualquier otro tipo) para no obligar a
    # cada caller a distinguir "no es radio" de "radio sin opciones todavía". Nunca descarta el nodo completo
    # por quedar vacía (misma filosofía "nunca revienta" del resto de esta función).
    options = None
    if field_type in CUSTOM_FIELD_TYPES_WITH_OPTIONS:
        seen, options = set(), []
        for opt in (entry.get('options') or []):
            opt = str(opt).strip() if isinstance(opt, (str, int, float)) else ''
            if opt and opt not in seen:
                seen.add(opt)
                options.append(opt)
    return {'id': node_id, 'kind': 'field', 'label': label or field_key, 'field_key': field_key, 'field_type': field_type,
           'width': width, 'col_span': col_span, 'options': options}


def _clean_template_body(body, applies_to='report'):
    known = KNOWN_FIELDS_BY_APPLIES_TO.get(applies_to, ())
    return [n for n in (_clean_template_node(entry, known) for entry in (body or [])) if n]


def normalize_template_body(body, applies_to='report'):
    """Versión pública de _clean_template_body — para un caller que lee el `body` de un registro DIRECTO de
    almacenamiento (no a través de create/update_spec_template) y necesita garantizar la forma de árbol nueva,
    aunque ese registro en particular nunca se haya vuelto a guardar desde antes de este esquema (p. ej. el
    editor de plantillas, al cargar una plantilla existente para mostrarla)."""
    return _clean_template_body(body, applies_to)


def iter_template_fields(body):
    """Recorre el árbol de una plantilla y devuelve, en orden, cada nodo 'field' (nunca los 'group', pero SÍ
    entra a sus `children`) — para quien solo necesita "qué field_keys toca esta plantilla", sin la jerarquía."""
    for node in (body or []):
        if not isinstance(node, dict):
            continue
        if node.get('kind') == 'group':
            yield from iter_template_fields(node.get('children') or [])
        elif node.get('kind') == 'field':
            yield node
        elif 'field' in node:   # plantilla vieja, todavía sin pasar por _clean_template_body
            yield {'id': node.get('id'), 'kind': 'field', 'label': node.get('label'),
                  'field_key': node.get('field'), 'field_type': None, 'width': 'full'}


def custom_field_type_catalog(body):
    """field_key -> field_type de cada campo propio (field_type declarado) de UNA Plantilla de ENTRADA (su
    propio `body`) -- la metadata que define qué campos propios existen para esa categoría (HU, TC, etc.) y
    de qué tipo es cada uno. Sin field_type (plantilla vieja, o un 'field' de los fijos) no cuenta, no es un
    campo propio. No confundir con `custom_field_catalog(project_id, applies_to)` (de más abajo): ese junta
    campos propios de TODAS las plantillas visibles de un proyecto, para sugerir reusar un field_key al editar
    una plantilla de SALIDA -- este es el catálogo de UNA sola plantilla, para comparar antes/después al
    editarla (ver _field_impact) o para resolver el tipo real de un campo en tiempo de render (ver
    report_designer.py)."""
    return {n['field_key']: n['field_type'] for n in iter_template_fields(body) if n.get('field_key') and n.get('field_type')}


# Nombres legibles de los campos FIJOS conocidos (core.KNOWN_FIELDS_BY_APPLIES_TO) — solo para el selector
# "Campo existente" de un editor de árbol de plantilla; no es un contrato de datos, por eso vive acá y no en
# core.py. Compartido entre el editor de Plantillas (ya retirado) y el Diseñador (Secciones y campos).
KNOWN_FIELD_LABELS = {
    'defect': {'title': 'Título', 'severity': 'Severidad', 'priority': 'Prioridad', 'description': 'Descripción',
               'steps_to_reproduce': 'Pasos para reproducir', 'expected_result': 'Resultado esperado',
               'actual_result': 'Resultado obtenido', 'impact': 'Impacto', 'workaround': 'Solución temporal'},
    'user_story': {'title': 'Título', 'feature_id': 'Funcionalidad', 'priority': 'Prioridad', 'status': 'Estado',
                  'as_a': 'Como (rol)', 'i_want': 'Quiero (acción)', 'so_that': 'Para (beneficio)', 'content': 'Contenido (formato libre)',
                  'criteria': 'Criterios de aceptación', 'given': 'Dado (contexto inicial)', 'when': 'Cuando (acción)', 'then': 'Entonces (resultado esperado)',
                  'definition_of_ready': 'Definición de Listo', 'definition_of_done': 'Definición de Hecho',
                  'business_rules': 'Reglas de negocio', 'assumptions': 'Supuestos', 'risks': 'Riesgos', 'out_of_scope': 'Fuera de alcance',
                  'story_points': 'Story points', 'assigned_to': 'Asignado a', 'depends_on': 'Depende de'},
    'test_case': {'title': 'Título', 'story_id': 'Historia de usuario', 'feature_id': 'Funcionalidad', 'linked_case_id': 'Caso API/UI automatizado',
                  'preconditions': 'Precondición', 'steps': 'Pasos de ejecución', 'expected': 'Resultado esperado', 'priority': 'Prioridad', 'type': 'Tipo'},
    'report': {'story': 'Historia de usuario', 'as_a': 'Como (rol)', 'i_want': 'Quiero (acción)', 'so_that': 'Para (beneficio)',
              'content': 'Contenido (formato libre)', 'criteria': 'Criterios de aceptación', 'definition_of_ready': 'Definición de Listo',
              'definition_of_done': 'Definición de Hecho', 'business_rules': 'Reglas de negocio', 'assumptions': 'Supuestos',
              'business_risks': 'Riesgos (redactados)', 'out_of_scope': 'Fuera de alcance', 'dependencies': 'Depende de',
              'test_cases': 'Casos de prueba', 'traceability': 'Trazabilidad', 'matrix': 'Matriz HU → Casos → Estado',
              'summary': 'Resumen', 'coverage': 'Cobertura', 'risks': 'Riesgos (calculados)', 'story_points': 'Story points',
              'assigned_to': 'Asignado a', 'preconditions': 'Precondición', 'steps': 'Pasos de ejecución', 'expected': 'Resultado esperado',
              'priority': 'Prioridad', 'type': 'Tipo',
              'suite_status': 'Suite: estado', 'suite_kpis': 'Suite: indicadores (tasa/variación/ejecuciones)',
              'suite_trend': 'Suite: tendencia', 'suite_members': 'Suite: miembros',
              'case_status': 'Caso ejecutable: estado', 'case_target': 'Caso ejecutable: método y ruta',
              'case_kpis': 'Caso ejecutable: indicadores (tasa/variación/ejecuciones/respuesta media)',
              'case_trend': 'Caso ejecutable: tendencia', 'case_recent_runs': 'Caso ejecutable: corridas recientes',
              'evidence_status': 'Evidencia: estado', 'evidence_summary': 'Evidencia: resumen de pasos',
              'evidence_verdict': 'Evidencia: veredicto del modelo (si se pidió)', 'evidence_steps': 'Evidencia: pasos de la corrida'},
}


def _report_labels(*keys) -> dict:
    return {k: v for k, v in KNOWN_FIELD_LABELS['report'].items() if k.startswith(keys)}


# A document about one kind of report offers what that report knows.
KNOWN_FIELD_LABELS.update({
    'suite': _report_labels('suite_'), 'executable_case': _report_labels('case_'), 'evidence': _report_labels('evidence_'),
    'traceability_matrix': {k: KNOWN_FIELD_LABELS['report'][k] for k in
                            ('matrix', 'summary', 'coverage', 'risks', 'criteria', 'test_cases', 'traceability')}})


CUSTOM_SENTINEL = '__custom__'


# Íconos curados para una SECCIÓN (nodo 'group') — el riel dinámico de Historia de usuario/Caso de prueba
# (ver core.template_top_level_groups) usa este ícono para su pestaña; sin elegir uno, cae a 'folder'.
ICON_SEP = '@@'   # ver el comentario junto a icon_select en report_designer.py — nunca llega a pantalla
GROUP_ICON_OPTIONS = {
    'folder': 'Carpeta (general)', 'edit_note': 'Notas', 'description': 'Documento', 'checklist': 'Lista',
    'fact_check': 'Validación', 'business_center': 'Negocio', 'science': 'Ciencia / pruebas',
    'flag': 'Bandera', 'bookmark': 'Marcador', 'label': 'Etiqueta', 'build': 'Herramientas',
    'security': 'Seguridad', 'insights': 'Métricas', 'bug_report': 'Defecto',
}


def slugify_node_label(label):
    return re.sub(r'[^a-z0-9]+', '_', (label or '').strip().lower()).strip('_') or uid()


def new_field_node():
    return {'id': uid(), 'kind': 'field', 'label': '', 'field_key': '', 'field_type': 'text', 'width': 'full'}


def new_group_node():
    return {'id': uid(), 'kind': 'group', 'label': 'Nueva sección', 'width': 'full', 'as_tab': False, 'children': []}


# Keys a story layout may place that are core fields of the requirement, not schema fields.
CORE_STORY_KEYS = ('title', 'feature_id', 'priority', 'status', 'content', 'criteria', 'given', 'when', 'then',
                   'depends_on', 'linked_test_cases')
STORY_KEYS = ('as_a', 'i_want', 'so_that')
BASE_KEYS = ('business_rules', 'assumptions', 'risks', 'out_of_scope', 'source')
# Team-process fields: not built in; a v1 template that showed them gets them as real fields of its schema.
_CHECKLIST = {'type': 'ARRAY', 'item_type': 'DICTIONARY',
              'properties': [{'field_id': 'f0b1a000-0000-4000-8000-000000000291', 'key': 'text', 'label': 'Texto'},
                             {'field_id': 'f0b1a000-0000-4000-8000-000000000292', 'key': 'done', 'label': 'Hecho',
                              'type': 'BOOLEAN'}]}
PROCESS_FIELDS = {
    'definition_of_ready': {'field_id': 'f0b1a000-0000-4000-8000-000000000201', 'label': 'Definición de Listo', **_CHECKLIST},
    'definition_of_done': {'field_id': 'f0b1a000-0000-4000-8000-000000000202', 'label': 'Definición de Hecho', **_CHECKLIST},
    'story_points': {'field_id': 'f0b1a000-0000-4000-8000-000000000203', 'label': 'Story points', 'type': 'INTEGER'},
    'assigned_to': {'field_id': 'f0b1a000-0000-4000-8000-000000000204', 'label': 'Responsable', 'type': 'STRING'},
}
# v1 widget (field_type) -> the primitive shape of its value
_TYPE_OF_WIDGET = {'text': {'type': 'STRING'}, 'textarea': {'type': 'STRING'}, 'radio': {'type': 'STRING'},
                   'list': {'type': 'LIST'}, 'bullet_list': {'type': 'LIST'}, 'checklist': _CHECKLIST,
                   'table': {'type': 'JSON'}, 'image': {'type': 'FILE'}, 'attachment': {'type': 'FILE'}}


def walk(nodes):
    for node in nodes or []:
        yield node
        yield from walk(node.get('children'))


# --------------------------------------------------------------------------- layout

def layout_from_nodes(nodes, linked_story_fields: dict | None = None) -> dict:
    def element(node):
        attributes = {k: v for k, v in node.items() if k not in ('id', 'kind', 'children')}
        return {'id': node['id'], 'kind': 'CONTAINER' if node.get('kind') == 'group' else 'FIELD',
                'attributes': attributes, 'children': [element(c) for c in node.get('children') or []]}
    layout = {'body': [element(n) for n in nodes or []]}
    if linked_story_fields:   # a test case form echoes these fields of its linked story's template
        layout['linked_story_fields'] = dict(linked_story_fields)
    return layout


def nodes_from_layout(layout: dict | None) -> list:
    def node(element):
        data = dict(element.get('attributes') or {})
        data['id'] = element['id']
        if element.get('kind') == 'CONTAINER':
            data['kind'] = 'group'
            data['children'] = [node(c) for c in element.get('children') or []]
        else:
            data['kind'] = 'field'
        return data
    return [node(e) for e in (layout or {}).get('body', [])]


# --------------------------------------------------------------------------- fields

def fields_from_nodes(nodes, applies_to: str = 'user_story') -> list[dict]:
    """The schema fields a v1 input template implies. A story template: the requirement base always; Como/Quiero/
    Para if the layout shows them; process fields it shows; its own typed custom fields. A test case template: only
    its typed custom fields (everything else is a core field of the test specification). A defect template: the
    built-in fields it shows and its own."""
    if applies_to != 'test_case' and not BASE_FIELD_DEFS:
        raise RuntimeError('Faltan los campos incorporados (set_builtin_fields): un esquema de historia sin su base no se guarda')
    placed = [n for n in walk(nodes) if n.get('kind') == 'field']
    keys = {n.get('field_key') for n in placed}
    fields = []
    if applies_to == 'test_case':
        return [_custom_field(n) for n in placed if n.get('field_type') is not None]
    if applies_to == 'defect':
        return [dict(f) for f in DEFECT_FIELD_DEFS if f['key'] in keys] + \
            [_custom_field(n) for n in placed if n.get('field_type') is not None]
    if keys & set(STORY_KEYS):
        fields += [dict(f) for f in STORY_FIELD_DEFS]
    fields += [dict(f) for f in BASE_FIELD_DEFS]
    for key, definition in PROCESS_FIELDS.items():
        if key in keys:
            fields.append({'key': key, **definition})
    fields += [_custom_field(n) for n in placed if n.get('field_type') is not None]
    return fields


def _custom_field(n: dict) -> dict:
    widget = n.get('field_type')
    field = {'field_id': n['id'], 'key': n['field_key'], 'label': n.get('label') or n['field_key'],
             **_TYPE_OF_WIDGET.get(widget, {'type': 'JSON'})}
    if widget == 'radio' and n.get('options'):
        field['allowed_values'] = list(n['options'])
    return field


def template_from_schema(schema, applies_to: str = 'user_story') -> dict:
    """A FieldSchema (domain object or capability output) in the shape of a v1 input template; its id is the
    schema key, which is what a story records as its `input_template_id` from E5.2 on."""
    get = (lambda k: schema[k]) if isinstance(schema, dict) else (lambda k: getattr(schema, k))
    return {'id': get('key'), 'name': get('name'), 'description': get('description'), 'kind': 'input',
            'applies_to': applies_to, 'body': nodes_from_layout(get('capture_layout')),
            'project_id': get('project_id'), 'is_builtin': get('is_builtin'), 'cloned_from': get('cloned_from'),
            'linked_story_fields': dict((get('capture_layout') or {}).get('linked_story_fields') or {}),
            'schema_version': get('version')}


def signature(nodes) -> list:
    """What makes two templates the same form (ids and cosmetic defaults aside)."""
    return [(n.get('kind'), n.get('label'), n.get('field_key'), n.get('field_type'), n.get('options'),
             n.get('width'), n.get('icon')) for n in walk(nodes)]


# --------------------------------------------------------------------------- output templates (E5.3)

def document_body_from_nodes(nodes) -> list:
    """A classic v1 output body (groups and report fields) as `Element` dicts in section mode."""
    def element(node):
        attributes = {k: v for k, v in node.items() if k not in ('id', 'kind', 'children')}
        if node.get('kind') != 'group' and 'field' in attributes and 'field_key' not in attributes:
            attributes['field_key'] = attributes.pop('field')      # an old flat node
        attributes['section'] = True
        group = node.get('kind') == 'group'
        return {'id': node.get('id') or attributes.get('field_key') or 'section', 'kind': 'CONTAINER' if group else 'FIELD',
                'attributes': attributes, 'children': [element(c) for c in node.get('children') or []] if group else []}
    return [element(n) for n in nodes or []]


def nodes_from_document_body(elements) -> list:
    def node(element):
        data = {k: v for k, v in (element.get('attributes') or {}).items() if k != 'section'}
        data['id'] = element['id']
        if element.get('kind') == 'CONTAINER':
            data['kind'] = 'group'
            data['children'] = [node(c) for c in element.get('children') or []]
        else:
            data['kind'] = 'field'
            data.setdefault('field_type', None)
        return data
    return [node(e) for e in elements or []]


def template_from_document(document) -> dict:
    """A DocumentTemplate in the shape of a v1 output template; its id is the document key."""
    get = (lambda k: document[k]) if isinstance(document, dict) else (lambda k: getattr(document, k))
    return {'id': get('key'), 'name': get('name'), 'description': get('description'), 'kind': 'output',
            'applies_to': 'report', 'body': nodes_from_document_body(list(get('body') or [])),
            'project_id': get('project_id'), 'is_builtin': get('is_builtin'), 'cloned_from': get('cloned_from')}


# --------------------------------------------------------------------------- Designer nodes <-> Element dicts

def element_from_node(node: dict) -> dict:
    """A Designer v1 node as an `Element` dict, lossless: everything but id/kind/children is an attribute."""
    return {'id': node.get('id') or uid(), 'kind': (node.get('kind') or '').upper(),
            'attributes': {k: v for k, v in node.items() if k not in ('id', 'kind', 'children')},
            'children': [element_from_node(c) for c in node.get('children') or []]}


def node_from_element(element: dict) -> dict:
    node = dict(element.get('attributes') or {})
    node['id'] = element['id']
    node['kind'] = (element.get('kind') or '').lower()
    if element.get('children') or element.get('kind') in ('CONTAINER', 'REPEAT', 'RELATED'):
        node['children'] = [node_from_element(c) for c in element.get('children') or []]
    return node




# --------------------------------------------------------------------------- cleaning of a design tree (moved from app/core.py, E5.4)

# --------------------------------------------------------------------------- report_layouts (Reportería,
# diseñador visual tipo Dreamweaver/Webflow — pieza NUEVA y separada de spec_templates/`body`, que no se toca):
# un árbol de CONTENEDORES (fila/columna, estilo CSS flex — nunca x/y de píxeles, ver docs/plan de la sesión)
# dentro de tres regiones fijas Encabezado/Cuerpo/Pie. Cada diseño es propio de un proyecto (sin biblioteca
# global todavía). Fase 1: 'container'/'line'/'table' (literal). Fase 2: 'text'/'image' (fijos) y 'list'/
# 'checklist' (adelantados desde fase 3 al revisar plantillas de referencia reales -- ver el plan de la
# sesión). Fase 3: 'field' (dinámico: catálogo fijo de KNOWN_FIELDS_BY_APPLIES_TO + los campos propios
# de las Plantillas de entrada asociadas al diseño, `input_template_ids`) y `table` en modo 'field' (vinculada
# a un campo propio tipo tabla de una de esas plantillas). Fase 4: 'repeat' -- clona sus `children` una vez por
# fila real de un campo propio tipo Tabla, para darle a cada fila más libertad visual que una celda de tabla
# (un 'field' hijo con source='row' saca su valor de esa fila en vez de resolverse contra todo el registro).
# Fase 5: 'related' -- clona sus `children` una vez por cada Caso de prueba REAL asociado a la Historia de
# usuario del registro (reusa story_coverage, el mismo resolvedor de la Matriz de pruebas); un 'field' hijo
# con source='related' saca un dato de ESE Caso de prueba (o de su última corrida real) en vez del registro.
LAYOUT_NODE_KINDS = ('container', 'line', 'table', 'text', 'image', 'list', 'checklist', 'field', 'repeat', 'related')
LAYOUT_CONTAINER_DIRECTIONS = ('row', 'column')
LAYOUT_REGIONS = ('header', 'body', 'footer')


def _clean_layout_node(entry):
    """Normaliza UN nodo del árbol de un diseño — recursivo para 'container'. Devuelve None si no es un nodo
    reconocido. `col_span` (1-12, mismo significado que node_col_span) solo tiene efecto real cuando el
    nodo es hijo directo de un contenedor 'row' — se guarda igual en cualquier nodo, por si cambia de padre."""
    if not isinstance(entry, dict) or entry.get('kind') not in LAYOUT_NODE_KINDS:
        return None
    node_id = entry.get('id') or uid()
    col_span = entry.get('col_span')
    col_span = col_span if isinstance(col_span, int) and 1 <= col_span <= 12 else 12
    if entry['kind'] == 'container':
        direction = entry.get('direction') if entry.get('direction') in LAYOUT_CONTAINER_DIRECTIONS else 'column'
        children = [n for n in (_clean_layout_node(c) for c in (entry.get('children') or [])) if n]
        gap = entry.get('gap')
        gap = gap if isinstance(gap, int) and 0 <= gap <= 64 else 16
        background = (entry.get('background') or '').strip() or None
        return {'id': node_id, 'kind': 'container', 'col_span': col_span, 'direction': direction, 'gap': gap,
               'background': background, 'border': bool(entry.get('border')), 'children': children,
               'label': str(entry.get('label') or '').strip(), 'as_tab': bool(entry.get('as_tab'))}   # of a report's section
    if entry['kind'] == 'line':
        orientation = entry.get('orientation') if entry.get('orientation') in ('horizontal', 'vertical') else 'horizontal'
        thickness = entry.get('thickness')
        thickness = thickness if isinstance(thickness, int) and 1 <= thickness <= 20 else 1
        color = (entry.get('color') or '').strip() or '#d1d5db'
        return {'id': node_id, 'kind': 'line', 'col_span': col_span, 'orientation': orientation, 'thickness': thickness, 'color': color}
    if entry['kind'] == 'table':
        if entry.get('mode') == 'field':
            field_key = (entry.get('field_key') or '').strip()
            element_data = _clean_table_example(entry.get('element_data'))
            if not field_key and element_data is None:
                return None
            return {'id': node_id, 'kind': 'table', 'col_span': col_span, 'mode': 'field', 'field_key': field_key,
                   'label': str(entry.get('label') or field_key or 'Tabla'), 'element_data': element_data}
        if entry.get('mode') == 'listing':
            # Listado: una fila por cada registro REAL del proyecto (Historia de usuario/Caso de prueba) --
            # a diferencia de 'field' (una tabla de UN registro), acá cada columna es un campo (fijo o propio
            # de la Plantilla de entrada asociada) resuelto por registro al momento de renderizar, no al
            # guardar el diseño -- ver report_designer._listing_table_block.
            columns = []
            for col in (entry.get('columns') or []):
                if not isinstance(col, dict):
                    continue
                field_key = (col.get('field_key') or '').strip()
                if not field_key:
                    continue
                source = col.get('source') if col.get('source') in ('fixed', 'template', 'manual') else 'fixed'
                cleaned = {'field_key': field_key, 'source': source, 'label': str(col.get('label') or field_key)}
                if source == 'manual':
                    field_type = col.get('field_type') if col.get('field_type') in CUSTOM_FIELD_TYPES and col.get('field_type') != 'list' else 'text'
                    cleaned['field_type'] = field_type
                    cleaned['example'] = _clean_manual_example(col.get('example'), field_type)
                columns.append(cleaned)
            if not columns:
                return None
            return {'id': node_id, 'kind': 'table', 'col_span': col_span, 'mode': 'listing', 'columns': columns,
                   'element_data': _clean_table_example(entry.get('element_data'))}
        headers = [str(h) for h in (entry.get('headers') or []) if isinstance(h, (str, int, float))] or ['Columna 1', 'Columna 2']
        rows = [[str(c) for c in r] for r in (entry.get('rows') or []) if isinstance(r, list)]
        return {'id': node_id, 'kind': 'table', 'col_span': col_span, 'mode': 'literal', 'headers': headers, 'rows': rows}
    if entry['kind'] == 'text':
        level = entry.get('level')
        level = level if isinstance(level, int) and 1 <= level <= 4 else 2
        return {'id': node_id, 'kind': 'text', 'col_span': col_span, 'value': str(entry.get('value') or ''),
               'heading': bool(entry.get('heading')), 'level': level}
    if entry['kind'] == 'image':
        file_ref = entry.get('file')
        file_ref = file_ref if isinstance(file_ref, dict) and file_ref.get('id') and file_ref.get('filename') else None
        return {'id': node_id, 'kind': 'image', 'col_span': col_span, 'file': file_ref, 'label': str(entry.get('label') or 'Imagen')}
    if entry['kind'] == 'list':
        items = [str(i) for i in (entry.get('items') or []) if isinstance(i, (str, int, float)) and str(i).strip()]
        return {'id': node_id, 'kind': 'list', 'col_span': col_span, 'items': items, 'ordered': bool(entry.get('ordered'))}
    if entry['kind'] == 'checklist':
        # cada item {'label', 'checked'} -- una grilla de opciones fijas (ver plantillas de referencia:
        # "Calibration / Equipment malfunction / ..."), no un campo que dependa de un registro.
        items = []
        for item in (entry.get('items') or []):
            if isinstance(item, dict) and str(item.get('label') or '').strip():
                items.append({'label': str(item['label']), 'checked': bool(item.get('checked'))})
        return {'id': node_id, 'kind': 'checklist', 'col_span': col_span, 'items': items}
    if entry['kind'] == 'repeat':
        # Bloque que vive DENTRO de un 'repeat': sus 'field' hijos con source='row' no se resuelven contra el
        # registro completo sino contra la fila actual (ver report_designer.layout_to_blocks/_node_to_block).
        # `field_key` ya NO es obligatorio: `element_data` ("filas de ejemplo") permite adelantar el diseño
        # sin una Plantilla de entrada asociada todavía -- se descarta solo si no queda nada útil (ni
        # field_key, ni ejemplo, ni hijos).
        field_key = (entry.get('field_key') or '').strip()
        element_data = _clean_table_example(entry.get('element_data'))
        children = [n for n in (_clean_layout_node(c) for c in (entry.get('children') or [])) if n]
        if not field_key and element_data is None and not children:
            return None
        return {'id': node_id, 'kind': 'repeat', 'col_span': col_span, 'field_key': field_key,
               'element_data': element_data, 'children': children}
    if entry['kind'] == 'related':
        # Bloque que vive DENTRO de un 'related': sus 'field' hijos con source='related' no se resuelven
        # contra el registro (la Historia de usuario) sino contra el Caso de prueba que ese 'related' está
        # clonando en este momento (ver report_designer.layout_to_blocks/_node_to_block). A diferencia de
        # 'repeat', no necesita ningún field_key propio -- la relación (HU → sus Casos de prueba) es siempre
        # la misma, no una elección del usuario. `element_data` ("Casos de ejemplo") simula filas reales.
        children = [n for n in (_clean_layout_node(c) for c in (entry.get('children') or [])) if n]
        return {'id': node_id, 'kind': 'related', 'col_span': col_span,
               'element_data': _clean_table_example(entry.get('element_data')), 'children': children}
    # 'field': dinámico -- 'source'='fixed' referencia KNOWN_FIELDS_BY_APPLIES_TO[layout.applies_to];
    # 'source'='template' referencia un campo propio (field_type declarado) de alguna de las Plantillas de
    # entrada asociadas al diseño (`report_layouts.input_template_ids`); 'source'='row' solo tiene sentido como hijo de
    # un 'repeat' -- saca su valor de una columna (por posición, `column_index`) de la fila que ese 'repeat'
    # está clonando en este momento, ver report_designer.py; 'source'='related' solo tiene sentido como hijo
    # de un 'related' -- saca un dato (o la última corrida real) del Caso de prueba que ese 'related' está
    # clonando. Sin field_key (o sin column_index válido en modo 'row') el nodo no sirve de nada todavía (el
    # usuario lo soltó pero no eligió qué mostrar) -- se descarta, mismo criterio que un 'table' en modo
    # 'field' sin field_key.
    source = entry.get('source') if entry.get('source') in ('fixed', 'template', 'row', 'related', 'manual') else 'fixed'
    # `field_type`/`element_data` ("valor de ejemplo") ya NO son exclusivos de `source == 'manual'` (Fase 8):
    # cualquier 'field', sea cual sea su origen, puede tener uno -- útil para previsualizar sin conexión real
    # todavía. Se limpian igual en todas las ramas de abajo, reusando `_clean_manual_example` (pese al
    # nombre, ya no es solo para 'manual' -- valida CUALQUIER valor de ejemplo contra su field_type).
    field_type = entry.get('field_type') if entry.get('field_type') in CUSTOM_FIELD_TYPES and entry.get('field_type') != 'list' else 'text'
    element_data = _clean_manual_example(entry.get('element_data'), field_type)
    if source == 'row':
        column_index = entry.get('column_index')
        if not isinstance(column_index, int) or column_index < 0:
            return None
        return {'id': node_id, 'kind': 'field', 'col_span': col_span, 'source': 'row', 'column_index': column_index,
               'field_type': field_type, 'element_data': element_data,
               'label': str(entry.get('label') or f'Columna {column_index + 1}')}
    if source == 'manual':
        # Campo "manual" (Fase 6, incremento 2): field_key libre, tipeado a mano -- no referencia ningún
        # field_key real de ninguna Plantilla. Útil para adelantar el diseño de un reporte ANTES de que la
        # Plantilla de entrada exista/esté asociada. Si más adelante una Plantilla real declara este mismo
        # field_key con un valor compatible, el dato real gana solo sobre `element_data` (ver
        # domain_render._field_block) -- acá solo se limpia la forma, sin saber nada de eso.
        field_key = (entry.get('field_key') or '').strip()
        if not field_key:
            return None
        return {'id': node_id, 'kind': 'field', 'col_span': col_span, 'source': 'manual', 'field_key': field_key,
               'field_type': field_type, 'label': str(entry.get('label') or field_key), 'element_data': element_data}
    field_key = (entry.get('field_key') or '').strip()
    if not field_key:
        return None
    return {'id': node_id, 'kind': 'field', 'col_span': col_span, 'source': source, 'field_key': field_key,
           'field_type': field_type, 'element_data': element_data, 'label': str(entry.get('label') or field_key)}


def _clean_layout_region(children):
    return [n for n in (_clean_layout_node(c) for c in (children or [])) if n]


def clean_layout_region(children):
    """A header, body or footer tree with invalid nodes dropped and the rest normalized."""
    return _clean_layout_region(children)


def _clean_manual_example(value, field_type):
    """Valor de ejemplo de un 'field' (cualquier origen desde Fase 8, no solo 'manual' -- el nombre quedó del
    incremento anterior) -- misma forma que un valor REAL de ese field_type, validada con el mismo criterio
    que report_tree.validate_custom_value usa para datos reales, para no mantener dos nociones paralelas de
    "forma válida" de un field_type."""
    return validate_custom_value(value, field_type)


def _clean_table_example(value):
    """`element_data` ("filas de ejemplo") de un REPEAT/RELATED/TABLE (modo field/listing) -- siempre
    `{'headers': [str, ...], 'rows': [[str, ...], ...]}`, la misma forma que ya guarda `custom_table_editor`
    (`app/pages/common.py`). `None` si no queda ni un encabezado (una tabla de ejemplo sin encabezados no
    sirve de nada, aunque tenga filas)."""
    if not isinstance(value, dict):
        return None
    headers = [str(h) for h in (value.get('headers') or []) if isinstance(h, (str, int, float))]
    if not headers:
        return None
    rows = [[str(c) for c in r] for r in (value.get('rows') or []) if isinstance(r, list)]
    return {'headers': headers, 'rows': rows}
