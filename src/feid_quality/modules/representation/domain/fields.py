"""Field definitions of a `FieldSchema` and the generic validation of the values they describe.

`AttributeType` is the universal set of primitive shapes (moved from the v1 `app/domain/attribute.py`): never a
presentation choice. How a field is drawn (text box, text area, radio, table…) belongs to the capture layout's
`FIELD` element, not to the field."""
from __future__ import annotations

import dataclasses
import datetime as dt
import re
from enum import Enum
from typing import Any

from feid_quality.shared_kernel.errors import InvalidValue

KEY = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
LEGACY_KEY = 'legacy'   # what a migration could not place (D5); never declared, never validated


class AttributeType(str, Enum):
    STRING = 'STRING'
    INTEGER = 'INTEGER'
    DECIMAL = 'DECIMAL'
    BOOLEAN = 'BOOLEAN'
    DATE = 'DATE'
    TIME = 'TIME'
    DATETIME = 'DATETIME'
    ARRAY = 'ARRAY'             # homogeneous collection with a declared item_type (ARRAY of DICTIONARY = a table)
    LIST = 'LIST'               # plain list of loose values (e.g. bullets)
    DICTIONARY = 'DICTIONARY'   # one occurrence with a fixed shape (properties)
    FILE = 'FILE'               # a reference to a stored file
    JSON = 'JSON'               # anything, no declared structure


@dataclasses.dataclass(frozen=True)
class FieldDefinition:
    """`field_id` is stable across versions and renames; `key` is what the data uses."""
    field_id: str
    key: str
    label: str
    type: AttributeType = AttributeType.STRING
    required: bool = False
    description: str = ''
    length: int | None = None
    allowed_values: tuple[str, ...] | None = None
    item_type: AttributeType | None = None
    properties: tuple['FieldDefinition', ...] | None = None

    def __post_init__(self) -> None:
        if not KEY.match(self.key or ''):
            raise InvalidValue(f'Clave de campo inválida: «{self.key}» (minúsculas, números y _; empieza con letra)')
        if not (self.label or '').strip():
            raise InvalidValue(f'El campo «{self.key}» necesita una etiqueta')
        if self.type is AttributeType.ARRAY and self.item_type is None:
            raise InvalidValue(f'El campo «{self.key}» es una colección: indica el tipo de sus elementos')
        nested = self.type is AttributeType.DICTIONARY or self.item_type is AttributeType.DICTIONARY
        if nested and not self.properties:
            raise InvalidValue(f'El campo «{self.key}» necesita declarar sus propiedades')
        if self.properties:
            _unique_keys(self.properties, f'«{self.key}»')

    def empty(self):
        if self.type in (AttributeType.ARRAY, AttributeType.LIST):
            return []
        if self.type is AttributeType.DICTIONARY:
            return {}
        if self.type is AttributeType.STRING:
            return ''
        return None

    def to_dict(self) -> dict:
        data = {'field_id': self.field_id, 'key': self.key, 'label': self.label, 'type': self.type.value,
                'required': self.required, 'description': self.description}
        if self.length is not None:
            data['length'] = self.length
        if self.allowed_values is not None:
            data['allowed_values'] = list(self.allowed_values)
        if self.item_type is not None:
            data['item_type'] = self.item_type.value
        if self.properties is not None:
            data['properties'] = [p.to_dict() for p in self.properties]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'FieldDefinition':
        return cls(field_id=data['field_id'], key=data['key'], label=data.get('label') or data['key'],
                   type=AttributeType(data.get('type', 'STRING')), required=bool(data.get('required')),
                   description=data.get('description') or '', length=data.get('length'),
                   allowed_values=tuple(data['allowed_values']) if data.get('allowed_values') is not None else None,
                   item_type=AttributeType(data['item_type']) if data.get('item_type') else None,
                   properties=tuple(cls.from_dict(p) for p in data['properties'])
                   if data.get('properties') is not None else None)


