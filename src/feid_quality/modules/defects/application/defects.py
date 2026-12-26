"""Defect use cases (E6.4a). The repository is duck-typed (SqlDefectRepository); `schema` is any object with
`key`, `version` and `clean(attributes)` (a `FieldSchema` of `representation`, passed by the caller)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.artifacts import Priority
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.dispatch import DefectDispatch, DispatchStatus
from ..domain.defect import (
    OPEN, Defect, DefectStatus, Detection, Severity, Verification, clean_brief, clean_title)


def _tags(tags) -> tuple[str, ...]:
    return tuple(dict.fromkeys(t.strip() for t in tags or () if isinstance(t, str) and t.strip()))


def report(repository, *, project_id: str, code: str | None, title: str, by: str, at: dt.datetime, schema,
           severity: Severity = Severity.MEDIUM, priority: Priority = Priority.MEDIUM, description: str = '',
           failure_brief: dict | None = None, detection: Detection | None = None, attributes: dict | None = None,
           tags=(), id: str | None = None) -> Defect:
    if code and repository.code_taken(project_id, code):
        raise InvalidValue(f'El código {code} ya existe en el proyecto')
    defect = Defect(id=id or str(uuid.uuid4()), project_id=project_id, code=code, title=clean_title(title), version=1,
                    created_by=by, created_at=at, updated_by=by, updated_at=at, severity=Severity(severity),
                    priority=Priority(priority), description=description or '',
                    failure_brief=clean_brief(failure_brief), detection=detection or Detection(),
                    schema_ref=schema.key, schema_version=schema.version, attributes=schema.clean(attributes),
                    tags=_tags(tags))
    repository.add(defect)
    return defect


def get(repository, defect_id: str, project_id: str) -> Defect:
    found = repository.get(defect_id)
    if found is None or found.project_id != project_id:
        raise NotFound('Defecto inexistente', defect_id=defect_id)
    return found


def find(repository, project_id: str, *, statuses=None, implementation_id: str | None = None) -> list[Defect]:
    return repository.find(project_id, statuses=statuses, implementation_id=implementation_id)


def open_for_test(repository, project_id: str, implementation_id: str) -> list[Defect]:
    """The open defects the same test already detected: what a new report may be a duplicate of."""
    return repository.find(project_id, statuses=OPEN, implementation_id=implementation_id)


def _save(repository, before: Defect, after: Defect) -> tuple[Defect, Defect]:
    if after is not before:
        repository.update(after)
    return before, after


def update(repository, defect_id: str, *, project_id: str, by: str, at: dt.datetime, schema=None,
           **fields) -> tuple[Defect, Defect]:
    """Only the given fields change; `attributes` is validated with the schema version it was captured with."""
    current = get(repository, defect_id, project_id)
    if 'attributes' in fields:
        if schema is None or (schema.key, schema.version) != (current.schema_ref, current.schema_version):
            raise InvalidValue('Los atributos se validan con el esquema con que se capturó el defecto')
        fields['attributes'] = schema.clean(fields['attributes'])
    if 'severity' in fields:
        fields['severity'] = Severity(fields['severity'])
    if 'priority' in fields:
        fields['priority'] = Priority(fields['priority'])
    if 'tags' in fields:
        fields['tags'] = _tags(fields['tags'])
    return _save(repository, current, current.changed(by=by, at=at, **fields))


def move(repository, defect_id: str, move: str, *, project_id: str, by: str, at: dt.datetime, note: str = '',
         verifiable: bool = True) -> tuple[Defect, Defect]:
    current = get(repository, defect_id, project_id)
    return _save(repository, current, current.moved(move, by=by, at=at, note=note, verifiable=verifiable))


def mark_duplicate(repository, defect_id: str, original_id: str, *, project_id: str, by: str, at: dt.datetime,
                   note: str = '') -> tuple[Defect, Defect]:
    current = get(repository, defect_id, project_id)
    original = get(repository, original_id, project_id)
    return _save(repository, current, current.duplicate_of(original, by=by, at=at, note=note))


def detecting_test(defect: Defect) -> str:
    """The test that detected it: what verifying runs again."""
    if not defect.detection.implementation_id:
        raise InvalidValue('Este defecto no sabe qué prueba lo detectó: no se puede verificar re-ejecutándola')
    return defect.detection.implementation_id


def record_verification(repository, defect_id: str, *, project_id: str, execution_id: str, passed: bool, by: str,
                        at: dt.datetime, note: str = '') -> tuple[Defect, Defect]:
    current = get(repository, defect_id, project_id)
    detecting_test(current)
    verification = Verification(execution_id=execution_id, passed=passed, at=at, by=by, note=note or '')
    after = current.verified(verification)
    if not passed and current_dispatch(repository, current.id) is not None:
        # still delivered: it goes back to the tracker's hands, not to «confirmed» (E6.4b)
        after = dataclasses.replace(after, status=DefectStatus.DISPATCHED)
    return _save(repository, current, after)


def delete_for_project(repository, project_id: str) -> int:
    return repository.delete_for_project(project_id)


# --------------------------------------------------------------------------- dispatch (E6.4b)

def dispatches(repository, defect_id: str, project_id: str) -> list[DefectDispatch]:
    get(repository, defect_id, project_id)
    return repository.dispatches(defect_id)


def current_dispatch(repository, defect_id: str) -> DefectDispatch | None:
    found = repository.dispatches(defect_id)
    sent = [d for d in found if d.status in (DispatchStatus.SENT, DispatchStatus.SYNCED)]
    return sent[-1] if sent else None


def record_dispatch(repository, defect_id: str, *, project_id: str, dispatch: DefectDispatch, by: str,
                    at: dt.datetime) -> tuple[Defect, Defect]:
    """Keeps the delivery; a successful one moves the defect to DISPATCHED, a failed one leaves it as it was."""
    current = get(repository, defect_id, project_id)
    repository.save_dispatch(dispatch)
    if dispatch.status is DispatchStatus.FAILED:
        return current, current
    note = f'Entregado: {dispatch.external_id}' + (' (vinculado a uno existente)' if dispatch.linked else '')
    return _save(repository, current, current.dispatched(by=by, at=at, note=note))


def record_sync(repository, defect_id: str, *, project_id: str, dispatch: DefectDispatch, by: str,
                at: dt.datetime) -> tuple[Defect, Defect]:
    """The state read back from the tracker; «fixed there» moves a dispatched defect to RESOLVED."""
    current = get(repository, defect_id, project_id)
    repository.save_dispatch(dispatch)
    if dispatch.fixed_outside:
        return _save(repository, current, current.fixed_outside(
            by=by, at=at, note=f'Corregido según el gestor ({dispatch.external_status}): falta verificarlo en LTW'))
    return current, current
