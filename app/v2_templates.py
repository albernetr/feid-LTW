"""Translation between a v1 input template (a tree of 'group'/'field' nodes, `core` shape) and a `FieldSchema`
(typed fields + a Region/Element capture layout). Lossless for the layout: every node key travels in the
element's attributes. It lets the v1 screens keep drawing their forms while the schemas live in the new database
(E5.2). Everything here disappears with `app/`."""
from __future__ import annotations

from feid_quality.modules.representation import api as builtins   # BASE_FIELDS / STORY_FIELDS

# Keys a story layout may place that are core fields of the requirement, not schema fields.
CORE_STORY_KEYS = ('title', 'feature_id', 'priority', 'status', 'content', 'criteria', 'given', 'when', 'then',
                   'depends_on', 'linked_test_cases')
STORY_KEYS = tuple(f.key for f in builtins.STORY_FIELDS)
BASE_KEYS = tuple(f.key for f in builtins.BASE_FIELDS)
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

def layout_from_nodes(nodes) -> dict:
    def element(node):
        attributes = {k: v for k, v in node.items() if k not in ('id', 'kind', 'children')}
        return {'id': node['id'], 'kind': 'CONTAINER' if node.get('kind') == 'group' else 'FIELD',
                'attributes': attributes, 'children': [element(c) for c in node.get('children') or []]}
    return {'body': [element(n) for n in nodes or []]}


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

def fields_from_nodes(nodes) -> list[dict]:
    """The schema fields a v1 story template implies: the requirement base always; Como/Quiero/Para if the layout
    shows them; process fields it shows; and its own typed custom fields."""
    placed = [n for n in walk(nodes) if n.get('kind') == 'field']
    keys = {n.get('field_key') for n in placed}
    fields = []
    if keys & set(STORY_KEYS):
        fields += [f.to_dict() for f in builtins.STORY_FIELDS]
    fields += [f.to_dict() for f in builtins.BASE_FIELDS]
    for key, definition in PROCESS_FIELDS.items():
        if key in keys:
            fields.append({'key': key, **definition})
    for n in placed:
        widget = n.get('field_type')
        if widget is None:
            continue
        field = {'field_id': n['id'], 'key': n['field_key'], 'label': n.get('label') or n['field_key'],
                 **_TYPE_OF_WIDGET.get(widget, {'type': 'JSON'})}
        if widget == 'radio' and n.get('options'):
            field['allowed_values'] = list(n['options'])
        fields.append(field)
    return fields


def template_from_schema(schema, applies_to: str = 'user_story') -> dict:
    """A FieldSchema (domain object or capability output) in the shape of a v1 input template; its id is the
    schema key, which is what a story records as its `input_template_id` from E5.2 on."""
    get = (lambda k: schema[k]) if isinstance(schema, dict) else (lambda k: getattr(schema, k))
    return {'id': get('key'), 'name': get('name'), 'description': get('description'), 'kind': 'input',
            'applies_to': applies_to, 'body': nodes_from_layout(get('capture_layout')),
            'project_id': get('project_id'), 'is_builtin': get('is_builtin'), 'cloned_from': get('cloned_from'),
            'linked_story_fields': {}, 'schema_version': get('version')}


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
