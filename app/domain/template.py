"""Template: a reusable, tree-shaped definition. Its `type` says whether it collects data (INPUT),
describes how to display/compute it (OUTPUT), or both at once (MIXED, decided per-node once Node/Source
are approved — see docs/design/plantillas-dominio.md)."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Optional

from .category import Category
from .entity import Entity


class TemplateType(str, Enum):
    INPUT = 'INPUT'
    OUTPUT = 'OUTPUT'
    MIXED = 'MIXED'


class TemplateStatus(str, Enum):
    DRAFT = 'DRAFT'
    ACTIVE = 'ACTIVE'
    ARCHIVED = 'ARCHIVED'


@dataclasses.dataclass(kw_only=True)
class Template(Entity):
    type: TemplateType
    # Which business section this template targets (e.g. "Historia de usuario", "Suite") — NOT the same as
    # `entity_type` below, which stays a plain technical discriminator.
    category: Category
    entity_type: str = 'Template'
    status: TemplateStatus = TemplateStatus.DRAFT
    # None means this template belongs to the global library; any other value scopes it to that project.
    project_id: Optional[str] = None
    is_builtin: bool = False
    cloned_from: Optional[str] = None
