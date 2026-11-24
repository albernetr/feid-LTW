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

No resolver for `Source` exists yet (see docs/design/plantillas-dominio.md) -- so `FIELD`/`TABLE` (modes
`field`/`listing`)/`REPEAT`/`RELATED` always render their NO-DATA fallback here (lorem ipsum / an empty
table / a single pass of children), exactly the same fallback `report_designer.py`'s own `_node_to_block`
already used whenever no preview record was chosen -- which is the common case. The one real difference from
`report_designer.py`: a manual `FIELD` (`source: 'manual'`) with an `example` already set IS self-contained
(no real record needed) and renders with its real example value, not lorem ipsum -- same as today."""
from __future__ import annotations

from typing import List, Optional

from . import core, report_doc as rd, report_tree
from .domain.element import Element, ElementKind, ElementSlot
from .domain.region import Region

_LOREM = 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.'


def region_to_blocks(region: Optional[Region]) -> List[dict]:
    if region is None:
        return []
    return _slots_to_blocks(region.children)


def template_to_doc(template) -> dict:
    """El documento completo -- Encabezado/Cuerpo/Pie concatenados en un solo flujo de bloques (header/footer
    son opcionales -- `None` cuando la Template genuinamente no tiene). No pagina de verdad (eso es trabajo
    del exportador PDF, no de este renderer) -- para un preview/contraste alcanza."""
    blocks = region_to_blocks(template.header) + region_to_blocks(template.body) + region_to_blocks(template.footer)
    return rd.doc(template.name, blocks)


def _file_url(file_ref: dict) -> str:
    return f'/evidence/{file_ref["id"]}/{file_ref["id"]}-{file_ref["filename"]}'


def _slots_to_blocks(slots: List[ElementSlot]) -> List[dict]:
    """Empaqueta HERMANOS en filas de 12 columnas (`core.pack_grid_rows` -- el mismo motor que ya usan
    `report_tree.py`/el editor de Plantillas/`report_designer.py`), igual que antes."""
    ordered = sorted(slots, key=lambda s: s.order)
    proxies = [{'col_span': s.element.attributes.get('col_span', 12), '_slot': s} for s in ordered]
    blocks = []
    for row_proxies in core.pack_grid_rows(proxies):
        if len(row_proxies) == 1:
            blocks.append(_element_to_block(row_proxies[0]['_slot'].element))
        else:
            cells = [{'span': core.node_col_span(p), 'children': [_element_to_block(p['_slot'].element)]} for p in row_proxies]
            blocks.append(rd.row(cells))
    return blocks


def _element_to_block(element: Element) -> dict:
    attrs = element.attributes
    kind = element.kind
    if kind == ElementKind.CONTAINER:
        children = sorted(element.children, key=lambda s: s.order)
        if attrs.get('direction') == 'row':
            cells = [{'span': c.element.attributes.get('col_span', 12), 'children': [_element_to_block(c.element)]} for c in children]
            return rd.row(cells, background=attrs.get('background'), border=bool(attrs.get('border')), gap=attrs.get('gap', 16))
        return rd.group(_slots_to_blocks(element.children), background=attrs.get('background'), border=bool(attrs.get('border')))
    if kind == ElementKind.LINE:
        return rd.divider(attrs.get('orientation', 'horizontal'), attrs.get('thickness', 1), attrs.get('color', '#d1d5db'))
    if kind == ElementKind.TABLE:
        return _table_block(attrs)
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
    if kind in (ElementKind.REPEAT, ElementKind.RELATED):
        # Sin resolutor de `Source` todavía (ver docs/design/plantillas-dominio.md): una sola pasada de los
        # hijos, tal cual -- el mismo respaldo que `report_designer.py` ya usaba sin registro de previsualización.
        return rd.group(_slots_to_blocks(element.children))
    if kind == ElementKind.FIELD:
        return _field_block(attrs)
    raise TypeError(f'kind sin renderer: {kind}')


def _table_block(attrs: dict) -> dict:
    mode = attrs.get('mode')
    if mode == 'field':
        # Sin resolutor: mismo respaldo que report_designer.py sin dato real -- una tabla con el label
        # repetido, nunca una sección vacía/oculta.
        label = attrs.get('label') or attrs.get('field_key') or 'Tabla'
        return rd.table([label, label], [])
    if mode == 'listing':
        # Sin resolutor: mismo respaldo que report_designer.py sin proyecto/tabla -- encabezados reales, sin filas.
        columns = attrs.get('columns') or []
        labels = [c['label'] for c in columns] or ['Columna']
        return rd.table(labels, [])
    return rd.table(attrs.get('headers') or [], attrs.get('rows') or [])


def _field_block(attrs: dict) -> dict:
    source = attrs.get('source')
    if source == 'manual':
        # Único caso de FIELD autocontenido -- el `example` ya es un valor literal, no hace falta resolver
        # nada real (igual que report_designer.py).
        field_type = attrs.get('field_type') or 'text'
        example = attrs.get('example')
        if example is not None:
            return rd.group(report_tree.content_to_blocks(example, field_type))
        return rd.text(_LOREM)
    # 'fixed'/'template'/'row'/'related'/lo que sea: sin resolutor de `Source`, siempre el respaldo -- mismo
    # comportamiento que report_designer.py sin registro de previsualización elegido (el caso común).
    return rd.text(_LOREM)
