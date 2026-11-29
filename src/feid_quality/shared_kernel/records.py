"""A record moved from the v1 as it was (CR-12, CR-16, CR-18, CR-19, CR-25, CR-27): its identity, its project (when
it belongs to one), its name and everything else the v1 record carried in `attributes`, with audit. Each module
names its own records (a `Feature`, a `Dataset`, a `Tap`…) as subclasses, so each one has its table and its
capabilities; the model of each one is redesigned later without changing who owns it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Protocol, TypeVar

from .errors import InvalidValue, NotFound

MAX_NAME = 255
MAX_ID = 255


@dataclasses.dataclass(frozen=True)
class Record:
    id: str
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    project_id: str | None = None
    name: str = ''
    attributes: dict = dataclasses.field(default_factory=dict)
    revision: int = 1

    def __post_init__(self) -> None:
        if not (self.id or '').strip() or len(self.id) > MAX_ID:
            raise InvalidValue(f'El identificador es obligatorio y admite hasta {MAX_ID} caracteres')
        if len(self.name or '') > MAX_NAME:
            raise InvalidValue(f'El nombre admite hasta {MAX_NAME} caracteres')


R = TypeVar('R', bound=Record)


class RecordRepository(Protocol[R]):
    def get(self, record_id: str) -> R | None: ...

    def add(self, record: R) -> None: ...

    def update(self, record: R) -> None: ...

    def delete(self, record_id: str) -> None: ...


def create(repo: RecordRepository, kind: type[R], *, by: str, at: dt.datetime, id: str | None = None,
           project_id: str | None = None, name: str = '', attributes: dict | None = None) -> R:
    found = kind(id=id or str(uuid.uuid4()), project_id=project_id, name=(name or '').strip(),
                 attributes=dict(attributes or {}), created_by=by, created_at=at, updated_by=by, updated_at=at)
    if repo.get(found.id) is not None:
        raise InvalidValue('Ya existe un registro con ese identificador')
    repo.add(found)
    return found


def change(repo: RecordRepository, record_id: str, *, by: str, at: dt.datetime, **fields) -> Record:
    current = repo.get(record_id)
    if current is None:
        raise NotFound('Registro inexistente', record_id=record_id)
    if fields.get('name') is not None:
        fields['name'] = fields['name'].strip()
    found = dataclasses.replace(current, **{k: v for k, v in fields.items() if v is not None}, updated_by=by,
                                updated_at=at, revision=current.revision + 1)
    repo.update(found)
    return found


def remove(repo: RecordRepository, record_id: str) -> Record:
    current = repo.get(record_id)
    if current is None:
        raise NotFound('Registro inexistente', record_id=record_id)
    repo.delete(record_id)
    return current
