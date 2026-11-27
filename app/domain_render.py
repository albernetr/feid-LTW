"""Renders a Template's content (`Region` -> `Element` tree) into `report_doc.py` blocks -- the SAME block
system every other report already uses (`report_render.py` turns them into HTML/Markdown/PDF/DOCX).

Grounded against the REAL legacy attribute shapes (`app/pages/report_designer.py`'s `_new_node`/
`_node_to_block`): the first version of this module assumed idealized attribute names (`elementData`,
`backgroundColor`, ...) invented in the abstract, before anything real flowed through the legacy<->`Element`
adapter (`app/domain_bootstrap.py`'s `element_from_legacy_node`, which stores the RAW legacy dict as
`Element.attributes`, lossless). Those names didn't match reality, so this rewrite reads the REAL ones
(`value`, `background`, `headers`/`rows`, `file`, `items`, `source`, ...) directly -- same criterion used
everywhere else this session once real data showed a mismatch: correct the model, don't force reality to
fit an earlier guess.

A `Source` resolver NOW exists (`domain_resolve.py`) but stays external to this module's render logic the
same way `docs/design/plantillas-dominio.md` always intended: `domain_render.py` calls it FIRST, and only
falls back to `elementData`/lorem ipsum/an empty table when there's no `record` chosen, or the record has no
value for that field -- same fallback `report_designer.py`'s own (now-unused) `_node_to_block` used whenever
no preview record was chosen, which stays the common case (designing a report before any real data exists).
`elementData` ("valor de ejemplo") is NOT exclusive to a single-value `FIELD`: it's whatever shape the
component needs to validate its own rendering -- a dict/list/complex json for TABLE/REPEAT/RELATED/
TABLE-listing, a scalar for a plain FIELD -- so every one of these kinds reads its own `element_data` before
falling back to the no-data placeholder, same priority everywhere: real data -> `element_data` -> lorem/
empty, never an empty/hidden section. For `REPEAT`/`RELATED`/`TABLE` (mode `listing`), `element_data` is
shaped `{'headers': [...], 'rows': [[...], ...]}` (reusing the same table-editor widget as `TABLE` mode
`field`): each row simulates one expansion -- `REPEAT` threads it as `row` context to nested `FIELD`s with
`source == 'row'` (`column_index` into that row); `RELATED` threads `dict(zip(headers, row))` as `related`
context to nested `FIELD`s with `source == 'related'`; `TABLE` mode `listing` uses the rows directly as the
rendered table's rows. Real data threads through the exact same `row`/`related` mechanism (a real table
field's rows, or a real `core.story_coverage` row, are the same shape as the simulated ones), via a single
`RenderContext` carried through the recursion instead of a pile of loose parameters."""
from __future__ import annotations

import dataclasses
from typing import List, Optional

from . import core, domain_resolve, report_doc as rd, report_tree
from feid_quality.modules.representation.domain.element import Element, ElementKind, ElementSlot
from feid_quality.modules.representation.domain.region import Region

_LOREM = 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.'


@dataclasses.dataclass(frozen=True, kw_only=True)
class RenderContext:
    """Todo lo que el resolutor de `Source` (`domain_resolve.py`) necesita, hilado por la recursión en vez de
    una pila de parámetros sueltos. `record`/`project_id`/`applies_to`/`field_types` son del documento entero
    (el registro elegido para previsualizar, y el proyecto/tipo del DISEÑO -- no cambian bajando el árbol);
    `row`/`related` SÍ cambian: son el contexto de la expansión en curso (real o de ejemplo) que un
    `REPEAT`/`RELATED` ancestro está clonando, `None` fuera de uno."""
    record: Optional[dict] = None
    project_id: Optional[str] = None
    applies_to: Optional[str] = None
    field_types: Optional[dict] = None
    row: Optional[list] = None
    related: Optional[dict] = None

    def with_row(self, row: list) -> 'RenderContext':
        return dataclasses.replace(self, row=row)

    def with_related(self, related: dict) -> 'RenderContext':
        return dataclasses.replace(self, related=related)


