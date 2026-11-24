"""FieldNode: a leaf Node that shows one field's value. `source` (where that value comes from) stays an
untyped placeholder on purpose -- `Source` is still unmodeled, excluded from this round of implementation
pending its own review (see docs/design/plantillas-dominio.md)."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Any, ClassVar, Optional

from .node import Node


class FieldType(str, Enum):
    TEXT = 'TEXT'
    LONG_TEXT = 'LONG_TEXT'
    LIST = 'LIST'
    CHECK = 'CHECK'
    TABLE = 'TABLE'
    IMAGE = 'IMAGE'
    ATTACHMENT = 'ATTACHMENT'
    RADIO = 'RADIO'


@dataclasses.dataclass(kw_only=True)
class FieldNode(Node):
    kind: ClassVar[str] = 'field'
    field_key: str = ''
    field_type: FieldType = FieldType.TEXT
    source: Optional[Any] = None   # pendiente -- ver Source en docs/design/plantillas-dominio.md
