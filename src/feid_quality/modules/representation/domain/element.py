"""Element: the single, generic piece of the visual/content tree a Region composes — one shape for
everything (`CONTAINER`/`LINE`/`TABLE`/`TEXT`/`IMAGE`/`LIST`/`CHECKLIST`/`FIELD`/`REPEAT`/`RELATED`),
discriminated by `kind`, exactly like `Element` in the DOM (a `<div>` and an `<input>` are the same class,
distinguished by `tagName` + attributes, never a subclass each). Replaces the old `Node`/`StructuralNode`/
`Group`/`Container`/`Line`/`Repeat`/`Related`/`FieldNode` hierarchy. See docs/design/plantillas-dominio.md.

`ElementSlot` is the position of an `Element` inside its parent (a `Region` or another `Element`) — kept
separate from `Element` itself ("what it is" vs. "where it lives"), so `Element` never carries `parentId`/
`order`/`width`-style positioning fields: those stay with the parent-child relationship, not the element."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Any, Dict, List, Optional


class ElementKind(str, Enum):
    CONTAINER = 'CONTAINER'
    LINE = 'LINE'
    TABLE = 'TABLE'
    TEXT = 'TEXT'
    IMAGE = 'IMAGE'
    LIST = 'LIST'
    CHECKLIST = 'CHECKLIST'
    FIELD = 'FIELD'
    REPEAT = 'REPEAT'
    RELATED = 'RELATED'


@dataclasses.dataclass(kw_only=True)
class Element:
    id: str
    kind: ElementKind
    attributes: Dict[str, Any] = dataclasses.field(default_factory=dict)
    children: List['ElementSlot'] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(kw_only=True)
class ElementSlot:
    order: int = 0
    # Copiado de `ElementKindSchema.allowsChildren` al construir el slot (patrón GoF Composite: Leaf/
    # Composite) -- denormalizado a propósito para no tener que consultar el catálogo cada vez.
    is_composite: bool = False
    # Etiqueta descriptiva libre, solo para reconocer el slot fácil (UI/listados) -- no afecta validación ni render.
    name: Optional[str] = None
    element: Element
