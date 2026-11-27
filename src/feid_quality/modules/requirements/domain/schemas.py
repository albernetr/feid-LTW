"""Built-in attribute schemas of requirements (Q-014, option A of E4.2): a base for every requirement and the
user story on top of it. A requirement does not depend on its
format: the fields of each format live in `attributes`, validated by the schema the requirement was captured
with. The editable catalog (user schemas, versions) arrives with `representation`, which adopts these as its first
built-in entries."""
from __future__ import annotations

import dataclasses
from typing import Any, Callable

from feid_quality.shared_kernel.errors import InvalidValue


@dataclasses.dataclass(frozen=True)
class AttributeField:
    key: str
    label: str
    clean: Callable[[Any], Any]
    default: Callable[[], Any]


@dataclasses.dataclass(frozen=True)
class AttributeSchema:
    key: str
    version: int
    name: str
    fields: tuple[AttributeField, ...]

    def clean(self, attributes: dict | None) -> dict:
        """Every field of the schema, cleaned; unknown keys are refused (a typo must not vanish silently),
        except `legacy`, which keeps what a migration could not place (D5)."""
        attributes = dict(attributes or {})
        legacy = attributes.pop('legacy', None)
        known = {f.key for f in self.fields}
        unknown = sorted(set(attributes) - known)
        if unknown:
            raise InvalidValue(f'Campos que el esquema «{self.name}» no define: {", ".join(unknown)}',
                               fields=unknown)
        cleaned = {}
        for field in self.fields:
            value = attributes.get(field.key)
            cleaned[field.key] = field.default() if value is None else field.clean(value)
        if legacy:
            cleaned['legacy'] = legacy
        return cleaned


def _text(value) -> str:
    if not isinstance(value, str):
        raise InvalidValue('Se esperaba texto')
    return value.strip()


def _optional_text(value) -> str | None:
    return _text(value) or None


def _mapping(value) -> dict:
    if not isinstance(value, dict):
        raise InvalidValue('Se esperaba un objeto')
    return {str(k): v for k, v in value.items()}


def _field(key, label, clean, default):
    return AttributeField(key, label, clean, default)


# Base of every requirement, whatever its type: the context that test design needs (2026-11-27). Planning and
# team-process fields (definition of ready / done, story points, assignee) are not built in: a team that wants
# them adds them as custom fields from the template designer.
_BASE_FIELDS = (
    _field('business_rules', 'Reglas de negocio', _text, str),
    _field('assumptions', 'Supuestos', _text, str),
    _field('risks', 'Riesgos', _text, str),
    _field('out_of_scope', 'Fuera de alcance', _text, str),
    _field('source', 'Origen', _text, lambda: 'manual'),
    _field('input_template_id', 'Plantilla de captura', _optional_text, lambda: None),
    _field('custom_fields', 'Campos personalizados', _mapping, dict),
)

REQUIREMENT_BASE = AttributeSchema('requirement', 1, 'Requisito', _BASE_FIELDS)

USER_STORY = AttributeSchema('user_story', 1, 'Historia de usuario', (
    _field('as_a', 'Como', _text, str),
    _field('i_want', 'Quiero', _text, str),
    _field('so_that', 'Para', _text, str),
    *_BASE_FIELDS,
))

BUILTIN_SCHEMAS = {s.key: s for s in (REQUIREMENT_BASE, USER_STORY)}
DEFAULT_SCHEMA = USER_STORY.key   # what the v1 always captured


def schema(key: str) -> AttributeSchema:
    try:
        return BUILTIN_SCHEMAS[key]
    except KeyError:
        raise InvalidValue(f'Esquema desconocido: {key}')
