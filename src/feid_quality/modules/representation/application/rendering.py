"""The one document engine (E5.3): an `Element` tree (header, body, footer of a `DocumentTemplate`) to the blocks of
`domain.document_blocks`, which `infrastructure.renderers.render` turns into HTML, Markdown, PDF and Word.

It replaces the three engines of the v1 (`report_tree.py` for the classic output templates, `domain_render.py` and
the Designer's own `layout_to_blocks`), keeping what each did:

- Layout mode (the Designer's elements): CONTAINER rows/columns, TEXT, LINE, TABLE, IMAGE, LIST, CHECKLIST and the
  data elements FIELD, REPEAT and RELATED. Priority for every data element: real data of the chosen record ->
  the element's own example (`element_data`) -> placeholder; a section is never left empty while designing.
- Section mode (`attributes.section`, the classic templates): each FIELD is a heading plus its resolved content,
  CONTAINERs are headed groups, and a section with nothing to show is left out of a real document.

It knows nothing about stories, test cases or runs: their data comes through a `Resolver`, which the owner of the
data supplies (today the v1, through `app/domain_resolve.py`)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
from typing import Any, Callable, Protocol

from feid_quality.shared_kernel.widget_values import validate_custom_value  # noqa: F401  (re-exported)

from ..domain import document_blocks as rd

LOREM = 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.'
_WIDTH_TO_COL_SPAN = {'half': 6, 'full': 12}
_TYPE_ES = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
_SPEC_STATUS_ES = {'draft': 'Borrador', 'ready': 'Listo', 'automated': 'Automatizado'}
_PRIORITY_ES = {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'Crítica'}
_EXPANSION_DIVIDER = {'orientation': 'horizontal', 'thickness': 1, 'color': '#e5e7eb'}


class Resolver(Protocol):
    """Where the data of a document comes from. Every method may answer None: "no real data here"."""
    def field(self, field_key: str | None, source: str | None, record: dict | None, row: list | None = None,
              column_index: int | None = None) -> str | None: ...
    def related_field(self, field_key: str | None, related: dict | None) -> str | None: ...
    def custom_value(self, record: dict | None, field_key: str | None) -> Any: ...
    def table_field(self, field_key: str | None, record: dict | None) -> dict | None: ...
    def repeat_rows(self, field_key: str | None, record: dict | None) -> list | None: ...
    def related_rows(self, target: str | None, record: dict | None) -> list | None: ...
    def listing_rows(self, columns: list, target: str | None, project_id: str | None) -> list | None: ...
    def file_path(self, file_ref: dict) -> str | None: ...


class NoData:
    """A resolver with no data at all: designing, or previewing without a chosen record."""
    def field(self, *args, **kwargs): return None
    def related_field(self, *args): return None
    def custom_value(self, *args): return None
    def table_field(self, *args): return None
    def repeat_rows(self, *args): return None
    def related_rows(self, *args): return None
    def listing_rows(self, *args): return None
    def file_path(self, file_ref): return None


# --------------------------------------------------------------------------- 12-column grid

def col_span(node: dict) -> int:
    """`col_span` (1-12) of an element (or a v1 node); derived from `width` when not declared."""
    attributes = node.get('attributes', node)
    return attributes.get('col_span') or _WIDTH_TO_COL_SPAN.get(attributes.get('width', 'full'), 12)


def pack_grid_rows(nodes, columns: int = 12) -> list[list]:
    """Siblings packed in rows of `columns`: one that does not fit what is left starts a new row."""
    rows, row, used = [], [], 0
    for node in nodes:
        span = min(col_span(node), columns)
        if row and used + span > columns:
            rows.append(row)
            row, used = [], 0
        row.append(node)
        used += span
    if row:
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- content of a field

def file_url(value: dict) -> str:
    return f'/evidence/{value["id"]}/{value["id"]}-{value["filename"]}'


def local_time(iso: str) -> str:
    """A moment as whoever reads the document keeps it."""
    return dt.datetime.fromisoformat(iso).astimezone().strftime('%Y-%m-%d %H:%M')


def content_to_blocks(content, field_type=None, file_path: Callable[[dict], str | None] = lambda ref: None) -> list:
    if content is None:
        return [rd.text('No aplica a este documento.')]
    if field_type in ('text', 'textarea'):
        return [rd.text(content if content else '—')]
    if field_type in ('list', 'checklist'):
        return [rd.checks([{'label': (it.get('text') or '(vacío)') if isinstance(it, dict) else str(it),
                            'ok': bool(it.get('done')) if isinstance(it, dict) else False} for it in content])]
    if field_type == 'bullet_list':
        return [rd.bullet_list([str(it) for it in content])]
    if field_type == 'table':
        return [rd.table(content.get('headers') or [], content.get('rows') or [])]
    if field_type == 'image':
        return [rd.file(file_url(content), content.get('filename', ''), image=True, path=file_path(content))]
    if field_type == 'attachment':
        return [rd.file(file_url(content), content.get('filename', ''), note=f'({content.get("size", 0)} bytes)')]
    if field_type == 'radio':
        return [rd.text(content)]
    if field_type:
        return [rd.text('(sin datos)')]
    # report fields (field_type None): shapes tagged with 'kind' first (Suite/Case/Evidence) …
    if isinstance(content, dict) and 'kind' in content:
        if content['kind'] == 'badge':
            return [rd.badge(content['label'], content['color'])]
        if content['kind'] == 'cards':
            return [rd.cards(content['items'])]
        if content['kind'] == 'trend_svg':
            blocks = [rd.svg(content['markup'])]
            if content.get('caption'):
                blocks.append(rd.text(content['caption']))
            return blocks
        if content['kind'] == 'table':
            return [rd.table(content['columns'], content['rows'])]
        if content['kind'] == 'blocks':
            return list(content['items'])
    # … then the shapes of the specification reports (story, coverage, test cases, criteria, matrix), by shape
    if isinstance(content, str):
        return [rd.text(content or '—')]
    if isinstance(content, dict) and 'as_a' in content:
        return [rd.text(content['title']),
                rd.kv([('Como', content['as_a']), ('Quiero', content['i_want']), ('Para', content['so_that']),
                      ('Prioridad', content['priority']), ('Estado', content['status'])])]
    if isinstance(content, dict) and 'total' in content:
        return [rd.cards([{'value': content['total'], 'label': 'Casos de prueba'},
                          {'value': content['automated'], 'label': 'Automatizados'},
                          {'value': content['passing'], 'label': 'Pasan'}])]
    if isinstance(content, list) and not content:
        return [rd.text('Ninguno.')]
    if isinstance(content, list) and 'steps' in content[0]:
        blocks = []
        for tc in content:
            blocks.append(rd.text(f'{tc["title"]} — {_TYPE_ES.get(tc.get("type"), "")}/'
                                  f'{_PRIORITY_ES.get(tc.get("priority"), "")}/{_SPEC_STATUS_ES.get(tc.get("status"), "")}'))
            if tc.get('preconditions'):
                blocks.append(rd.text(f'Precondición: {tc["preconditions"]}'))
            steps = tc.get('steps') or []
            blocks.append(rd.bullet_list([f'{s.get("action", "")} → {s.get("expected", "")}' for s in steps], ordered=True)
                          if steps else rd.text('Sin pasos.'))
        return blocks
    if isinstance(content, list) and 'status' in content[0] and 'text' in content[0]:
        def note(c):
            if c.get('given') or c.get('when') or c.get('then'):
                return f'Dado {c.get("given", "")}, cuando {c.get("when", "")}, entonces {c.get("then", "")}'
            return None
        return [rd.checks([{'label': c.get('text') or '(sin resumen)', 'ok': c.get('status') == 'met', 'note': note(c)}
                           for c in content])]
    if isinstance(content, list) and isinstance(content[0], str):
        return [rd.bullet_list(content)]
    if isinstance(content, list) and 'case' in content[0]:
        return [rd.table(['Historia', 'Caso de prueba', 'Tipo', 'Prioridad', 'Estado'],
                         [[r['story'], r['case'], r['type'], r['priority'], r['status']] for r in content])]
    return [rd.code(json.dumps(content, ensure_ascii=False, indent=2), 'json')]


# --------------------------------------------------------------------------- section mode (classic templates)

def _is_empty(content) -> bool:
    return content is None or content == '' or content == []


_STATIC = ('text', 'line', 'table', 'image', 'list', 'checklist')   # what says the same for every record


def is_own_field(attributes: dict) -> bool:
    """A field of the record's schema, not one the report knows: the Designer says it, or it declares its widget."""
    source = attributes.get('source')
    return source in ('template', 'manual') if source else attributes.get('field_type') is not None


