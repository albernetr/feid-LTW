"""The reports of a specification (CR-8): one requirement, one test case or the project's traceability matrix, as the
sections an output document asks for. It receives flat records and rows ({spec, last_run, automated}) — it never
learns where they came from — and answers data any renderer or screen draws the same way; without a record, an
example."""
from __future__ import annotations

import json

from feid_quality.shared_kernel.artifacts import LIFECYCLE_LABELS

from ..domain import document_blocks as rd
from . import rendering

FORMAT = 'ltw.spec_report/1'
PRIORITY_ES = rendering._PRIORITY_ES
RUN_STATUS_ES = {'passed': 'Pasó', 'failed': 'Falló', 'error': 'Error', 'cancelled': 'Cancelada', 'skipped': 'Omitido'}
TYPE_ES = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
_SPEC_STATUS_ES = {'draft': 'Borrador', 'ready': 'Listo', 'automated': 'Automatizado'}
_STORY_STATUS_ES = {'draft': 'Borrador', 'ready': 'Lista', 'done': 'Terminada'}

DEFAULT_BODIES = {
    'story': [{'field': 'story', 'label': 'Historia de usuario'}, {'field': 'criteria', 'label': 'Criterios de aceptación'},
              {'field': 'test_cases', 'label': 'Casos de prueba'}, {'field': 'traceability', 'label': 'Trazabilidad'}],
    'test_case': [{'field': 'preconditions', 'label': 'Precondición'}, {'field': 'steps', 'label': 'Pasos de ejecución'}],
    'matrix': [{'field': 'matrix', 'label': 'Matriz HU → Casos de prueba → Estado'}]}
DEFAULT_NAMES = {'story': 'Especificación detallada (por defecto)', 'test_case': 'Caso de prueba',
                 'matrix': 'Matriz de trazabilidad (por defecto)'}

PLACEHOLDER_STORY = {
    'title': 'Recuperar contraseña por email', 'as_a': 'usuario registrado',
    'i_want': 'poder recuperar el acceso a mi cuenta si olvido la contraseña', 'so_that': 'no perder el acceso a mis datos',
    'priority': 'high', 'status': 'ready',
    'criteria': [{'text': 'Email válido', 'given': 'un email registrado y válido', 'when': 'el usuario pide recuperar su contraseña', 'then': 'se envía un enlace de recuperación', 'status': 'met'},
                 {'text': 'Enlace expirado', 'given': 'un enlace de recuperación con más de 30 minutos', 'when': 'el usuario lo abre', 'then': 'se rechaza y se ofrece reenviarlo', 'status': 'pending'}],
    'definition_of_ready': [{'text': 'Diseño de la pantalla de recuperación aprobado', 'done': True}, {'text': 'Plantilla de email definida', 'done': False}],
    'definition_of_done': [{'text': 'Pruebas automatizadas pasando', 'done': False}, {'text': 'Documentación de usuario actualizada', 'done': False}],
    'business_rules': 'Un enlace de recuperación solo puede usarse una vez.', 'assumptions': 'El proveedor de email entrega en menos de 1 minuto.',
    'risks': 'Picos de solicitudes podrían saturar el envío de emails.', 'out_of_scope': 'No cubre recuperación por SMS.',
    'story_points': 5, 'depends_on': [],
}
PLACEHOLDER_CASES = [
    {'title': 'Solicitar recuperación con email válido', 'preconditions': 'El usuario tiene una cuenta activa',
     'steps': [{'action': 'Ingresar el email registrado', 'expected': 'Se muestra un mensaje de confirmación'},
               {'action': 'Abrir el enlace recibido', 'expected': 'Se permite definir una nueva contraseña'}],
     'priority': 'high', 'type': 'functional', 'status': 'draft', 'linked_case_id': None},
    {'title': 'Enlace expirado', 'preconditions': 'Pasaron más de 30 minutos desde el envío',
     'steps': [{'action': 'Abrir un enlace vencido', 'expected': 'Se informa que el enlace expiró y se ofrece reenviarlo'}],
     'priority': 'medium', 'type': 'functional', 'status': 'draft', 'linked_case_id': None},
]


