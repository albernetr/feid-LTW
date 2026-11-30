"""Test design use cases. Codes come from outside (the capability asks `projects` for them) as a function that
returns the next code of a type, or None when the project has no prefix for it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Callable, Protocol

from feid_quality.shared_kernel import stored
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus, Priority
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..domain.specification import FREE_STATUSES, Source, TestSpecification, TestStep, TestType, clean_title
from .ports import SpecificationRepository

NextCode = Callable[[ArtifactType], 'str | None']


class Schema(Protocol):
    """The format a specification is captured with: `representation` supplies it through the capability."""
    key: str
    version: int

    def clean(self, attributes: dict | None) -> dict: ...


def _require(repository: SpecificationRepository, specification_id: str) -> TestSpecification:
    found = repository.get(specification_id)
    if found is None:
        raise NotFound('Caso de prueba inexistente', specification_id=specification_id)
    return found


def _steps(repository: SpecificationRepository, entries: list[dict],
           current: tuple[TestStep, ...]) -> tuple[TestStep, ...]:
    """The steps as given, in order. A step keeps its id when it is one of this specification's or a new id
    nobody uses (an import); an id of another specification's step (steps copied from one) gets a new one."""
    known = {s.id for s in current}
    entries = [e for e in entries if isinstance(e, dict)]
    taken = repository.steps_in_use([e['id'] for e in entries if e.get('id') and e['id'] not in known])
    result = []
    for entry in entries:
        step_id = entry.get('id') if entry.get('id') and entry['id'] not in taken else str(uuid.uuid4())
        built = TestStep.build(id=step_id, position=len(result), action=entry.get('action', ''),
                               expected=entry.get('expected', ''), data=entry.get('data'),
                               mapping=entry.get('mapping'))
        if built is not None:
            result.append(built)
    ids = [s.id for s in result]
    if len(ids) != len(set(ids)):
        raise InvalidValue('Dos pasos no pueden tener el mismo id')
    return tuple(result)


def _tags(tags) -> tuple[str, ...]:
    result = []
    for tag in tags or []:
        tag = str(tag).strip()
        if tag and tag not in result:
            result.append(tag)
    return tuple(result)


def create(repository: SpecificationRepository, next_code: NextCode, *, project_id: str, title: str, by: str,
           at: dt.datetime, schema: Schema, preconditions: str = '', priority: Priority = Priority.MEDIUM,
           test_type: TestType = TestType.FUNCTIONAL, feature_id: str | None = None, attributes: dict | None = None,
           tags: list[str] | None = None, steps: list[dict] | None = None, specification_id: str | None = None,
           version: int = 1, source: Source = Source.MANUAL) -> TestSpecification:
    specification_id = specification_id or str(uuid.uuid4())
    if repository.get(specification_id) is not None:
        raise InvalidValue('Ya existe un caso de prueba con ese id')
    specification = TestSpecification(
        id=specification_id, project_id=project_id, title=clean_title(title), lifecycle_status=LifecycleStatus.DRAFT,
        version=version, created_by=by, created_at=at, updated_by=by, updated_at=at,
        preconditions=(preconditions or '').strip(), priority=priority, test_type=test_type, feature_id=feature_id,
        schema_ref=schema.key, schema_version=schema.version, attributes=schema.clean(attributes),
        tags=_tags(tags), code=next_code(ArtifactType.TEST_SPECIFICATION), source=source)
    specification = dataclasses.replace(specification, steps=_steps(repository, steps or [], ()))
    repository.add(specification)
    return specification


_UNSET = object()


def update(repository: SpecificationRepository, specification_id: str, *, by: str, at: dt.datetime,
           may_change_approved: bool, schema: Schema | None = None, title=None, preconditions=None, priority=None,
           test_type=None, feature_id=_UNSET, attributes=None, tags=None, steps=None) -> TestSpecification:
    """Only the given fields change. `attributes` is validated with the schema version the specification was
    captured with (`schema`)."""
    current = _require(repository, specification_id)
    if current.lifecycle_status is LifecycleStatus.ARCHIVED:
        raise PreconditionFailed('El caso de prueba está archivado: vuélvelo a borrador para editarlo')
    fields = {}
    if title is not None:
        fields['title'] = clean_title(title)
    if preconditions is not None:
        fields['preconditions'] = preconditions.strip()
    if priority is not None:
        fields['priority'] = priority
    if test_type is not None:
        fields['test_type'] = test_type
    if feature_id is not _UNSET:
        fields['feature_id'] = feature_id
    if attributes is not None:
        if schema is None or (schema.key, schema.version) != (current.schema_ref, current.schema_version):
            raise InvalidValue('Los atributos se validan con el esquema con el que se capturó el caso de prueba')
        fields['attributes'] = schema.clean(attributes)
    if tags is not None:
        fields['tags'] = _tags(tags)
    if steps is not None:
        fields['steps'] = _steps(repository, steps, current.steps)
    changed = current.changed(by=by, at=at, may_change_approved=may_change_approved, **fields)
    if changed is not current:
        repository.update(changed)
    return changed


def transition(repository: SpecificationRepository, specification_id: str, status: LifecycleStatus, *, by: str,
               at: dt.datetime, may_change_approved: bool) -> TestSpecification:
    if status not in FREE_STATUSES:
        raise InvalidValue('Para aprobar o archivar se usan sus propias capacidades')
    changed = _require(repository, specification_id).moved_to(status, by=by, at=at,
                                                              may_change_approved=may_change_approved)
    repository.update(changed)
    return changed


def approve(repository: SpecificationRepository, specification_id: str, *, by: str,
            at: dt.datetime) -> TestSpecification:
    current = _require(repository, specification_id)
    if current.lifecycle_status is LifecycleStatus.ARCHIVED:
        raise PreconditionFailed('Un caso de prueba archivado no se aprueba')
    changed = current.moved_to(LifecycleStatus.APPROVED, by=by, at=at, may_change_approved=True)
    repository.update(changed)
    return changed


def archive(repository: SpecificationRepository, specification_id: str, *, by: str,
            at: dt.datetime) -> TestSpecification:
    changed = _require(repository, specification_id).moved_to(LifecycleStatus.ARCHIVED, by=by, at=at,
                                                              may_change_approved=True)
    repository.update(changed)
    return changed


def delete(repository: SpecificationRepository, specification_id: str) -> TestSpecification:
    current = _require(repository, specification_id)
    repository.delete(specification_id)
    return current


def number_uncoded(repository: SpecificationRepository, project_id: str, next_code: NextCode) -> list[TestSpecification]:
    """Numbers, oldest first, the specifications without a code. Their content version does not move."""
    changed = []
    for specification in reversed(repository.list(project_id)):
        if specification.code:
            continue
        updated = dataclasses.replace(specification, code=next_code(ArtifactType.TEST_SPECIFICATION))
        repository.update(updated)
        changed.append(updated)
    return changed


def put(repository: SpecificationRepository, specification: TestSpecification) -> TestSpecification:
    """What comes from another installation (a package): added, or replacing the one with its id."""
    specification = dataclasses.replace(specification, title=clean_title(specification.title))
    stored.put(repository, specification)
    return specification


def migrate(repository: SpecificationRepository, specification: TestSpecification) -> str:
    """One-time load from the v1: upsert by id, ids and codes kept. 'new', 'updated' or 'unchanged'."""
    current = repository.get(specification.id)
    if current is None:
        repository.add(specification)
        return 'new'
    if current == specification:
        return 'unchanged'
    repository.update(specification)
    return 'updated'