def region_to_blocks(region: Optional[Region], record: Optional[dict] = None, project_id: Optional[str] = None,
                      applies_to: Optional[str] = None, field_types: Optional[dict] = None) -> List[dict]:
    if region is None:
        return []
    ctx = RenderContext(record=record, project_id=project_id, applies_to=applies_to, field_types=field_types)
    return _slots_to_blocks(region.children, ctx)


def template_to_doc(template, record: Optional[dict] = None, project_id: Optional[str] = None,
                     applies_to: Optional[str] = None, field_types: Optional[dict] = None) -> dict:
    """El documento completo -- Encabezado/Cuerpo/Pie concatenados en un solo flujo de bloques (header/footer
    son opcionales -- `None` cuando la Template genuinamente no tiene). No pagina de verdad (eso es trabajo
    del exportador PDF, no de este renderer) -- para un preview/contraste alcanza. `record`/`project_id`/
    `applies_to`/`field_types`: ver `RenderContext` -- el mismo registro elegido resuelve Encabezado/Cuerpo/
    Pie por igual."""
    blocks = (region_to_blocks(template.header, record, project_id, applies_to, field_types)
              + region_to_blocks(template.body, record, project_id, applies_to, field_types)
              + region_to_blocks(template.footer, record, project_id, applies_to, field_types))
    return rd.doc(template.name, blocks)


def _file_url(file_ref: dict) -> str:
    return f'/evidence/{file_ref["id"]}/{file_ref["id"]}-{file_ref["filename"]}'


def _slots_to_blocks(slots: List[ElementSlot], ctx: Optional[RenderContext] = None) -> List[dict]:
    """Empaqueta HERMANOS en filas de 12 columnas (`core.pack_grid_rows` -- el mismo motor que ya usan
    `report_tree.py`/el editor de Plantillas/`report_designer.py`), igual que antes. `ctx` se hila tal cual a
    cada hijo, nunca se origina acá -- `None` (sin registro de previsualización ni proyecto) es el valor por
    defecto, mismo comportamiento que antes de que existiera el resolutor."""
    ctx = ctx or RenderContext()
    ordered = sorted(slots, key=lambda s: s.order)
    proxies = [{'col_span': s.element.attributes.get('col_span', 12), '_slot': s} for s in ordered]
    blocks = []
    for row_proxies in core.pack_grid_rows(proxies):
        if len(row_proxies) == 1:
            blocks.append(_element_to_block(row_proxies[0]['_slot'].element, ctx))
        else:
            cells = [{'span': core.node_col_span(p), 'children': [_element_to_block(p['_slot'].element, ctx)]} for p in row_proxies]
            blocks.append(rd.row(cells))
    return blocks


