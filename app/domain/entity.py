"""Root of the domain model: every persisted domain object shares identity, an audit trail and a type
discriminator (`entity_type`, overridden by each concrete subclass's own default)."""
from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Optional


@dataclasses.dataclass(kw_only=True)
class Entity:
    id: str
    name: str
    description: Optional[str] = None
    created_at: Optional[dt.datetime] = None
    updated_at: Optional[dt.datetime] = None
    version: int = 1
    entity_type: str = 'Entity'

    def __post_init__(self) -> None:
        if type(self) is Entity:
            raise TypeError('Entity is abstract — instantiate a concrete subclass instead')
