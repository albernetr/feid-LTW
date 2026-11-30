"""Requirements use cases. Codes come from outside (the capability asks `projects` for them) as a function that
returns the next code of a type, or None when the project has no prefix for it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Callable, Protocol

from feid_quality.shared_kernel import stored
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus, Priority
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..domain.requirement import (
    FREE_STATUSES, AcceptanceCriterion, Requirement, RequirementType, clean_title)
from .ports import RequirementRepository

NextCode = Callable[[ArtifactType], 'str | None']


class Schema(Protocol):
    """The format a requirement is captured with: `representation` supplies it through the capability, so
    this module knows nothing about the schema catalog."""
    key: str
    version: int

    def clean(self, attributes: dict | None) -> dict: ...


def _require(repository: RequirementRepository, requirement_id: str) -> Requirement:
    requirement = repository.get(requirement_id)
    if requirement is None:
        raise NotFound('Requisito inexistente', requirement_id=requirement_id)
    return requirement


def _criteria(repository: RequirementRepository, entries: list[dict], current: tuple[AcceptanceCriterion, ...],
              next_code: NextCode) -> tuple[AcceptanceCriterion, ...]:
    """The criteria as given, in order. An existing one (by id) keeps its code; a code is never taken from the
    caller. One without a code gets the next, if the project numbers criteria. An id that belongs to another
    requirement (criteria copied from one) is not this criterion's identity: it gets a new one."""
    known = {c.id: c for c in current}
    entries = [e if isinstance(e, dict) else {'text': str(e)} for e in entries]
    taken = repository.criteria_in_use([e['id'] for e in entries if e.get('id') and e['id'] not in known])
    result = []
    for entry in entries:
        criterion_id = entry.get('id') if entry.get('id') and entry['id'] not in taken else str(uuid.uuid4())
        code = known[criterion_id].code if criterion_id in known else None
        extra = {'legacy': entry['legacy']} if entry.get('legacy') else None
        built = AcceptanceCriterion.build(id=criterion_id, position=len(result), text=entry.get('text', ''),
                                          given=entry.get('given', ''), when=entry.get('when', ''),
                                          then=entry.get('then', ''), code=code, extra=extra)
        if built is None:
            continue
        if built.code is None:
            built = dataclasses.replace(built, code=next_code(ArtifactType.ACCEPTANCE_CRITERION))
        result.append(built)
    return tuple(result)


def _parent(repository: RequirementRepository, project_id: str, parent_id: str | None,
            child_id: str | None = None) -> str | None:
    if not parent_id:
        return None
    seen = set()
    current = parent_id
    while current:   # the hierarchy must stay a tree
        if current == child_id or current in seen:
            raise InvalidValue('La jerarquía de requisitos no puede formar un ciclo')
        seen.add(current)
        node = repository.get(current)
        if node is None or node.project_id != project_id:
            raise InvalidValue('El requisito padre no existe en este proyecto')
        current = node.parent_id
    return parent_id


def create(repository: RequirementRepository, next_code: NextCode, *, project_id: str, title: str, by: str,
           at: dt.datetime, description: str = '', priority: Priority = Priority.MEDIUM,
           requirement_type: RequirementType = RequirementType.FUNCTIONAL, parent_id: str | None = None,
           level: str | None = None, feature_id: str | None = None, schema: Schema,
           attributes: dict | None = None, tags: list[str] | None = None, external_refs: list[dict] | None = None,
           criteria: list[dict] | None = None, requirement_id: str | None = None, version: int = 1) -> Requirement:
    requirement_id = requirement_id or str(uuid.uuid4())
    if repository.get(requirement_id) is not None:
        raise InvalidValue('Ya existe un requisito con ese id')
    requirement = Requirement(
        id=requirement_id, project_id=project_id, title=clean_title(title),
        lifecycle_status=LifecycleStatus.DRAFT, version=version, created_by=by, created_at=at, updated_by=by, updated_at=at,
        description=(description or '').strip(), priority=priority, requirement_type=requirement_type,
        parent_id=_parent(repository, project_id, parent_id, requirement_id), level=level, feature_id=feature_id,
        schema_ref=schema.key, schema_version=schema.version, attributes=schema.clean(attributes),
        tags=tuple(_tags(tags)), external_refs=tuple(external_refs or ()),
        code=next_code(ArtifactType.REQUIREMENT))
    requirement = dataclasses.replace(requirement, criteria=_criteria(repository, criteria or [], (), next_code))
    repository.add(requirement)
    return requirement


def _tags(tags) -> list[str]:
    result = []
    for tag in tags or []:
        tag = str(tag).strip()
        if tag and tag not in result:
            result.append(tag)
    return result


_UNSET = object()


