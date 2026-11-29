"""Use cases of environments: create and change one (CR-7)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Protocol

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.environment import Environment


class EnvironmentRepository(Protocol):
    def get(self, environment_id: str) -> Environment | None: ...

    def add(self, environment: Environment) -> None: ...

    def update(self, environment: Environment) -> None: ...


def create(repo: EnvironmentRepository, *, project_id: str, name: str, by: str, at: dt.datetime,
           id: str | None = None, **fields) -> Environment:
    found = Environment(id=id or str(uuid.uuid4()), project_id=project_id, name=name.strip(), created_by=by,
                        created_at=at, updated_by=by, updated_at=at, **fields)
    if repo.get(found.id) is not None:
        raise InvalidValue('Ya existe un ambiente con ese identificador')
    repo.add(found)
    return found


def change(repo: EnvironmentRepository, environment_id: str, *, by: str, at: dt.datetime, **fields) -> Environment:
    current = repo.get(environment_id)
    if current is None:
        raise NotFound('Ambiente inexistente', environment_id=environment_id)
    if fields.get('name') is not None:
        fields['name'] = fields['name'].strip()
    found = dataclasses.replace(current, **{k: v for k, v in fields.items() if v is not None}, updated_by=by,
                                updated_at=at, revision=current.revision + 1)
    repo.update(found)
    return found
