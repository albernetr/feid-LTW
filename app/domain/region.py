"""Region: one root of an `Element` tree, OWNED by exactly one `Template` (`template_id`) — HEADER/BODY/
FOOTER. Does NOT extend `Element` on purpose: a Region is always the root, never a child of anything else —
no parent, no position, no width. See docs/design/plantillas-dominio.md."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import List

from .element import ElementSlot


class RegionName(str, Enum):
    HEADER = 'HEADER'
    BODY = 'BODY'
    FOOTER = 'FOOTER'


@dataclasses.dataclass(kw_only=True)
class Region:
    id: str
    template_id: str
    name: RegionName
    children: List[ElementSlot] = dataclasses.field(default_factory=list)
