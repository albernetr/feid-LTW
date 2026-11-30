"""Projects use cases. They receive a repository bound to the unit of work and never commit themselves."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel import stored
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus
from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound

from ..domain.codes import CODED_TYPES, CodeCounter, clean_prefix
from ..domain.project import NAME_MAX, Project, clean_name
from .ports import ProjectRepository


def _require(repository: ProjectRepository, project_id: str) -> Project:
    project = repository.get(project_id)
    if project is None:
        raise NotFound('Proyecto inexistente', project_id=project_id)
    return project


def _check_name_free(repository: ProjectRepository, name: str, *, exclude_id: str | None = None) -> None:
    other = repository.find_by_name(name)
    if other is not None and other.id != exclude_id:
        raise Conflict(f'Ya existe un proyecto llamado «{name}»', project_id=other.id)


def create(repository: ProjectRepository, *, name: str, description: str = '', settings: dict | None = None,
           by: str, at: dt.datetime, project_id: str | None = None, version: int = 1) -> Project:
    """`version` > 1 only when an id comes back (an import after a delete): its history goes on, never restarts."""
    name = clean_name(name)
    _check_name_free(repository, name)
    if project_id is not None and repository.get(project_id) is not None:
        raise Conflict('Ya existe un proyecto con ese id', project_id=project_id)
    project = Project(id=project_id or str(uuid.uuid4()), name=name, description=(description or '').strip(),
                      lifecycle_status=LifecycleStatus.ACTIVE, settings=dict(settings or {}), version=version,
                      created_by=by, created_at=at, updated_by=by, updated_at=at)
    repository.add(project)
    return project


def update(repository: ProjectRepository, project_id: str, *, by: str, at: dt.datetime, name: str | None = None,
           description: str | None = None, settings: dict | None = None) -> Project:
    """`settings` is merged key by key: a key set to None is removed."""
    project = _require(repository, project_id)
    fields = {}
    if name is not None:
        fields['name'] = clean_name(name)
        _check_name_free(repository, fields['name'], exclude_id=project_id)
    if description is not None:
        fields['description'] = description.strip()
    if settings is not None:
        merged = dict(project.settings)
        for key, value in settings.items():
            if value is None:
                merged.pop(key, None)
            else:
                merged[key] = value
        fields['settings'] = merged
    changed = project.changed(by=by, at=at, **fields)
    if changed is not project:
        repository.update(changed)
    return changed


def archive(repository: ProjectRepository, project_id: str, *, by: str, at: dt.datetime) -> Project:
    project = _require(repository, project_id).archived(by=by, at=at)
    repository.update(project)
    return project


def restore(repository: ProjectRepository, project_id: str, *, by: str, at: dt.datetime) -> Project:
    project = _require(repository, project_id).restored(by=by, at=at)
    repository.update(project)
    return project


def delete(repository: ProjectRepository, project_id: str) -> Project:
    project = _require(repository, project_id)
    repository.delete(project_id)
    return project


def _coded_type(artifact_type: ArtifactType) -> ArtifactType:
    if artifact_type not in CODED_TYPES:
        raise InvalidValue('Solo Requisitos, Criterios de aceptación, Especificaciones de prueba y Defectos tienen '
                           'código')
    return artifact_type


def configure_codes(repository: ProjectRepository, project_id: str, artifact_type: ArtifactType, prefix: str,
                    *, reserve: int = 0) -> tuple[CodeCounter, list[str]]:
    """Sets the prefix of a type and, optionally, hands out `reserve` codes at once (numbering what already
    exists without a code). Fails once any code of that type has been handed out."""
    _require(repository, project_id)
    _coded_type(artifact_type)
    current = repository.counter(project_id, artifact_type) or CodeCounter(project_id, artifact_type,
                                                                           clean_prefix(prefix))
    counter, codes = current.with_prefix(prefix).reserve(reserve)
    repository.save_counter(counter)
    return counter, codes


def next_codes(repository: ProjectRepository, project_id: str, artifact_type: ArtifactType,
               count: int = 1) -> list[str]:
    """The next codes of the type, or [] when the project has no prefix for it (the artifact goes uncoded)."""
    _require(repository, project_id)
    counter = repository.counter(project_id, _coded_type(artifact_type))
    if counter is None:
        return []
    counter, codes = counter.reserve(count)
    repository.save_counter(counter)
    return codes


def put(repository: ProjectRepository, project: Project) -> Project:
    """What comes from another installation (a package): added, or replacing the one with its id. A name another
    project has gets a suffix: a project never becomes another one because of its name."""
    wanted = clean_name(project.name)
    name, n = wanted, 1
    while (other := repository.find_by_name(name)) is not None and other.id != project.id:
        n += 1
        suffix = ' (importado)' if n == 2 else f' (importado {n - 1})'
        name = wanted[:NAME_MAX - len(suffix)].rstrip() + suffix
    project = dataclasses.replace(project, name=name)
    stored.put(repository, project)
    return project


def put_counter(repository: ProjectRepository, counter: CodeCounter) -> None:
    """The counter a package brings: the project's own prefix wins, and it never goes back."""
    current = repository.counter(counter.project_id, _coded_type(counter.artifact_type))
    if current is None:
        repository.save_counter(dataclasses.replace(counter, prefix=clean_prefix(counter.prefix),
                                                    next_value=max(1, counter.next_value)))
    elif counter.prefix == current.prefix and counter.next_value > current.next_value:
        repository.save_counter(dataclasses.replace(current, next_value=counter.next_value))


def migrate(repository: ProjectRepository, project: Project, counters: list[CodeCounter]) -> str:
    """One-time load from the v1 (migration-strategy.md D1, D4): upsert by id, ids and codes kept.
    Returns 'new', 'updated' or 'unchanged'."""
    clean_name(project.name)
    _check_name_free(repository, project.name, exclude_id=project.id)
    current = repository.get(project.id)
    if current is None:
        repository.add(project)
        outcome = 'new'
    elif current == project:
        outcome = 'unchanged'
    else:
        repository.update(project)
        outcome = 'updated'
    for counter in counters:
        if repository.counter(project.id, counter.artifact_type) != counter:
            repository.save_counter(counter)
            if outcome == 'unchanged':
                outcome = 'updated'
    return outcome