STORY_FIELDS = frozenset({
    'as_a', 'i_want', 'so_that', 'story', 'criteria', 'test_cases', 'traceability', 'matrix', 'coverage', 'summary', 'risks',
    'business_rules', 'assumptions', 'out_of_scope', 'business_risks', 'definition_of_ready', 'definition_of_done',
    'story_points', 'dependencies', 'assigned_to', 'content'})
FIELDS = {'story': STORY_FIELDS, 'test_case': frozenset({'preconditions', 'priority', 'type', 'steps', 'test_cases'}),
          'matrix': frozenset({'criteria', 'test_cases', 'traceability', 'matrix', 'coverage', 'summary', 'risks'})}


def _story_status(story: dict) -> str:
    """A story's state in the words its screen uses."""
    return LIFECYCLE_LABELS.get(story.get('lifecycle_status')) \
        or _STORY_STATUS_ES.get(story.get('status'), story.get('status', ''))


def _spec_status(spec: dict) -> str:
    """A test case never run: automated, or its state in the words its screen uses."""
    if spec.get('status') == 'automated' or not spec.get('lifecycle_status'):
        return _SPEC_STATUS_ES.get(spec.get('status'), spec.get('status', ''))
    return LIFECYCLE_LABELS[spec['lifecycle_status']]


def _matrix_rows(ctx):
    rows = []
    for row in ctx['rows']:
        spec, last_run = row['spec'], row.get('last_run')
        story = row.get('story') or ctx['story']
        status = RUN_STATUS_ES.get(last_run['status'], last_run['status']) if last_run else _spec_status(spec)
        rows.append({'story': story['title'] if story else '', 'case': spec['title'],
                     'type': TYPE_ES.get(spec.get('type'), spec.get('type', '')),
                     'priority': PRIORITY_ES.get(spec.get('priority'), spec.get('priority', '')), 'status': status})
    return rows


def _resolve_field(field, ctx):
    """Campos de un reporte de Historia (sola, o agregado en la Matriz de todo el proyecto)."""
    story, stories, rows = ctx['story'], ctx['stories'], ctx['rows']
    all_criteria = (story.get('criteria') or []) if story else [c for s in stories for c in (s.get('criteria') or [])]
    if field in ('as_a', 'i_want', 'so_that'):
        return story.get(field) if story else None
    if field == 'story':
        if not story:
            return None
        return {'title': story['title'], 'as_a': story.get('as_a', ''), 'i_want': story.get('i_want', ''), 'so_that': story.get('so_that', ''),
                'priority': PRIORITY_ES.get(story.get('priority'), story.get('priority', '')),
                'status': _story_status(story)}
    if field == 'criteria':
        if story:
            return story.get('criteria') or []
        return [{'text': f'{s["title"]}: {c["text"]}', 'status': c.get('status', 'pending')} for s in stories for c in (s.get('criteria') or [])]
    if field == 'test_cases':
        return [r['spec'] for r in rows]
    if field in ('traceability', 'matrix'):
        return _matrix_rows(ctx)
    if field == 'coverage':
        return {'total': len(rows), 'automated': sum(1 for r in rows if r.get('automated')),
                'passing': sum(1 for r in rows if r.get('last_run') and r['last_run']['status'] == 'passed')}
    if field == 'summary':
        automated = sum(1 for r in rows if r.get('automated'))
        passing = sum(1 for r in rows if r.get('last_run') and r['last_run']['status'] == 'passed')
        met = sum(1 for c in all_criteria if c.get('status') == 'met')
        quien = f'«{story["title"]}»' if story else f'{len(stories)} historia(s)'
        return f'{quien}: {met}/{len(all_criteria)} criterio(s) cumplido(s), {len(rows)} caso(s) de prueba ({automated} automatizado(s), {passing} pasa(n)).'
    if field == 'risks':   # riesgos CALCULADOS (criterios pendientes + casos automatizados en rojo) — no confundir con 'business_risks' (los que redactó la persona)
        risks = [f'Criterio pendiente: {c["text"] or (c.get("then") or "")}' for c in all_criteria if c.get('status') != 'met']
        for r in rows:
            spec, last_run = r['spec'], r.get('last_run')
            if r.get('automated') and (not last_run or last_run['status'] != 'passed'):
                risks.append(f'Caso automatizado «{spec["title"]}» en estado {last_run["status"] if last_run else "nunca ejecutado"}.')
        return risks
    if field in ('business_rules', 'assumptions', 'out_of_scope'):
        return (story.get(field) or None) if story else None
    if field == 'business_risks':
        return (story.get('risks') or None) if story else None
    if field in ('definition_of_ready', 'definition_of_done'):
        if not story:
            return None
        return [{'text': item['text'], 'status': 'met' if item.get('done') else 'pending'} for item in (story.get(field) or [])]
    if field == 'story_points':
        return str(story.get('story_points')) if story and story.get('story_points') is not None else None
    if field == 'dependencies':
        if not story:
            return None
        return story.get('dependency_titles') or None
    if field == 'assigned_to':
        return (story.get('assigned_to_name') or None) if story else None
    if field == 'content':
        return (story.get('content') or None) if story else None
    return None   # preconditions/expected/given/when/then: no modelados a nivel de Historia


