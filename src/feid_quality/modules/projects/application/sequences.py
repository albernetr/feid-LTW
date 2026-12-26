"""Use cases of the sequences: of a project ({{seq:name}}) and of the installation ({{seq}})."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import Conflict, NotFound, PreconditionFailed

from ..domain.sequence import INSTALLATION_ID, Sequence
from .ports import SequenceRepository


def _new(project_id: str | None, name: str, *, by: str, at: dt.datetime, next_value: int = 1, step: int = 1,
         format: str = '') -> Sequence:
    return Sequence(id=str(uuid.uuid4()) if project_id else INSTALLATION_ID, project_id=project_id, name=name,
                    next_value=next_value, step=step, format=format.strip(), revision=1, created_by=by, created_at=at,
                    updated_by=by, updated_at=at)


def _check_name_free(repository: SequenceRepository, project_id: str, name: str) -> None:
    found = repository.find_by_name(project_id, name)
    if found is not None:
        raise Conflict(f'Ya existe un consecutivo llamado «{found.name}» en este proyecto')


def _require(repository: SequenceRepository, project_id: str, sequence_id: str) -> Sequence:
    found = repository.get(sequence_id)
    if found is None or found.project_id is None or found.project_id != project_id:
        raise NotFound('Consecutivo inexistente', sequence_id=sequence_id)
    return found


def create(repository: SequenceRepository, *, project_id: str, name: str, by: str, at: dt.datetime,
           **fields) -> Sequence:
    sequence = _new(project_id, (name or '').strip(), by=by, at=at, **fields)
    _check_name_free(repository, project_id, sequence.name)
    repository.add(sequence)
    return sequence


def update(repository: SequenceRepository, sequence_id: str, *, project_id: str, by: str, at: dt.datetime,
           **fields) -> Sequence:
    """Only the given fields change."""
    current = _require(repository, project_id, sequence_id)
    changed = current.changed(by=by, at=at, **{k: v.strip() if isinstance(v, str) else v for k, v in fields.items()})
    if changed is not current:
        repository.update(changed, next_value='next_value' in fields)
    return changed


def put(repository: SequenceRepository, sequence: Sequence) -> Sequence:
    """What comes from another installation (a package): added, or replacing the one with its id. It never goes back,
    so no value is given twice."""
    current = repository.get(sequence.id)
    if current is None:
        repository.add(sequence)
        return sequence
    sequence = dataclasses.replace(sequence, next_value=max(sequence.next_value, current.next_value))
    repository.update(sequence, next_value=sequence.next_value > current.next_value)
    return sequence


def delete(repository: SequenceRepository, sequence_id: str, *, project_id: str) -> Sequence:
    found = _require(repository, project_id, sequence_id)
    repository.delete(sequence_id)
    return found


def installation(repository: SequenceRepository, *, by: str, at: dt.datetime) -> Sequence:
    """{{seq}} as it is; starting at 1 when nobody has taken it."""
    return repository.get(INSTALLATION_ID) or _new(None, '', by=by, at=at)


def set_installation(repository: SequenceRepository, next_value: int, *, by: str, at: dt.datetime) -> Sequence:
    current = repository.get(INSTALLATION_ID)
    if current is None:
        current = _new(None, '', by=by, at=at, next_value=next_value)
        repository.add(current)
        return current
    changed = current.changed(by=by, at=at, next_value=next_value)
    if changed is not current:
        repository.update(changed, next_value=True)
    return changed


def take(repository: SequenceRepository, project_id: str | None, name: str, *, by: str, at: dt.datetime) -> str:
    """The next value, which nobody else receives. Without a name, {{seq}}; a name never used starts at 1."""
    name = name.strip()
    if not name:
        project_id, found = None, repository.get(INSTALLATION_ID)
    elif project_id is None:
        raise PreconditionFailed('{{seq:' + name + '}} es de un proyecto: elige el proyecto activo')
    else:
        found = repository.find_by_name(project_id, name)
    if found is None:
        found = repository.add_unless_there(_new(project_id, name, by=by, at=at))
    return found.text(repository.advance(found, at))