def _unique_keys(fields, where: str) -> None:
    seen = set()
    for f in fields:
        if f.key in seen:
            raise InvalidValue(f'La clave «{f.key}» está repetida en {where}')
        seen.add(f.key)


def clean_value(field: FieldDefinition, value: Any, path: str) -> Any:
    """The value in its canonical shape, or InvalidValue naming the JSON path that failed."""
    if value is None or value == '' and field.type is not AttributeType.STRING:
        return field.empty()
    return _clean(field.type, field, value, path)


def _clean(kind: AttributeType, field: FieldDefinition, value: Any, path: str) -> Any:
    fail = lambda what: InvalidValue(f'{path}: se esperaba {what}', path=path)   # noqa: E731
    if kind is AttributeType.STRING:
        if not isinstance(value, str):
            raise fail('texto')
        value = value.strip()
        if field.length is not None and len(value) > field.length:
            raise InvalidValue(f'{path}: admite como máximo {field.length} caracteres', path=path)
        if field.allowed_values is not None and value and value not in field.allowed_values:
            raise InvalidValue(f'{path}: debe ser uno de {", ".join(field.allowed_values)}', path=path)
        return value
    if kind is AttributeType.INTEGER:
        if isinstance(value, bool):
            raise fail('un número entero')
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise fail('un número entero')
        if isinstance(value, float) and value != number:
            raise fail('un número entero')
        return number
    if kind is AttributeType.DECIMAL:
        if isinstance(value, bool):
            raise fail('un número')
        try:
            return float(value)
        except (TypeError, ValueError):
            raise fail('un número')
    if kind is AttributeType.BOOLEAN:
        if not isinstance(value, bool):
            raise fail('verdadero o falso')
        return value
    if kind in (AttributeType.DATE, AttributeType.TIME, AttributeType.DATETIME):
        parse = {AttributeType.DATE: dt.date.fromisoformat, AttributeType.TIME: dt.time.fromisoformat,
                 AttributeType.DATETIME: dt.datetime.fromisoformat}[kind]
        try:
            return parse(str(value)).isoformat()
        except ValueError:
            raise fail('una fecha/hora ISO 8601')
    if kind is AttributeType.LIST:
        if not isinstance(value, list):
            raise fail('una lista')
        return [v for v in value if v not in (None, '')]
    if kind is AttributeType.ARRAY:
        if not isinstance(value, list):
            raise fail('una lista')
        item = dataclasses.replace(field, type=field.item_type, item_type=None, required=False)
        return [_clean(field.item_type, item, v, f'{path}[{i}]') for i, v in enumerate(value)]
    if kind is AttributeType.DICTIONARY:
        if not isinstance(value, dict):
            raise fail('un objeto')
        return clean_record(field.properties or (), value, path)
    if kind is AttributeType.FILE:
        if not isinstance(value, (str, dict)):
            raise fail('una referencia de archivo')
        return value
    return value   # JSON


def clean_record(fields, values: dict | None, path: str = '$') -> dict:
    """Every declared field, cleaned; unknown keys are refused, so a typo never vanishes silently."""
    values = dict(values or {})
    legacy = values.pop(LEGACY_KEY, None) if path == '$' else None
    declared = {f.key: f for f in fields}
    unknown = sorted(set(values) - set(declared))
    if unknown:
        raise InvalidValue(f'{path}: campos que el esquema no define: {", ".join(unknown)}', fields=unknown)
    cleaned = {}
    for field in fields:
        value = clean_value(field, values.get(field.key), f'{path}.{field.key}')
        if field.required and value in (None, '', [], {}):
            raise InvalidValue(f'{path}.{field.key}: «{field.label}» es obligatorio', path=f'{path}.{field.key}')
        cleaned[field.key] = value
    if legacy:
        cleaned[LEGACY_KEY] = legacy
    return cleaned
