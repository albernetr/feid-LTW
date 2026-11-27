"""Materialization use cases. What a specification's steps are comes from outside (the capability asks
`test_design`), so this module only knows their ids."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Protocol

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.implementation import ImplementationStep, StepKind, TestImplementation, clean_technical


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


def _steps(entries: list[dict], test_step_ids: list[str], current: tuple[ImplementationStep, ...]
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


def save_for_specification(repository: ImplementationRepository, *, project_id: str, specification_id: str,
                           specification_version: int, test_step_ids: list[str], steps: list[dict],
                           linked_case_id: str | None, by: str, at: dt.datetime, first_version: int = 1
                           ) -> tuple[TestImplementation | None, TestImplementation | None]:
    """The specification's own implementation, created, changed or removed (when nothing is left to carry out).
    Answers (before, after); either may be None."""
    implementation_id = implementation_id_for(specification_id)
    before = repository.get(implementation_id)
    built = _steps(steps, test_step_ids, before.steps if before else ())
    if not built and not linked_case_id:
        if before is not None:
            repository.delete(implementation_id)
        return before, None
    if before is None:
        after = TestImplementation(id=implementation_id, project_id=project_id, specification_id=specification_id,
                                   specification_version=specification_version, version=first_version, created_by=by,
                                   created_at=at, updated_by=by, updated_at=at, linked_case_id=linked_case_id,
                                   steps=built)
        repository.add(after)
        return None, after
    after = before.changed(by=by, at=at, specification_version=specification_version, linked_case_id=linked_case_id,
                           steps=built)
    if after is not before:
        repository.update(after)
    return before, after


def delete_for_specification(repository: ImplementationRepository, specification_id: str) -> list[TestImplementation]:
    found = repository.for_specification(specification_id)
    for implementation in found:
        repository.delete(implementation.id)
    return found


def get(repository: ImplementationRepository, implementation_id: str) -> TestImplementation:
    found = repository.get(implementation_id)
    if found is None:
        raise NotFound('Implementación inexistente', implementation_id=implementation_id)
    return found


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