def _resolve_test_case_field(field, record):
    """Campos de la vista previa de una plantilla de ENTRADA que aplica a Caso de prueba (p. ej. ISTQB)."""
    if field == 'preconditions':
        return record.get('preconditions') or None
    if field == 'priority':
        return PRIORITY_ES.get(record.get('priority'), record.get('priority', ''))
    if field == 'type':
        return TYPE_ES.get(record.get('type'), record.get('type', ''))
    if field == 'steps':
        return [s.get('action', '') for s in (record.get('steps') or [])]
    if field == 'expected':
        return [s.get('expected', '') for s in (record.get('steps') or [])]
    return None


def _resolve_test_case_report_field(field, spec):
    """Campos de un reporte de UN Caso de prueba suelto (visor interactivo) — 'steps'/'test_cases' reusan la
    misma forma (lista de un test-case-dict) que ya sabe dibujar _render_content_html/_markdown/_docx."""
    if field == 'preconditions':
        return spec.get('preconditions') or None
    if field == 'priority':
        return PRIORITY_ES.get(spec.get('priority'), spec.get('priority', ''))
    if field == 'type':
        return TYPE_ES.get(spec.get('type'), spec.get('type', ''))
    if field in ('steps', 'test_cases'):
        return [spec] if (spec.get('steps') or spec.get('preconditions')) else []
    return None


def _judged(story: dict, rows: list[dict]) -> dict:
    """The story with each criterion met or not: it is when what verifies it ran and all of it passed."""
    def met(criterion_id) -> bool:
        covering = [r for r in rows if criterion_id in (r['spec'].get('criteria_ids') or ())]
        return bool(covering) and all((r.get('last_run') or {}).get('status') == 'passed' for r in covering)
    return {**story, 'criteria': [{**c, 'status': 'met' if met(c.get('id')) else 'pending'}
                                  for c in story.get('criteria') or []]}


def _example_rows() -> list[dict]:
    return [{'spec': case, 'last_run': None} for case in PLACEHOLDER_CASES]


def _report(kind: str, title: str, body, resolve, custom_fields, name: str, generated_at: str, sample: bool = False,
            field_types: dict | None = None) -> dict:
    return {'format': FORMAT, 'kind': kind, 'title': title, 'generated_at': generated_at, 'sample': sample,
            'template_name': name, 'sections': rendering.build_sections(body, resolve, custom_fields, field_types)}