def _element_to_block(element: Element, ctx: RenderContext) -> dict:
    attrs = element.attributes
    kind = element.kind
    if kind == ElementKind.CONTAINER:
        children = sorted(element.children, key=lambda s: s.order)
        if attrs.get('direction') == 'row':
            cells = [{'span': c.element.attributes.get('col_span', 12), 'children': [_element_to_block(c.element, ctx)]} for c in children]
            return rd.row(cells, background=attrs.get('background'), border=bool(attrs.get('border')), gap=attrs.get('gap', 16))
        return rd.group(_slots_to_blocks(element.children, ctx), background=attrs.get('background'), border=bool(attrs.get('border')))
    if kind == ElementKind.LINE:
        return rd.divider(attrs.get('orientation', 'horizontal'), attrs.get('thickness', 1), attrs.get('color', '#d1d5db'))
    if kind == ElementKind.TABLE:
        return _table_block(attrs, ctx)
    if kind == ElementKind.TEXT:
        value = attrs.get('value') or ''
        return rd.heading(value, attrs.get('level', 2)) if attrs.get('heading') else rd.text(value)
    if kind == ElementKind.IMAGE:
        file_ref = attrs.get('file')
        if file_ref:
            return rd.file(_file_url(file_ref), attrs.get('label') or file_ref['filename'], image=True,
                           path=str(core.ARTIFACTS / f'{file_ref["id"]}-{file_ref["filename"]}'))
        return rd.text(f'[{attrs.get("label") or "Imagen"} -- sin subir]')
    if kind == ElementKind.LIST:
        return rd.bullet_list(attrs.get('items') or [], ordered=bool(attrs.get('ordered')))
    if kind == ElementKind.CHECKLIST:
        return rd.checks([{'label': i['label'], 'ok': bool(i.get('checked'))} for i in (attrs.get('items') or [])])
    if kind == ElementKind.REPEAT:
        return _repeat_block(element, ctx)
    if kind == ElementKind.RELATED:
        return _related_block(element, ctx)
    if kind == ElementKind.FIELD:
        return _field_block(attrs, ctx)
    raise TypeError(f'kind sin renderer: {kind}')


_EXPANSION_DIVIDER = {'orientation': 'horizontal', 'thickness': 1, 'color': '#e5e7eb'}


def _repeat_block(element: Element, ctx: RenderContext) -> dict:
    # Prioridad: filas REALES del campo tipo Tabla del registro elegido (domain_resolve.repeat_rows) ->
    # `element_data` ("valor de ejemplo", {headers, rows}) simulando N repeticiones -> una sola pasada de los
    # hijos tal cual (mismo respaldo que report_designer.py ya usaba sin registro de previsualización). Cada
    # fila (real o de ejemplo, misma forma) se hila como contexto `row` a los `FIELD` hijos con
    # `source == 'row'` (vía `column_index`) -- real y simulado comparten exactamente el mismo mecanismo.
    rows = domain_resolve.repeat_rows(element.attributes.get('field_key'), ctx.record)
    if not rows:
        example = element.attributes.get('element_data')
        rows = example.get('rows') if isinstance(example, dict) else None
    if rows:
        blocks = []
        for i, row_cells in enumerate(rows):
            if i:
                blocks.append(rd.divider(**_EXPANSION_DIVIDER))
            blocks += _slots_to_blocks(element.children, ctx.with_row(row_cells))
        return rd.group(blocks)
    return rd.group(_slots_to_blocks(element.children, ctx))


def _related_block(element: Element, ctx: RenderContext) -> dict:
    # Idem `_repeat_block`: filas REALES (domain_resolve.related_rows, vía core.story_coverage) -> filas de
    # ejemplo ({headers, rows}, cada una armada como {'spec': {header: valor}}) -> una sola pasada. Real y
    # ejemplo comparten la misma forma (`{'spec', 'last_run'?}`), así que el `FIELD` hijo con
    # `source == 'related'` no necesita distinguir cuál de las dos está recibiendo.
    rows = domain_resolve.related_rows(ctx.applies_to, ctx.record)
    related_dicts = rows
    if not related_dicts:
        example = element.attributes.get('element_data')
        headers = example.get('headers') if isinstance(example, dict) else None
        example_rows = example.get('rows') if isinstance(example, dict) else None
        related_dicts = [{'spec': dict(zip(headers, row_cells))} for row_cells in example_rows] if (headers and example_rows) else None
    if related_dicts:
        blocks = []
        for i, related in enumerate(related_dicts):
            if i:
                blocks.append(rd.divider(**_EXPANSION_DIVIDER))
            blocks += _slots_to_blocks(element.children, ctx.with_related(related))
        return rd.group(blocks)
    return rd.group(_slots_to_blocks(element.children, ctx))