def build_sections(nodes, resolve_known: Callable[[str], Any], custom_fields: dict | None,
                   field_types: dict | None = None) -> list:
    """The section tree of a report: a field the report knows is resolved (`resolve_known`), one of the record's schema
    reads `custom_fields` (`field_types`: the widgets its schemas declare). Empty sections, and groups left without
    any, are omitted. Accepts `Element` dicts or v1 nodes (`{'kind': 'group'|'field', …}`)."""
    sections = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        attributes = node.get('attributes', node)
        kind = (node.get('kind') or '').lower()
        if kind in ('group', 'container'):
            children = build_sections(node.get('children') or [], resolve_known, custom_fields, field_types)
            if children:
                sections.append({'kind': 'group', 'label': attributes.get('label') or '',
                                 'width': attributes.get('width', 'full'), 'col_span': attributes.get('col_span'),
                                 'as_tab': bool(attributes.get('as_tab')), 'direction': attributes.get('direction'),
                                 'background': attributes.get('background'), 'border': bool(attributes.get('border')),
                                 'gap': attributes.get('gap'), 'children': children})
            continue
        if kind in _STATIC and not (kind == 'table' and attributes.get('mode') in ('field', 'listing')):
            sections.append({'kind': 'static', 'col_span': attributes.get('col_span'), 'element': node})
            continue
        if kind in ('repeat', 'related') or (kind == 'table'):
            continue                      # they need one record of their own: only a visual design has it
        field_key = attributes.get('field_key') or attributes.get('field') or ''
        own = is_own_field(attributes)
        field_type = ((field_types or {}).get(field_key) if attributes.get('source') == 'template' else None) \
            or attributes.get('field_type') or 'text' if own else None
        content = validate_custom_value((custom_fields or {}).get(field_key), field_type) if own else resolve_known(field_key)
        if _is_empty(content):
            continue
        sections.append({'kind': 'field', 'field': field_key, 'label': attributes.get('label') or field_key or '',
                         'width': attributes.get('width', 'full'), 'col_span': attributes.get('col_span'),
                         'field_type': field_type, 'content': content})
    return sections


