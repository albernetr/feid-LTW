"""`TestSuite` (a v1 «Suite», E6.3c-1): a group of workflows and implementations run together, in order, for one
combined result. The environment is the one its loose implementations run in (a workflow brings its own)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.errors import InvalidValue

__all__ = ['MemberType', 'SuitePolicy', 'TestSuiteItem', 'TestSuite', 'clean_members', 'clean_suite_title']

TITLE_MAX = 250


class MemberType(str, enum.Enum):
    WORKFLOW = 'WORKFLOW'
    IMPLEMENTATION = 'IMPLEMENTATION'


class SuitePolicy(str, enum.Enum):
    CONTINUE = 'CONTINUE'
    STOP = 'STOP'


@dataclasses.dataclass(frozen=True)
class TestSuiteItem:
    __test__ = False

    position: int
    member_type: MemberType
    member_id: str


def clean_suite_title(title) -> str:
    title = str(title or '').strip()
    if not title:
        raise InvalidValue('El nombre de la suite es obligatorio')
    if len(title) > TITLE_MAX:
        raise InvalidValue(f'El nombre admite hasta {TITLE_MAX} caracteres')
    return title


def clean_members(entries) -> tuple[TestSuiteItem, ...]:
    if not isinstance(entries, list) or not entries:
        raise InvalidValue('Selecciona al menos un flujo o caso')
    items = []
    for index, entry in enumerate(entries, 1):
        try:
            kind = MemberType(str((entry or {}).get('member_type') or '').upper())
        except ValueError:
            raise InvalidValue(f'Miembro {index}: tipo inválido')
        if not entry.get('member_id'):
            raise InvalidValue(f'Miembro {index}: falta el miembro')
        items.append(TestSuiteItem(index - 1, kind, str(entry['member_id'])))
    return tuple(items)


@dataclasses.dataclass(frozen=True)
class TestSuite:
    __test__ = False

    id: str
    project_id: str
    title: str
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    environment_id: str | None = None
    on_failure: SuitePolicy = SuitePolicy.CONTINUE
    members: tuple[TestSuiteItem, ...] = ()
    attributes: dict = dataclasses.field(default_factory=dict)

    def snapshot(self) -> dict:
        return {'title': self.title, 'environment_id': self.environment_id, 'on_failure': self.on_failure.value,
                'members': [{'member_type': m.member_type.value, 'member_id': m.member_id} for m in self.members],
                'attributes': self.attributes}

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'TestSuite':
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)