def update(repository: RequirementRepository, next_code: NextCode, requirement_id: str, *, by: str,
           at: dt.datetime, may_change_approved: bool, schema: Schema | None = None, title=None, description=None, priority=None,
           requirement_type=None, parent_id=_UNSET, level=_UNSET, feature_id=_UNSET, attributes=None, tags=None,
           external_refs=None, criteria=None) -> Requirement:
    """Only the given fields change. `attributes` is the whole set of the schema's fields, validated with the
    schema version the requirement was captured with (`schema`)."""
    current = _require(repository, requirement_id)
    if current.lifecycle_status is LifecycleStatus.ARCHIVED:
        raise PreconditionFailed('El requisito está archivado: vuélvelo a borrador para editarlo')
    fields = {}
    if title is not None:
        fields['title'] = clean_title(title)
    if description is not None:
        fields['description'] = description.strip()
    if priority is not None:
        fields['priority'] = priority
    if requirement_type is not None:
        fields['requirement_type'] = requirement_type
    if parent_id is not _UNSET:
        fields['parent_id'] = _parent(repository, current.project_id, parent_id, requirement_id)
    if level is not _UNSET:
        fields['level'] = level
    if feature_id is not _UNSET:
        fields['feature_id'] = feature_id
    if attributes is not None:
        if schema is None or (schema.key, schema.version) != (current.schema_ref, current.schema_version):
            raise InvalidValue('Los atributos se validan con el esquema con el que se capturó el requisito')
        fields['attributes'] = schema.clean(attributes)
    if tags is not None:
        fields['tags'] = tuple(_tags(tags))
    if external_refs is not None:
        fields['external_refs'] = tuple(external_refs)
    if criteria is not None:
        fields['criteria'] = _criteria(repository, criteria, current.criteria, next_code)
    changed = current.changed(by=by, at=at, may_change_approved=may_change_approved, **fields)
    if changed is not current:
        repository.update(changed)
    return changed


def transition(repository: RequirementRepository, requirement_id: str, status: LifecycleStatus, *, by: str,
               at: dt.datetime, may_change_approved: bool) -> Requirement:
    if status not in FREE_STATUSES:
        raise InvalidValue('Para aprobar o archivar se usan sus propias capacidades')
    changed = _require(repository, requirement_id).moved_to(status, by=by, at=at,
                                                            may_change_approved=may_change_approved)
    repository.update(changed)
    return changed


def approve(repository: RequirementRepository, requirement_id: str, *, by: str, at: dt.datetime) -> Requirement:
    current = _require(repository, requirement_id)
    if current.lifecycle_status is LifecycleStatus.ARCHIVED:
        raise PreconditionFailed('Un requisito archivado no se aprueba')
    changed = current.moved_to(LifecycleStatus.APPROVED, by=by, at=at, may_change_approved=True)
    repository.update(changed)
    return changed


def archive(repository: RequirementRepository, requirement_id: str, *, by: str, at: dt.datetime) -> Requirement:
    changed = _require(repository, requirement_id).moved_to(LifecycleStatus.ARCHIVED, by=by, at=at,
                                                            may_change_approved=True)
    repository.update(changed)
    return changed


def delete(repository: RequirementRepository, requirement_id: str) -> Requirement:
    current = _require(repository, requirement_id)
    children = repository.count_children(requirement_id)
    if children:
        raise PreconditionFailed(f'No se puede eliminar: tiene {children} requisito(s) hijo(s).')
    repository.delete(requirement_id)
    return current


def number_uncoded(repository: RequirementRepository, project_id: str, artifact_type: ArtifactType,
                   next_code: NextCode) -> list[Requirement]:
    """Numbers, oldest first, what has no code yet (requirements, or their criteria in order). Returns the
    requirements that changed; their content version does not move, a code is identity, not content."""
    changed = []
    for requirement in reversed(repository.list(project_id)):
        if artifact_type is ArtifactType.REQUIREMENT:
            if requirement.code:
                continue
            updated = dataclasses.replace(requirement, code=next_code(artifact_type))
        else:
            criteria = tuple(c if c.code else dataclasses.replace(c, code=next_code(artifact_type))
                             for c in requirement.criteria)
            if criteria == requirement.criteria:
                continue
            updated = dataclasses.replace(requirement, criteria=criteria)
        repository.update(updated)
        changed.append(updated)
    return changed


def put(repository: RequirementRepository, requirement: Requirement) -> Requirement:
    """What comes from another installation (a package): added, or replacing the one with its id."""
    requirement = dataclasses.replace(requirement, title=clean_title(requirement.title), parent_id=_parent(
        repository, requirement.project_id, requirement.parent_id, requirement.id))
    stored.put(repository, requirement)
    return requirement


def migrate(repository: RequirementRepository, requirement: Requirement) -> str:
    """One-time load from the v1: upsert by id, ids and codes kept (D1, D4). 'new', 'updated' or 'unchanged'."""
    current = repository.get(requirement.id)
    if current is None:
        repository.add(requirement)
        return 'new'
    if current == requirement:
        return 'unchanged'
    repository.update(requirement)
    return 'updated'
