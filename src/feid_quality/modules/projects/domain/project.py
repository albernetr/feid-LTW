"""`Project`: the container every artifact lives in (domain-model.md section 3.2). Its name is unique in the
installation, case-insensitively; archiving hides it from selection without losing anything."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.artifacts import LifecycleStatus
from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

NAME_MAX = 255
STATUSES = (LifecycleStatus.ACTIVE, LifecycleStatus.ARCHIVED)


def clean_name(name: str | None) -> str:
    name = (name or '').strip()
    if not name:
        raise InvalidValue('El nombre del proyecto es obligatorio')
    if len(name) > NAME_MAX:
        raise InvalidValue(f'El nombre del proyecto admite como máximo {NAME_MAX} caracteres')
    return name


def name_key(name: str) -> str:
    """What uniqueness compares: the same name in other capitalization is the same project."""
    return name.strip().casefold()


@dataclasses.dataclass(frozen=True)
class Project:
    id: str
    name: str
    description: str
    lifecycle_status: LifecycleStatus
    settings: dict
    version: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    @property
    def is_active(self) -> bool:
        return self.lifecycle_status is LifecycleStatus.ACTIVE

    def snapshot(self) -> dict:
        return {'name': self.name, 'description': self.description,
                'lifecycle_status': self.lifecycle_status.value, 'settings': self.settings}

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'Project':
        """A new version of the project; nothing changes when the fields are the same."""
        updated = dataclasses.replace(self, **fields)
        if updated.snapshot() == self.snapshot():
            return self
        return dataclasses.replace(updated, version=self.version + 1, updated_by=by, updated_at=at)

    def archived(self, *, by: str, at: dt.datetime) -> 'Project':
        if not self.is_active:
            raise PreconditionFailed('El proyecto ya está archivado')
        return self.changed(by=by, at=at, lifecycle_status=LifecycleStatus.ARCHIVED)

    def restored(self, *, by: str, at: dt.datetime) -> 'Project':
        if self.is_active:
            raise PreconditionFailed('El proyecto ya está activo')
        return self.changed(by=by, at=at, lifecycle_status=LifecycleStatus.ACTIVE)
