"""Attribute: a user-defined field a Template declares (`Template.list_attributes`) or references from
another Template (`ExternalAttributeRef`, in `Template.list_external_attributes`). `AttributeType` is the
fixed, universal set of primitive shapes any language/database already has — never a presentation choice
(TEXT/RADIO/TABLE widgets stay in `Element.attributes` for `kind: FIELD`, pending Source). `Attribute.properties` lets a DICTIONARY (one
occurrence) or an ARRAY of DICTIONARY (many occurrences, e.g. a table row) declare its own shape, recursively,
with the same mechanism as any other field."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Any, List, Optional

from .entity import Entity


class AttributeType(str, Enum):
    STRING = 'STRING'
    INTEGER = 'INTEGER'
    DECIMAL = 'DECIMAL'
    BOOLEAN = 'BOOLEAN'
    DATE = 'DATE'
    TIME = 'TIME'
    DATETIME = 'DATETIME'
    ARRAY = 'ARRAY'       # colección homogénea con item_type declarado (p. ej. ARRAY de DICTIONARY = tabla)
    LIST = 'LIST'         # lista simple de valores sueltos, sin item_type (p. ej. viñetas)
    DICTIONARY = 'DICTIONARY'   # una ocurrencia con forma fija (properties), p. ej. una dirección
    FILE = 'FILE'
    JSON = 'JSON'         # catch-all sin estructura declarada


@dataclasses.dataclass(kw_only=True)
class Metadata:
    name: str
    attribute_type: AttributeType
    value: Any = None


@dataclasses.dataclass(kw_only=True)
class Attribute(Entity):
    entity_type: str = 'Attribute'
    field_key: str = ''
    attribute_type: AttributeType = AttributeType.STRING
    length: Optional[int] = None
    required: bool = False
    allowed_values: Optional[List[str]] = None
    # Solo aplica si attribute_type == ARRAY: de qué tipo es cada elemento.
    item_type: Optional[AttributeType] = None
    # Solo aplica si attribute_type == DICTIONARY (o ARRAY con item_type == DICTIONARY): sus propias claves,
    # cada una compuesta con el mismo mecanismo (recursivo).
    properties: Optional[List['Attribute']] = None
    metadata: List[Metadata] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(kw_only=True)
class ExternalAttribute:
    """Un grupo de Attributes traídos de OTRA Template -- generaliza lo que `linked_story_fields` hace hoy a
    mano (hoy solo Historia de usuario -> Caso de prueba, acá vale entre cualquier par de Templates)."""
    template_id: str
    attributes: List[Attribute] = dataclasses.field(default_factory=list)