def of_story(story: dict | None, rows: list[dict], body=None, name: str = '', *, generated_at: str,
             field_types: dict | None = None) -> dict:
    sample = story is None
    source = PLACEHOLDER_STORY if sample else _judged(story, rows)
    found = {'story': source, 'stories': [source], 'rows': _example_rows() if sample else rows}
    return _report('story', source['title'], body or DEFAULT_BODIES['story'], lambda f: _resolve_field(f, found),
                   source.get('custom_fields'), name or DEFAULT_NAMES['story'], generated_at, sample, field_types)


def of_matrix(stories: list[dict], rows: list[dict], body=None, name: str = '', *, generated_at: str) -> dict:
    """Every requirement of the project: a schema's own field has no single record to be read from, so it stays out."""
    judged = [_judged(s, [r for r in rows if (r.get('story') or {}).get('id') == s['id']]) for s in stories]
    found = {'story': None, 'stories': judged, 'rows': rows}
    return _report('matrix', 'Matriz de trazabilidad', body or DEFAULT_BODIES['matrix'],
                   lambda f: _resolve_field(f, found), None, name or DEFAULT_NAMES['matrix'], generated_at)


def of_test_case(spec: dict | None, body=None, name: str = '', *, generated_at: str,
                 field_types: dict | None = None) -> dict:
    sample = spec is None
    source = PLACEHOLDER_CASES[0] if sample else spec
    return _report('test_case', source['title'], body or DEFAULT_BODIES['test_case'],
                   lambda f: _resolve_test_case_report_field(f, source), source.get('custom_fields'),
                   name or DEFAULT_NAMES['test_case'], generated_at, sample, field_types)


def _example_values(body) -> dict:
    """An example for each field the template itself declares, so its preview shows where everything goes."""
    examples = {}
    for node in body or []:
        node = node if isinstance(node, dict) else {}
        examples.update(_example_values(node.get('children')))
        attributes = node.get('attributes', node)
        label = attributes.get('label') or attributes.get('field_key') or 'campo'
        kind = attributes.get('field_type')
        if kind in ('text', 'textarea'):
            value = f'Ejemplo de «{label}»'
        elif kind == 'radio':
            value = next(iter(attributes.get('options') or []), None)
        elif kind in ('list', 'checklist'):
            value = [{'text': 'Primer elemento', 'done': True}, {'text': 'Segundo elemento', 'done': False}]
        elif kind == 'bullet_list':
            value = ['Primer elemento', 'Segundo elemento']
        elif kind == 'table':
            value = {'headers': ['Columna 1', 'Columna 2'], 'rows': [['Valor', 'Valor']]}
        else:
            value = None   # an image or an attachment: there is no file to show
        examples[attributes.get('field_key') or ''] = value
    return examples


def _resolve_example(field, resolve, record):
    """What a report knows how to resolve, or the plain value the example record has."""
    value = resolve(field)
    if value is None and isinstance(record.get(field), str):
        value = {'priority': PRIORITY_ES, 'status': _STORY_STATUS_ES}.get(field, {}).get(record[field], record[field])
    return value


def preview(applies_to: str, body, name: str, *, generated_at: str) -> dict:
    """A template (of capture or of output) with example data."""
    examples = _example_values(body)
    if applies_to == 'test_case':
        record = PLACEHOLDER_CASES[0]
        return _report('test_case', record['title'], body,
                       lambda f: _resolve_example(f, lambda k: _resolve_test_case_field(k, record), record), examples, name,
                       generated_at, True)
    if applies_to == 'user_story':
        found = {'story': PLACEHOLDER_STORY, 'stories': [PLACEHOLDER_STORY], 'rows': _example_rows()}
        return _report('user_story', PLACEHOLDER_STORY['title'], body,
                       lambda f: _resolve_example(f, lambda k: _resolve_field(k, found), PLACEHOLDER_STORY), examples, name,
                       generated_at, True)
    return of_story(None, [], body, name, generated_at=generated_at)


# --------------------------------------------------------------------------- what is being written (CR-31)

