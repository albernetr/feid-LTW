"""Materialization use cases. What a specification's steps are comes from outside (the capability asks
`test_design`), so this module only knows their ids."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Protocol

from feid_quality.shared_kernel import stored
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.implementation import (
    ImplementationStep, StepKind, TestImplementation, clean_object, clean_tags, clean_technical, clean_title)


class ImplementationRepository(Protocol):
    def get(self, implementation_id: str) -> TestImplementation | None: ...
    def for_specification(self, specification_id: str) -> list[TestImplementation]: ...
    def list(self, project_id: str) -> list[TestImplementation]: ...
    def add(self, implementation: TestImplementation) -> None: ...
    def update(self, implementation: TestImplementation) -> None: ...
    def delete(self, implementation_id: str) -> None: ...


def implementation_id_for(specification_id: str) -> str:
    """A specification's own implementation has a stable id, so a migration and the screen converge on it."""
    try:
        namespace = uuid.UUID(specification_id)
    except ValueError:
        namespace = uuid.NAMESPACE_URL
    return str(uuid.uuid5(namespace, f'{specification_id}:implementation'))


def is_own(implementation: TestImplementation) -> bool:
    """The specification's own implementation (written from its screen), not one that implements it on its own."""
    return bool(implementation.specification_id) and \
        implementation.id == implementation_id_for(implementation.specification_id)


def _own_steps(entries: list[dict], test_step_ids: list[str], current: tuple[ImplementationStep, ...]
               ) -> tuple[ImplementationStep, ...]:
    """One technical step per test step that has one, in the specification's order; a step of a test step the
    specification no longer has is dropped, and so is a manual one (it has nothing to carry out)."""
    known = {s.test_step_id: s for s in current}
    by_test_step = {}
    for entry in entries:
        test_step_id = entry.get('test_step_id')
        if test_step_id not in test_step_ids:
            continue
        if test_step_id in by_test_step:
            raise InvalidValue('Un paso del caso de prueba tiene dos implementaciones')
        kind = StepKind(entry.get('kind') or StepKind.MANUAL.value)
        technical = clean_technical(kind, entry.get('technical'))
        if kind is StepKind.MANUAL:
            continue
        by_test_step[test_step_id] = (kind, technical)
    result = []
    for test_step_id in test_step_ids:
        if test_step_id in by_test_step:
            kind, technical = by_test_step[test_step_id]
            step_id = known[test_step_id].id if test_step_id in known else str(uuid.uuid4())
            result.append(ImplementationStep(id=step_id, position=len(result), test_step_id=test_step_id, kind=kind,
                                             technical=technical))
    return tuple(result)


def _steps(entries, current: tuple[ImplementationStep, ...], test_step_ids: list[str] | None
           ) -> tuple[ImplementationStep, ...]:
    """The steps of an implementation in the given order. A step keeps its id when it already had it; a link to
    a test step is kept only while the implementation implements a specification that has that step."""
    if entries in (None, ''):
        return ()
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise InvalidValue('steps: se esperaba una lista de pasos')
    known = {s.id for s in current}
    result, used = [], set()
    for index, entry in enumerate(entries, start=1):
        try:
            kind = StepKind(entry.get('kind') or StepKind.HTTP.value)
        except ValueError:
            raise InvalidValue(f'Paso {index}: tipo no admitido «{entry.get("kind")}»') from None
        try:
            technical = clean_technical(kind, entry.get('technical'))
        except InvalidValue as error:
            raise InvalidValue(f'Paso {index}: {error.message}' if len(entries) > 1 else error.message) from None
        step_id = entry.get('id') if entry.get('id') in known and entry.get('id') not in used else str(uuid.uuid4())
        used.add(step_id)
        test_step_id = entry.get('test_step_id')
        if test_step_ids is None or test_step_id not in test_step_ids:
            test_step_id = None
        result.append(ImplementationStep(id=step_id, position=len(result), test_step_id=test_step_id, kind=kind,
                                         technical=technical))
    return tuple(result)


def save_for_specification(repository: ImplementationRepository, *, project_id: str, specification_id: str,
                           specification_version: int, test_step_ids: list[str], steps: list[dict],
                           by: str, at: dt.datetime, first_version: int = 1
                           ) -> tuple[TestImplementation | None, TestImplementation | None]:
    """The specification's own implementation, created, changed or removed (when nothing is left to carry out).
    Answers (before, after); either may be None."""
    implementation_id = implementation_id_for(specification_id)
    before = repository.get(implementation_id)
    built = _own_steps(steps, test_step_ids, before.steps if before else ())
    if not built:
        if before is not None:
            repository.delete(implementation_id)
        return before, None
    if before is None:
        after = TestImplementation(id=implementation_id, project_id=project_id, specification_id=specification_id,
                                   specification_version=specification_version, version=first_version, created_by=by,
                                   created_at=at, updated_by=by, updated_at=at, steps=built)
        repository.add(after)
        return None, after
    after = before.changed(by=by, at=at, specification_version=specification_version, steps=built)
    if after is not before:
        repository.update(after)
    return before, after