def sections_to_blocks(sections, level: int = 2, file_path=lambda ref: None) -> list:
    blocks = []
    for row in pack_grid_rows(sections):
        if len(row) == 1:
            blocks += _section_to_blocks(row[0], level, file_path)
        else:
            blocks.append(rd.row([{'span': col_span(s), 'children': _section_to_blocks(s, level, file_path)} for s in row]))
    return blocks


class _Files(NoData):
    def __init__(self, file_path) -> None:
        self.file_path = file_path


def _section_to_blocks(section, level, file_path) -> list:
    if section['kind'] == 'static':
        return [_element_block(section['element'], RenderContext(resolver=_Files(file_path)))]
    if section['kind'] == 'group':
        blocks = [rd.heading(section['label'], level=level)] if section['label'] else []
        look = {'background': section.get('background'), 'border': section.get('border')}
        if section.get('direction') == 'row':
            cells = [{'span': col_span(s), 'children': _section_to_blocks(s, level + 1, file_path)} for s in section['children']]
            gap = section.get('gap')
            return blocks + [rd.row(cells, **look, gap=16 if gap is None else gap)]
        inner = sections_to_blocks(section['children'], level + 1, file_path)
        return blocks + ([rd.group(inner, **look)] if any(look.values()) else inner)
    return [rd.heading(section['label'], level=level)] + content_to_blocks(section['content'], section['field_type'], file_path)


# --------------------------------------------------------------------------- layout mode (Designer elements)

@dataclasses.dataclass(frozen=True)
class RenderContext:
    """Threaded through the recursion: the document-wide record/project/target, and the current expansion
    (`row` of a REPEAT, `related` of a RELATED) when inside one."""
    resolver: Resolver = dataclasses.field(default_factory=NoData)
    record: dict | None = None
    project_id: str | None = None
    target: str | None = None
    field_types: dict | None = None
    row: list | None = None
    related: dict | None = None


def elements_to_blocks(elements, ctx: RenderContext | None = None) -> list:
    """Siblings packed in a 12-column grid, then each element to its block."""
    ctx = ctx or RenderContext()
    blocks = []
    for row in pack_grid_rows(elements or []):
        if len(row) == 1:
            blocks.append(_element_block(row[0], ctx))
        else:
            blocks.append(rd.row([{'span': col_span(e), 'children': [_element_block(e, ctx)]} for e in row]))
    return blocks


