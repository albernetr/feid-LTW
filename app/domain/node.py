"""Node: abstract root of the content tree a Region composes (structural or field). See
docs/design/plantillas-dominio.md."""
from __future__ import annotations

import dataclasses
from typing import Optional


@dataclasses.dataclass(kw_only=True)
class Node:
    id: str
    parent_id: Optional[str] = None
    order: int = 0
    label: str = ''
    width: int = 12

    def __post_init__(self) -> None:
        if type(self) is Node:
            raise TypeError('Node is abstract — instantiate a concrete subclass instead')