def _table_block(attrs: dict, ctx: RenderContext) -> dict:
    mode = attrs.get('mode')
    if mode == 'field':
        # Resuelve un valor único (como FIELD): dato real del registro elegido (domain_resolve) ->
        # `elementData` (editable como "valor de ejemplo" en el panel) -> respaldo con solo encabezados.
        real = domain_resolve.resolve_table_field(attrs.get('field_key'), ctx.record)
        if real:
            return rd.table(real['headers'], real.get('rows') or [])
        element_data = attrs.get('element_data')
        if isinstance(element_data, dict) and element_data.get('headers'):
            return rd.table(element_data['headers'], element_data.get('rows') or [])
        label = attrs.get('label') or attrs.get('field_key') or 'Tabla'
        return rd.table([label, label], [])
    if mode == 'listing':
        # Expansión (como REPEAT/RELATED), no un valor único -- siempre los datos reales del proyecto
        # completo cuando `applies_to`/`project_id` del DISEÑO dan para listar (domain_resolve.listing_rows,
        # nunca `None`: una tabla vacía es un dato real válido, no "sin dato"). Solo sin esos dos cae a
        # `elementData` como simulación, y a falta de eso, encabezados sin filas.
        columns = attrs.get('columns') or []
        labels = [c['label'] for c in columns] or ['Columna']
        if ctx.applies_to and ctx.project_id:
            return rd.table(labels, domain_resolve.listing_rows(columns, ctx.applies_to, ctx.project_id))
        example = attrs.get('element_data')
        if isinstance(example, dict) and example.get('rows'):
            return rd.table(labels, example['rows'])
        return rd.table(labels, [])
    return rd.table(attrs.get('headers') or [], attrs.get('rows') or [])


def _field_block(attrs: dict, ctx: RenderContext) -> dict:
    # `elementData` ("valor de ejemplo" en el panel) no es exclusivo de ningún `source` -- cualquier FIELD
    # puede tener uno. Prioridad, igual en todos los orígenes: dato real (domain_resolve, si hay registro
    # elegido) -> `elementData` propio -> lorem ipsum, nunca una sección vacía/oculta.
    field_type = attrs.get('field_type') or 'text'
    field_key = attrs.get('field_key')
    source = attrs.get('source')
    element_data = attrs.get('element_data')
    plain_value = None

    if source == 'row':
        plain_value = domain_resolve.resolve_field(field_key, 'row', None, row=ctx.row, column_index=attrs.get('column_index'))
    elif source == 'related':
        if field_key == 'steps':
            steps = (ctx.related or {}).get('spec', {}).get('steps') or []
            if steps:
                return rd.bullet_list([f'{s.get("action", "")} → {s.get("expected", "")}' for s in steps], ordered=True)
        else:
            plain_value = domain_resolve.resolve_related(field_key, ctx.related)
    elif source == 'manual':
        raw_value = (ctx.record.get('custom_fields') or {}).get(field_key) if ctx.record else None
        valid_value = report_tree.validate_custom_value(raw_value, field_type)
        if valid_value is not None:
            return rd.group(report_tree.content_to_blocks(valid_value, field_type))
    elif source == 'template':
        real_field_type = (ctx.field_types or {}).get(field_key)
        if real_field_type and real_field_type not in ('text', 'textarea'):
            raw_value = (ctx.record.get('custom_fields') or {}).get(field_key) if ctx.record else None
            valid_value = report_tree.validate_custom_value(raw_value, real_field_type)
            if valid_value is not None:
                return rd.group(report_tree.content_to_blocks(valid_value, real_field_type))
        else:
            plain_value = domain_resolve.resolve_field(field_key, source, ctx.record)
    else:  # 'fixed' o sin origen declarado
        plain_value = domain_resolve.resolve_field(field_key, source, ctx.record)

    if plain_value is not None:
        return rd.text(plain_value)
    if element_data is not None:
        return rd.group(report_tree.content_to_blocks(element_data, field_type))
    return rd.text(_LOREM)