def document_to_doc(document, ctx: RenderContext | None = None) -> dict:
    """Header, body and footer as one flow of blocks (paging is the PDF exporter's job)."""
    get = (lambda k: document.get(k)) if isinstance(document, dict) else (lambda k: getattr(document, k))
    blocks = []
    for region in ('header', 'body', 'footer'):
        blocks += elements_to_blocks(list(get(region) or []), ctx)
    return rd.doc(get('name'), blocks)


def _element_block(element: dict, ctx: RenderContext) -> dict:
    attrs = element.get('attributes') or {}
    kind = (element.get('kind') or '').upper()
    if kind == 'CONTAINER':
        children = element.get('children') or []
        if attrs.get('direction') == 'row':
            cells = [{'span': col_span(c), 'children': [_element_block(c, ctx)]} for c in children]
            return rd.row(cells, background=attrs.get('background'), border=bool(attrs.get('border')), gap=attrs.get('gap', 16))
        return rd.group(elements_to_blocks(children, ctx), background=attrs.get('background'), border=bool(attrs.get('border')))
    if kind == 'LINE':
        return rd.divider(attrs.get('orientation', 'horizontal'), attrs.get('thickness', 1), attrs.get('color', '#d1d5db'))
    if kind == 'TABLE':
        return _table_block(attrs, ctx)
    if kind == 'TEXT':
        value = attrs.get('value') or ''
        return rd.heading(value, attrs.get('level', 2)) if attrs.get('heading') else rd.text(value)
    if kind == 'IMAGE':
        file_ref = attrs.get('file')
        if file_ref:
            return rd.file(file_url(file_ref), attrs.get('label') or file_ref['filename'], image=True,
                           path=ctx.resolver.file_path(file_ref))
        return rd.text(f'[{attrs.get("label") or "Imagen"} -- sin subir]')
    if kind == 'LIST':
        return rd.bullet_list(attrs.get('items') or [], ordered=bool(attrs.get('ordered')))
    if kind == 'CHECKLIST':
        return rd.checks([{'label': i['label'], 'ok': bool(i.get('checked'))} for i in (attrs.get('items') or [])])
    if kind == 'REPEAT':
        return _expansion(element, ctx, ctx.resolver.repeat_rows(attrs.get('field_key'), ctx.record), 'row')
    if kind == 'RELATED':
        return _expansion(element, ctx, ctx.resolver.related_rows(ctx.target, ctx.record), 'related')
    if kind == 'FIELD':
        return _field_block(attrs, ctx)
    raise TypeError(f'Elemento sin render: {kind}')


def _expansion(element: dict, ctx: RenderContext, rows, mode: str) -> dict:
    """REPEAT clones its children once per real row (or example row); RELATED once per related record."""
    children = element.get('children') or []
    if not rows:
        example = (element.get('attributes') or {}).get('element_data')
        headers = example.get('headers') if isinstance(example, dict) else None
        example_rows = example.get('rows') if isinstance(example, dict) else None
        if mode == 'row':
            rows = example_rows
        elif headers and example_rows:
            rows = [{'spec': dict(zip(headers, cells))} for cells in example_rows]
    if not rows:
        return rd.group(elements_to_blocks(children, ctx))
    blocks = []
    for i, item in enumerate(rows):
        if i:
            blocks.append(rd.divider(**_EXPANSION_DIVIDER))
        inner = dataclasses.replace(ctx, row=item) if mode == 'row' else dataclasses.replace(ctx, related=item)
        blocks += elements_to_blocks(children, inner)
    return rd.group(blocks)


def _table_block(attrs: dict, ctx: RenderContext) -> dict:
    mode = attrs.get('mode')
    if mode == 'field':
        real = ctx.resolver.table_field(attrs.get('field_key'), ctx.record)
        if real:
            return rd.table(real['headers'], real.get('rows') or [])
        example = attrs.get('element_data')
        if isinstance(example, dict) and example.get('headers'):
            return rd.table(example['headers'], example.get('rows') or [])
        label = attrs.get('label') or attrs.get('field_key') or 'Tabla'
        return rd.table([label, label], [])
    if mode == 'listing':
        columns = attrs.get('columns') or []
        labels = [c['label'] for c in columns] or ['Columna']
        if ctx.target and ctx.project_id:
            return rd.table(labels, ctx.resolver.listing_rows(columns, ctx.target, ctx.project_id) or [])
        example = attrs.get('element_data')
        if isinstance(example, dict) and example.get('rows'):
            return rd.table(labels, example['rows'])
        return rd.table(labels, [])
    return rd.table(attrs.get('headers') or [], attrs.get('rows') or [])