def criteria_list(criteria) -> dict | None:
    """Acceptance criteria as a list, without saying whether they are met."""
    def said(c: dict) -> str:
        gherkin = ', '.join(f'{word} {c[k]}' for word, k in (('Dado', 'given'), ('cuando', 'when'), ('entonces', 'then')) if c.get(k))
        return ' — '.join(part for part in (c.get('code'), c.get('text'), gherkin) if part)
    items = [text for text in map(said, criteria or []) if text]
    return {'kind': 'blocks', 'items': [rd.bullet_list(items)]} if items else None


def step_table(steps) -> dict | None:
    rows = [[str(n), s.get('action') or '', s.get('expected') or ''] for n, s in enumerate(steps or [], 1)
            if s.get('action') or s.get('expected')]
    return {'kind': 'table', 'columns': ['#', 'Paso', 'Resultado esperado'], 'rows': rows} if rows else None


def _written(value):
    """The value of a field of the schema, in a shape the report draws."""
    if isinstance(value, bool):
        return 'Sí' if value else 'No'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list) and value and all(isinstance(v, dict) and 'text' in v for v in value):
        return [{'text': v['text'], 'status': 'met' if v.get('done') else 'pending'} for v in value]
    if isinstance(value, dict) and value.get('filename'):
        return value['filename']
    if isinstance(value, dict) or (isinstance(value, list) and not all(isinstance(v, str) for v in value)):
        return {'kind': 'blocks', 'items': [rd.code(json.dumps(value, ensure_ascii=False, indent=2), 'json')]} if value else None
    return value or None


def sections_of(body, values: dict, known: dict) -> list:
    """The sections of a capture layout with what is written: `known`, what its core fields say; `values`, the schema's."""
    def resolve(key):
        return known[key] if key in known else _written(values.get(key))
    return rendering.build_sections(body, resolve, values)


def essentials(kind: str) -> list:
    """What is drawn of something whose schema has no layout."""
    return [{'id': key, 'kind': 'FIELD', 'children': [], 'attributes': {'field_key': key}}
            for key in (('content', 'criteria') if kind == 'story' else ('preconditions', 'steps'))]


def fields_placed(elements, keys) -> list:
    """The elements of those fields in a capture layout, wherever they are."""
    found = []
    for element in elements or []:
        if element.get('kind') == 'FIELD' and (element.get('attributes') or {}).get('field_key') in keys:
            found.append(element)
        found += fields_placed(element.get('children'), keys)
    return found


def drafted(sections: list, about: tuple[str, list] | None, file_path=lambda ref: None) -> list:
    """The blocks of what is being written. `about`: (label, sections) of what it refers to, before it."""
    first = [{'kind': 'group', 'label': about[0], 'width': 'full', 'children': about[1]}] if about else []
    return rendering.sections_to_blocks([*first, *sections], file_path=file_path)


# --------------------------------------------------------------------------- reading them

def pages(data: dict, file_path=lambda ref: None) -> list[dict]:
    """The report to be read on a screen: {label, blocks}, the document first and then each of the sections its
    template shows apart (`as_tab`)."""
    apart = [s for s in data['sections'] if s['kind'] == 'group' and s.get('as_tab')]
    rest = [s for s in data['sections'] if s not in apart]
    return [{'label': 'Documento', 'blocks': rendering.sections_to_blocks(rest, file_path=file_path)}] + \
        [{'label': s['label'] or f'Sección {n}', 'blocks': rendering.sections_to_blocks(s['children'], file_path=file_path)}
         for n, s in enumerate(apart, 1)]


def document(data: dict, file_path=lambda ref: None) -> dict:
    """The report as a document of blocks, for any renderer."""
    blocks = [rd.text('Vista previa con datos de ejemplo — no corresponde a un registro real.')] if data.get('sample') else []
    return rd.doc(data['title'], blocks + rendering.sections_to_blocks(data['sections'], file_path=file_path),
                  meta=f'Plantilla: {data["template_name"]} · generado {rendering.local_time(data["generated_at"])}')
