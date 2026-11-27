"""Template: a reusable, tree-shaped definition. Its `type` says whether it collects data (INPUT),
describes how to display/compute it (OUTPUT), or both at once (MIXED, decided per-node once Node/Source
are approved — see docs/design/plantillas-dominio.md)."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import List, Optional

from .attribute import Attribute, ExternalAttribute
from .category import Category
from .entity import Entity
from feid_quality.modules.representation.domain.region import Region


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
    # Three fixed slots (not a list) — makes "two bodys" impossible by construction. `Region` never extends
    # `Element`: it has no parent/order/width, it IS the root, never a child of anything. `header`/`footer`
    # are optional (a Template can genuinely have none of either); `body` is always required.
    body: Region
    header: Optional[Region] = None
    footer: Optional[Region] = None
    entity_type: str = 'Template'
    status: TemplateStatus = TemplateStatus.DRAFT
    # None means this template belongs to the global library; any other value scopes it to that project.
    project_id: Optional[str] = None
    is_builtin: bool = False
    cloned_from: Optional[str] = None
    # Campos propios que ESTA Template declara (solo tiene sentido llenarla para INPUT/MIXED) -- generaliza
    # core.custom_field_catalog, que hoy recorre el árbol visual entero para lo mismo.
    list_attributes: List[Attribute] = dataclasses.field(default_factory=list)
    # Attributes traídos de OTRAS Templates, agrupados por Template de origen -- generaliza linked_story_fields
    # (hoy solo Historia de usuario -> Caso de prueba, acá vale entre cualquier par de Templates).
    list_external_attributes: List[ExternalAttribute] = dataclasses.field(default_factory=list)
