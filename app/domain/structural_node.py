"""StructuralNode: a Node that organizes other Nodes — `semantic_tag` is about visual/semantic structure
(HTML5 sectioning elements: menu bars, side panels, main content), never to be confused with print
pagination (`RegionName`, see `region.py`). "Subregions" (nested menu bars/panels) fall out for free via
`children` recursion — no separate `Subregion` class. See docs/design/plantillas-dominio.md."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import ClassVar, List, Optional

from .node import Node


class SemanticTag(str, Enum):
    HEADER = 'HEADER'
    NAV = 'NAV'
    ASIDE = 'ASIDE'
    MAIN = 'MAIN'
    SECTION = 'SECTION'
    ARTICLE = 'ARTICLE'
    FOOTER = 'FOOTER'


class ContainerDirection(str, Enum):
    ROW = 'ROW'
    COLUMN = 'COLUMN'


class LineOrientation(str, Enum):
    HORIZONTAL = 'HORIZONTAL'
    VERTICAL = 'VERTICAL'


@dataclasses.dataclass(kw_only=True)
class StructuralNode(Node):
    children: List[Node] = dataclasses.field(default_factory=list)
    semantic_tag: Optional[SemanticTag] = None

    def __post_init__(self) -> None:
        if type(self) is StructuralNode:
            raise TypeError('StructuralNode is abstract — instantiate a concrete subclass instead')


@dataclasses.dataclass(kw_only=True)
class Group(StructuralNode):
    kind: ClassVar[str] = 'group'
    as_tab: bool = False


@dataclasses.dataclass(kw_only=True)
class Container(StructuralNode):
    kind: ClassVar[str] = 'container'
    direction: ContainerDirection = ContainerDirection.COLUMN
    background_color: Optional[str] = None
    border: bool = False


@dataclasses.dataclass(kw_only=True)
class Line(StructuralNode):
    kind: ClassVar[str] = 'line'
    orientation: LineOrientation = LineOrientation.HORIZONTAL
    thickness: int = 1
    color: Optional[str] = None


@dataclasses.dataclass(kw_only=True)
class Repeat(StructuralNode):
    kind: ClassVar[str] = 'repeat'
    table_field_key: str = ''


@dataclasses.dataclass(kw_only=True)
class Related(StructuralNode):
    kind: ClassVar[str] = 'related'
    # Pendiente (mismo problema que RelatedSource, ver docs/design/plantillas-dominio.md): probablemente
    # pase a `related_category: Category` -- se deja tal cual está documentado hasta que se revise.
    related_entity_type: str = ''
