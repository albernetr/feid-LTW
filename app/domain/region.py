"""Region: HEADER/BODY/FOOTER — print pagination (header/footer repeat per printed page), not visual
structure (see `SemanticTag` on `StructuralNode` for that). See docs/design/plantillas-dominio.md."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import List

from .node import Node


class RegionName(str, Enum):
    HEADER = 'HEADER'
    BODY = 'BODY'
    FOOTER = 'FOOTER'


@dataclasses.dataclass(kw_only=True)
class Region:
    id: str
    name: RegionName
    root_nodes: List[Node] = dataclasses.field(default_factory=list)