def _field_block(attrs: dict, ctx: RenderContext) -> dict:
    field_type = attrs.get('field_type') or 'text'
    field_key = attrs.get('field_key')
    source = attrs.get('source')
    plain = None
    if source == 'row':
        plain = ctx.resolver.field(field_key, 'row', None, row=ctx.row, column_index=attrs.get('column_index'))
    elif source == 'related':
        if field_key == 'steps':
            steps = (ctx.related or {}).get('spec', {}).get('steps') or []
            if steps:
                return rd.bullet_list([f'{s.get("action", "")} → {s.get("expected", "")}' for s in steps], ordered=True)
        else:
            plain = ctx.resolver.related_field(field_key, ctx.related)
    elif source in ('manual', 'template'):
        declared = field_type if source == 'manual' else (ctx.field_types or {}).get(field_key)
        if source == 'manual' or (declared and declared not in ('text', 'textarea')):
            value = validate_custom_value(ctx.resolver.custom_value(ctx.record, field_key), declared)
            if value is not None:
                return rd.group(content_to_blocks(value, declared, ctx.resolver.file_path))
        else:
            plain = ctx.resolver.field(field_key, source, ctx.record)
    else:   # 'fixed' or no source
        plain = ctx.resolver.field(field_key, source, ctx.record)
    if plain is not None:
        return rd.text(plain)
    if attrs.get('element_data') is not None:
        return rd.group(content_to_blocks(attrs['element_data'], field_type, ctx.resolver.file_path))
    return rd.text(LOREM)


# --------------------------------------------------------------------------- data photo (E5.4, option A)

class SnapshotResolver:
    """Resolves fields from a photo of the data the host supplies (moved from the v1 `domain_resolve.py`):

    - `record`: the chosen record as a flat dict (custom values under `custom_fields`);
    - `related`: its related rows, each `{'spec': {...}, 'last_run': {...} | None}` (a story's test cases);
    - `records`: every record of the project for a listing table.

    `representation` never learns where the photo came from."""

    def __init__(self, record: dict | None = None, related: list | None = None, records: list | None = None,
                 file_path: Callable[[dict], str | None] | None = None) -> None:
        self.record, self.related, self.records = record, related, records
        self._file_path = file_path

    def field(self, field_key, source, record, row=None, column_index=None):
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

    def related_field(self, field_key, related):
        if related is None or not field_key:
            return None
        if field_key in ('_last_run_status', '_last_run_at'):
            last_run = related.get('last_run')
            if not last_run:
                return 'Sin corridas'
            if field_key == '_last_run_status':
                return {'passed': 'Aprobado', 'failed': 'Fallido', 'error': 'Error'}.get(last_run.get('status'),
                                                                                         last_run.get('status'))
            return last_run.get('started_at') or 'Sin corridas'
        value = (related.get('spec') or {}).get(field_key)
        if isinstance(value, (list, dict)) or value in (None, ''):
            return None
        return str(value)

    def custom_value(self, record, field_key):
        return (record.get('custom_fields') or {}).get(field_key) if record else None

    def table_field(self, field_key, record):
        if record is None or not field_key:
            return None
        value = (record.get('custom_fields') or {}).get(field_key)
        if isinstance(value, dict) and isinstance(value.get('headers'), list) and value['headers']:
            return value
        return None

    def repeat_rows(self, field_key, record):
        table = self.table_field(field_key, record)
        return table.get('rows') if table else None

    def related_rows(self, target, record):
        return self.related or None

    def listing_cell(self, column: dict, record: dict):
        if column.get('source') == 'manual':
            field_type = column.get('field_type') or 'text'
            value = validate_custom_value((record.get('custom_fields') or {}).get(column.get('field_key')), field_type)
            if value is None:
                value = column.get('example')
            if value is None:
                return None
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return self.field(column.get('field_key'), column.get('source'), record)

    def listing_rows(self, columns, target, project_id):
        return [[self.listing_cell(c, r) or '—' for c in columns] for r in self.records or []]

    def file_path(self, file_ref):
        return self._file_path(file_ref) if self._file_path else None
