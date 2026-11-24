"""Renders a Template's content (`Region` -> `Node` tree) into `report_doc.py` blocks -- the SAME block
system every other report already uses (`report_render.py` turns them into HTML/Markdown/PDF). A
`Container`/`Group` IS `rd.row`/`rd.group`, almost no new renderer is needed (same finding that drove
`report_designer.py`'s own design).

`FieldNode` always shows a placeholder: `Source` isn't modeled yet (see docs/design/plantillas-dominio.md),
so there is no real value to resolve. Same criterion `report_designer.py` already uses when there is no
preview record -- never an empty/hidden section, lorem ipsum instead."""
from __future__ import annotations

from typing import List

from . import report_doc as rd
from .domain import Container, ContainerDirection, FieldNode, Group, Line, Region, Related, Repeat

_LOREM = 'Lorem ipsum dolor sit amet, consectetur adipiscing elit.'


def region_to_blocks(region: Region) -> List[dict]:
    return _nodes_to_blocks(region.root_nodes)


def template_to_doc(template) -> dict:
    """El documento completo -- Encabezado/Cuerpo/Pie concatenados en un solo flujo de bloques. No pagina de
    verdad (eso es trabajo del exportador PDF, no de este renderer) -- para un preview/contraste alcanza."""
    blocks = region_to_blocks(template.header) + region_to_blocks(template.body) + region_to_blocks(template.footer)
    return rd.doc(template.name, blocks)


def _nodes_to_blocks(nodes) -> List[dict]:
    return [_node_to_block(n) for n in nodes]


def _node_to_block(node) -> dict:
    if isinstance(node, Container):
        children_blocks = _nodes_to_blocks(node.children)
        if node.direction == ContainerDirection.ROW:
            cells = [{'span': c.width, 'children': [b]} for c, b in zip(node.children, children_blocks)]
            return rd.row(cells, background=node.background_color, border=node.border)
        return rd.group(children_blocks, background=node.background_color, border=node.border)
    if isinstance(node, Group):
        return rd.group(_nodes_to_blocks(node.children))
    if isinstance(node, Line):
        return rd.divider(node.orientation.value.lower(), node.thickness, node.color or '#d1d5db')
    if isinstance(node, (Repeat, Related)):
        # Sin Source todavía no hay fila/relacionado real que clonar -- una sola pasada placeholder, igual
        # que report_designer.py hace hoy cuando no hay registro de previsualización elegido.
        return rd.group(_nodes_to_blocks(node.children))
    if isinstance(node, FieldNode):
        return rd.text(_LOREM)
    raise TypeError(f'Nodo sin renderer: {type(node).__name__}')
