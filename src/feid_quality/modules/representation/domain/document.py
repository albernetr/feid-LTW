"""`DocumentTemplate`: how a document (a report, an exported specification, a run's evidence) is laid out — a
header, a body and a footer, each a tree of `Element`s (CONTAINER, TEXT, TABLE, FIELD, REPEAT, RELATED…). It never
declares fields: a FIELD element names a field of the record it is rendered with (Q-013, 2026-11-27).

Edited in place: a document pins no records, so it does not need the automatic versions of `FieldSchema`; its
history is kept in `artifact_versions`, and a generated report records the version it was produced with."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

from .element import ElementKind
from .element_schema import ELEMENT_SCHEMA
from .schema import SCHEMA_KEY

REGIONS = ('header', 'body', 'footer')


class DocumentTarget(str, enum.Enum):
    """What a document is about: the record (or set of records) it is rendered with."""
    USER_STORY = 'USER_STORY'
    TEST_CASE = 'TEST_CASE'
    SPECIFICATION = 'SPECIFICATION'          # the specification reports of a project (stories with their tests)
    SUITE = 'SUITE'
    EXECUTABLE_CASE = 'EXECUTABLE_CASE'
    EVIDENCE = 'EVIDENCE'
    TRACEABILITY_MATRIX = 'TRACEABILITY_MATRIX'


class DocumentStatus(str, enum.Enum):
    ACTIVE = 'ACTIVE'
    ARCHIVED = 'ARCHIVED'


def check_elements(elements, where: str) -> list:
    """Every element has an id, a known kind and children only where its kind allows them."""
    if not isinstance(elements, list):
        raise InvalidValue(f'{where}: se esperaba una lista de elementos')
    seen = set()

    def visit(element, path):
        if not isinstance(element, dict) or not element.get('id'):
            raise InvalidValue(f'{path}: cada elemento necesita un id')
        if element['id'] in seen:
            raise InvalidValue(f'{path}: id repetido «{element["id"]}»')
        seen.add(element['id'])
        try:
            kind = ElementKind(element.get('kind'))
        except ValueError:
            raise InvalidValue(f'{path}: tipo de elemento desconocido «{element.get("kind")}»')
        children = element.get('children') or []
        if children and not ELEMENT_SCHEMA[kind].allows_children:
            raise InvalidValue(f'{path}: un elemento {kind.value} no lleva hijos')
        for i, child in enumerate(children):
            visit(child, f'{path}.children[{i}]')

    for i, element in enumerate(elements):
        visit(element, f'{where}[{i}]')
    return elements


@dataclasses.dataclass(frozen=True)
class DocumentTemplate:
    id: str
    key: str
    name: str
    target: DocumentTarget
    status: DocumentStatus
    body: tuple
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    header: tuple | None = None
    footer: tuple | None = None
    project_id: str | None = None          # None: global library
    description: str = ''
    is_builtin: bool = False
    cloned_from: str | None = None         # key it was copied from
    schema_refs: tuple[str, ...] = ()      # schemas whose fields it shows (the designer offers them)

    def __post_init__(self) -> None:
        if not SCHEMA_KEY.match(self.key or ''):
            raise InvalidValue(f'Clave de documento inválida: «{self.key}»')
        if not (self.name or '').strip():
            raise InvalidValue('El documento necesita un nombre')
        for region in REGIONS:
            value = getattr(self, region)
            if value is not None:
                check_elements(list(value), f'$.{region}')

    def content(self) -> dict:
        return {'name': self.name, 'description': self.description, 'target': self.target.value,
                'header': list(self.header) if self.header is not None else None, 'body': list(self.body),
                'footer': list(self.footer) if self.footer is not None else None, 'schema_refs': list(self.schema_refs)}

    def edited(self, *, by: str, at: dt.datetime, **changes) -> 'DocumentTemplate':
        if self.is_builtin:
            raise PreconditionFailed('Los documentos incorporados no se editan: clónalo para adaptarlo')
        if self.status is DocumentStatus.ARCHIVED:
            raise PreconditionFailed('El documento está archivado')
        updated = dataclasses.replace(self, **changes)
        if updated.content() == self.content():
            return self
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)
