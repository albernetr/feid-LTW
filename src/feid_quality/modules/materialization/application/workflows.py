"""Workflow use cases (E6.3c-1). Which implementations exist and which specification is current come from the
capability: this module only checks the workflow's own invariants."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.implementation import clean_object
from ..domain.workflow import TestWorkflow, clean_draws, clean_policy, clean_steps, clean_title


def _ids() -> str:
    return str(uuid.uuid4())


def _steps(entries, current: TestWorkflow | None):
    """A step keeps its id while it is edited: by its own id, or else by its position if no other step has that id."""
    known = {s.id for s in current.steps} if current else set()
    by_position = {s.position: s.id for s in current.steps} if current else {}
    claimed = {e.get('id') for e in entries or [] if isinstance(e, dict)} & known
    prepared, used = [], set()
    for index, entry in enumerate(entries or []):
        entry = dict(entry or {})
        if entry.get('id') not in known or entry['id'] in used:
            entry['id'] = by_position.get(index) if by_position.get(index) not in claimed | used else None
        used.add(entry['id'])
        prepared.append(entry)
    return clean_steps(prepared, _ids)


def _fields(values: dict, current: TestWorkflow | None) -> dict:
    fields = {}
    if 'title' in values:
        fields['title'] = clean_title(values['title'])
    if 'steps' in values:
        fields['steps'] = _steps(values['steps'], current)
    if 'draws' in values:
        fields['draws'] = clean_draws(values['draws'])
    if 'environment_id' in values:
        fields['environment_id'] = values['environment_id'] or None
    if 'variables' in values:
        fields['variables'] = clean_object(values['variables'], 'variables')
    if 'attributes' in values:
        fields['attributes'] = clean_object(values['attributes'], 'attributes')
    if 'specification' in values:
        specification = values['specification']
        fields['specification_id'], fields['specification_version'] = specification if specification else (None, None)
    policy_keys = ('on_failure', 'retries', 'retry_delay_s', 'seq_start')
    if any(k in values for k in policy_keys):
        base = {k: getattr(current, k) for k in policy_keys} if current else {}
        if current:
            base['on_failure'] = current.on_failure.value
        base.update({k: values[k] for k in policy_keys if k in values})
        policy, retries, delay, seq_start = clean_policy(base.get('on_failure'), base.get('retries'),
                                                         base.get('retry_delay_s'), base.get('seq_start'))
        fields.update(on_failure=policy, retries=retries, retry_delay_s=delay, seq_start=seq_start)
    return fields


def create(repository, *, project_id: str, by: str, at: dt.datetime, id: str | None = None, version: int = 1,
           **values) -> TestWorkflow:
    if 'title' not in values or 'steps' not in values:
        raise InvalidValue('Un flujo necesita nombre y pasos')
    workflow_id = id or _ids()
    if repository.get(workflow_id) is not None:
        raise InvalidValue('Ya existe un flujo con ese id')
    workflow = TestWorkflow(id=workflow_id, project_id=project_id, version=version, created_by=by, created_at=at,
                            updated_by=by, updated_at=at, **{'title': '', **_fields(values, None)})
    repository.add(workflow)
    return workflow


def get(repository, workflow_id: str) -> TestWorkflow:
    found = repository.get(workflow_id)
    if found is None:
        raise NotFound('Flujo inexistente', workflow_id=workflow_id)
    return found


def update(repository, workflow_id: str, *, by: str, at: dt.datetime, **values) -> tuple[TestWorkflow, TestWorkflow]:
    before = get(repository, workflow_id)
    after = before.changed(by=by, at=at, **_fields(values, before))
    if after is not before:
        repository.update(after)
    return before, after


def delete(repository, workflow_id: str) -> TestWorkflow:
    found = get(repository, workflow_id)
    repository.delete(found.id)
    return found


def release_specification(repository, specification_id: str, *, by: str, at: dt.datetime) -> list[TestWorkflow]:
    """The specification is gone: its workflows stay, on their own."""
    released = []
    for workflow in repository.for_specification(specification_id):
        after = workflow.changed(by=by, at=at, specification_id=None, specification_version=None)
        repository.update(after)
        released.append(after)
    return released


def delete_for_project(repository, project_id: str) -> list[TestWorkflow]:
    found = repository.list(project_id)
    for workflow in found:
        repository.delete(workflow.id)
    return found


def migrate(repository, workflow: TestWorkflow) -> str:
    current = repository.get(workflow.id)
    if current is None:
        repository.add(workflow)
        return 'new'
    if current.snapshot() == workflow.snapshot():
        return 'unchanged'
    repository.update(dataclasses.replace(workflow, version=current.version))
    return 'updated'
