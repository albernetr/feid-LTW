"""ElementSchema: the "content model" per `ElementKind` — a single registry (not a class per `kind`) that
validates, informs the property panel, and drives render, replacing the logic that used to be repeated by
hand in each of those three places. See docs/design/plantillas-dominio.md.

A plain Python dict, not JSON on disk and not a database table — a fixed catalog that never changes per
request. `ElementKindSchema.render` is `None` wherever the block factory isn't a fixed 1:1 attribute mapping
(`CONTAINER`: depends on `direction`; `TABLE`: depends on `mode`; `TEXT`: depends on `heading`; `IMAGE`: needs
building a URL from `file`; `CHECKLIST`: needs transforming each item's shape; `FIELD`: no `Source` resolver
exists yet, so it always falls back) — see `app/domain_render.py` for the real per-`kind` logic. Only `LINE`
and `LIST` still map declaratively via `RenderSpec`. Every `kind` with `allows_children: True`
(`CONTAINER`/`REPEAT`/`RELATED`) also needs its children rendered first, a structural concern shared by those
three, not a `RenderSpec` substitution — handled once in `domain_render.py`, not duplicated per `kind`."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Any, Dict, List, Optional

from .element import ElementKind


class ContainerDirection(str, Enum):
    ROW = 'ROW'
    COLUMN = 'COLUMN'


class LineOrientation(str, Enum):
    HORIZONTAL = 'HORIZONTAL'
    VERTICAL = 'VERTICAL'


class SemanticTag(str, Enum):
    HEADER = 'HEADER'
    NAV = 'NAV'
    ASIDE = 'ASIDE'
    MAIN = 'MAIN'
    SECTION = 'SECTION'
    ARTICLE = 'ARTICLE'
    FOOTER = 'FOOTER'


class FieldType(str, Enum):
    TEXT = 'TEXT'
    LONG_TEXT = 'LONG_TEXT'
    LIST = 'LIST'
    CHECK = 'CHECK'
    TABLE = 'TABLE'
    IMAGE = 'IMAGE'
    ATTACHMENT = 'ATTACHMENT'
    RADIO = 'RADIO'


@dataclasses.dataclass(frozen=True)
class AttributeSpec:
    type: Any
    required: bool = False
    default: Any = None
    allowed_values: Optional[List[Any]] = None


@dataclasses.dataclass(frozen=True)
class RenderSpec:
    block_factory: str
    param_map: Dict[str, str] = dataclasses.field(default_factory=dict)
    fixed_params: Dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True)
class ElementKindSchema:
    attributes: Dict[str, AttributeSpec]
    allows_children: bool
    render: Optional[RenderSpec] = None


ELEMENT_SCHEMA: Dict[ElementKind, ElementKindSchema] = {
    # Atributos y `render` acá abajo están alineados con los nombres REALES que usa
    # `report_designer.py`/`domain_render.py` (`app/pages/report_designer.py::_new_node`) -- una primera
    # versión de este catálogo había inventado nombres idealizados (`elementData`, `backgroundColor`...)
    # antes de que hubiera datos reales circulando; se corrigieron al chocar contra la implementación real,
    # igual que pasó antes con `Element` mismo.
    ElementKind.CONTAINER: ElementKindSchema(
        attributes={
            'direction': AttributeSpec(type=ContainerDirection, required=True, default=ContainerDirection.COLUMN,
                                       allowed_values=['row', 'column']),
            'background': AttributeSpec(type=str),
            'border': AttributeSpec(type=bool, default=False),
            'gap': AttributeSpec(type=int, default=16),
            'semantic_tag': AttributeSpec(type=SemanticTag),
        },
        allows_children=True,
        render=None,  # excepción -- ver domain_render.py (decide 'row'/'group' según `direction`)
    ),
    ElementKind.LINE: ElementKindSchema(
        attributes={
            'orientation': AttributeSpec(type=LineOrientation, required=True, default=LineOrientation.HORIZONTAL,
                                        allowed_values=['horizontal', 'vertical']),
            'thickness': AttributeSpec(type=int, default=1),
            'color': AttributeSpec(type=str),
        },
        allows_children=False,
        render=RenderSpec(block_factory='divider',
                          param_map={'orientation': 'orientation', 'thickness': 'thickness', 'color': 'color'}),
    ),
    ElementKind.TABLE: ElementKindSchema(
        attributes={
            'mode': AttributeSpec(type=str, default='literal', allowed_values=['literal', 'field', 'listing']),
            'headers': AttributeSpec(type=list),  # modo 'literal'
            'rows': AttributeSpec(type=list),     # modo 'literal'
            'field_key': AttributeSpec(type=str), # modo 'field'
            'label': AttributeSpec(type=str),     # modo 'field'
            'columns': AttributeSpec(type=list),  # modo 'listing'
            # "Valor de ejemplo" ({headers, rows}) -- en modo 'field' es la tabla completa; en modo
            # 'listing' (expansión, como REPEAT/RELATED) son filas de ejemplo usadas directo como filas de
            # la tabla simulada. El tipo de dato no decide si hay elementData -- lo decide qué necesita el
            # componente para validar su propio renderizado (ver domain_render.py).
            'element_data': AttributeSpec(type=dict),
        },
        allows_children=False,
        render=None,  # excepción -- el block factory depende de `mode` (ver domain_render.py)
    ),
    ElementKind.TEXT: ElementKindSchema(
        attributes={'value': AttributeSpec(type=str), 'heading': AttributeSpec(type=bool, default=False),
                   'level': AttributeSpec(type=int, default=2)},
        allows_children=False,
        render=None,  # excepción -- `heading` decide entre `rd.text`/`rd.heading`
    ),
    ElementKind.IMAGE: ElementKindSchema(
        attributes={'file': AttributeSpec(type=dict), 'label': AttributeSpec(type=str)},
        allows_children=False,
        render=None,  # excepción -- arma la URL/ruta real desde `file` (ver domain_render.py)
    ),
    ElementKind.LIST: ElementKindSchema(
        attributes={'items': AttributeSpec(type=list), 'ordered': AttributeSpec(type=bool, default=False)},
        allows_children=False,
        render=RenderSpec(block_factory='bullet_list', param_map={'items': 'items', 'ordered': 'ordered'}),
    ),
    ElementKind.CHECKLIST: ElementKindSchema(
        attributes={'items': AttributeSpec(type=list)},  # cada item: {label, checked}
        allows_children=False,
        render=None,  # excepción -- transforma cada item ({label,checked} -> {label,ok}) antes de `rd.checks`
    ),
    ElementKind.FIELD: ElementKindSchema(
        attributes={
            'source': AttributeSpec(type=str, allowed_values=['fixed', 'template', 'row', 'related', 'manual']),
            'field_key': AttributeSpec(type=str),
            'label': AttributeSpec(type=str),
            'column_index': AttributeSpec(type=int),  # solo si source == 'row'
            'field_type': AttributeSpec(type=FieldType, default=FieldType.TEXT),
            # "Valor de ejemplo" -- ya NO exclusivo de source == 'manual' (cualquier origen puede tenerlo,
            # para previsualizar sin resolutor de `Source`/sin conexión real todavía).
            'element_data': AttributeSpec(type=Any),
        },
        allows_children=False,
        render=None,  # excepción -- sin resolutor de `Source` hoy, siempre cae al respaldo (ver domain_render.py)
    ),
    ElementKind.REPEAT: ElementKindSchema(
        attributes={
            'field_key': AttributeSpec(type=str, required=True),
            # "Valor de ejemplo" ({headers, rows}) -- cada fila simula una repetición, hilada como
            # contexto `row` a los `FIELD` hijos con source == 'row' (ver domain_render.py::_repeat_block).
            'element_data': AttributeSpec(type=dict),
        },
        allows_children=True,
        render=None,  # resuelto como Composite en domain_render.py, no por RenderSpec (ver docstring)
    ),
    ElementKind.RELATED: ElementKindSchema(
        attributes={
            # "Valor de ejemplo" ({headers, rows}) -- cada fila simula un registro relacionado, hilada como
            # contexto `related` a los `FIELD` hijos con source == 'related' (ver _related_block).
            'element_data': AttributeSpec(type=dict),
        },
        allows_children=True,
        render=None,  # idem REPEAT
    ),
}