def create(repository: ImplementationRepository, *, project_id: str, title: str, by: str, at: dt.datetime,
           implementation_id: str | None = None, steps=None, specification_id: str | None = None,
           specification_version: int | None = None, test_step_ids: list[str] | None = None,
           environment_id: str | None = None, tags=None, settings=None, attributes=None,
           first_version: int = 1) -> TestImplementation:
    """An implementation on its own: a title is enough (P10)."""
    implementation_id = implementation_id or str(uuid.uuid4())
    if repository.get(implementation_id) is not None:
        raise InvalidValue('Ya existe una implementación con ese id', implementation_id=implementation_id)
    implementation = TestImplementation(
        id=implementation_id, project_id=project_id, title=clean_title(title), version=first_version,
        specification_id=specification_id or None,
        specification_version=specification_version if specification_id else None,
        environment_id=environment_id or None, tags=clean_tags(tags), settings=clean_object(settings, 'settings'),
        attributes=clean_object(attributes, 'attributes'),
        steps=_steps(steps, (), test_step_ids if specification_id else None),
        created_by=by, created_at=at, updated_by=by, updated_at=at)
    repository.add(implementation)
    return implementation


_UNSET = object()


def update(repository: ImplementationRepository, implementation_id: str, *, by: str, at: dt.datetime,
           title=_UNSET, steps=_UNSET, specification=_UNSET, test_step_ids: list[str] | None = None,
           environment_id=_UNSET, tags=_UNSET, settings=_UNSET, attributes=_UNSET
           ) -> tuple[TestImplementation, TestImplementation]:
    """What was given changes; the rest stays. `specification` is (id, version) or None to stop implementing
    one. A specification's own implementation changes only through `save_for_specification`."""
    before = get(repository, implementation_id)
    if is_own(before):
        raise InvalidValue('La implementación propia de un caso de prueba se edita desde el caso de prueba')
    fields = {}
    if title is not _UNSET:
        fields['title'] = clean_title(title)
    if specification is not _UNSET:
        fields['specification_id'], fields['specification_version'] = specification or (None, None)
    specification_id = fields.get('specification_id', before.specification_id)
    if steps is not _UNSET:
        fields['steps'] = _steps(steps, before.steps, test_step_ids if specification_id else None)
    elif specification_id != before.specification_id:   # a link to a test step only within its specification
        keep = set(test_step_ids or ()) if specification_id else set()
        fields['steps'] = tuple(dataclasses.replace(s, test_step_id=s.test_step_id if s.test_step_id in keep else None)
                                for s in before.steps)
    if environment_id is not _UNSET:
        fields['environment_id'] = environment_id or None
    if tags is not _UNSET:
        fields['tags'] = clean_tags(tags)
    if settings is not _UNSET:
        fields['settings'] = clean_object(settings, 'settings')
    if attributes is not _UNSET:
        fields['attributes'] = clean_object(attributes, 'attributes')
    after = before.changed(by=by, at=at, **fields)
    if after is not before:
        repository.update(after)
    return before, after


def delete(repository: ImplementationRepository, implementation_id: str) -> TestImplementation:
    found = get(repository, implementation_id)
    repository.delete(implementation_id)
    return found


def release_specification(repository: ImplementationRepository, specification_id: str, *, by: str, at: dt.datetime
                          ) -> tuple[list[TestImplementation], list[TestImplementation]]:
    """A specification goes away: its own implementation goes with it, and the ones that implemented it stay on
    their own (a request saved from the workbench is still worth having). Answers (removed, released)."""
    removed, released = [], []
    for implementation in repository.for_specification(specification_id):
        if is_own(implementation):
            repository.delete(implementation.id)
            removed.append(implementation)
            continue
        after = implementation.changed(by=by, at=at, specification_id=None, specification_version=None,
                                       steps=tuple(dataclasses.replace(s, test_step_id=None)
                                                   for s in implementation.steps))
        repository.update(after)
        released.append(after)
    return removed, released


def delete_for_project(repository: ImplementationRepository, project_id: str) -> list[TestImplementation]:
    found = repository.list(project_id)
    for implementation in found:
        repository.delete(implementation.id)
    return found


def get(repository: ImplementationRepository, implementation_id: str) -> TestImplementation:
    found = repository.get(implementation_id)
    if found is None:
        raise NotFound('Implementación inexistente', implementation_id=implementation_id)
    return found


def put(repository: ImplementationRepository, implementation: TestImplementation) -> TestImplementation:
    """What comes from another installation (a package): added, or replacing the one with its id. Its steps keep
    their ids and are checked like any other's."""
    implementation = dataclasses.replace(
        implementation, title=implementation.title if is_own(implementation) else clean_title(implementation.title),
        steps=tuple(dataclasses.replace(s, position=n, technical=clean_technical(s.kind, s.technical))
                    for n, s in enumerate(sorted(implementation.steps, key=lambda s: s.position))))
    stored.put(repository, implementation)
    return implementation


def migrate(repository: ImplementationRepository, implementation: TestImplementation) -> str:
    """One-time load from the v1: upsert by id. 'new', 'updated' or 'unchanged'."""
    current = repository.get(implementation.id)
    if current is None:
        repository.add(implementation)
        return 'new'
    if current == implementation:
        return 'unchanged'
    repository.update(implementation)
    return 'updated'
