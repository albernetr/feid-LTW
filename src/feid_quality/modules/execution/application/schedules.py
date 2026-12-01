"""Schedule use cases (E6.3c-2, CR-17). Which workflow exists is checked by the capability (materialization owns it);
running it is the scheduler's business (`entrypoints/worker/scheduler`)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from collections.abc import Callable

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.schedule import Frequency, MissedPolicy, Schedule

_EDITABLE = ('workflow_id', 'frequency', 'time', 'weekday', 'run_at', 'interval_minutes', 'timezone', 'enabled',
             'missed_policy', 'next_run_at', 'last_trigger_at', 'last_missed_at', 'last_outcome', 'attributes')


def _clean(values: dict) -> dict:
    fields = {k: values[k] for k in _EDITABLE if k in values}
    if 'frequency' in fields:
        try:
            fields['frequency'] = Frequency(fields['frequency'])
        except ValueError:
            raise InvalidValue('Frecuencia inválida')
    if 'missed_policy' in fields:
        try:
            fields['missed_policy'] = MissedPolicy(fields['missed_policy'] or 'run_once')
        except ValueError:
            raise InvalidValue('Política de ejecuciones perdidas inválida')
    if 'weekday' in fields:
        fields['weekday'] = int(fields['weekday'] or 0)
    if 'interval_minutes' in fields and fields['interval_minutes'] not in (None, ''):
        fields['interval_minutes'] = int(fields['interval_minutes'])
    if 'attributes' in fields and not isinstance(fields['attributes'] or {}, dict):
        raise InvalidValue('attributes: se esperaba un objeto')
    return fields


def create(repository, *, project_id: str, by: str, at: dt.datetime, id: str | None = None, **values) -> Schedule:
    fields = _clean(values)
    if not fields.get('workflow_id'):
        raise InvalidValue('Elige el flujo que se programa')
    schedule = Schedule(id=id or str(uuid.uuid4()), project_id=project_id, created_by=by, created_at=at,
                        updated_by=by, updated_at=at, **{'enabled': True, 'missed_policy': MissedPolicy.RUN_ONCE,
                                                         'timezone': 'UTC', **fields})
    if 'next_run_at' not in fields and schedule.enabled:   # otherwise it comes from outside (a migration)
        schedule = dataclasses.replace(schedule, next_run_at=schedule.due_after())
    if repository.get(schedule.id) is not None:
        raise InvalidValue('Ya existe una programación con ese id')
    repository.add(schedule)
    return schedule


def get(repository, schedule_id: str) -> Schedule:
    found = repository.get(schedule_id)
    if found is None:
        raise NotFound('Programación inexistente', schedule_id=schedule_id)
    return found


def update(repository, schedule_id: str, *, by: str, at: dt.datetime, **values) -> Schedule:
    current = get(repository, schedule_id)
    updated = dataclasses.replace(current, updated_by=by, updated_at=at, **_clean(values))
    rule = ('frequency', 'time', 'weekday', 'run_at', 'interval_minutes', 'timezone')
    if any(k in values for k in rule) and updated.frequency is not Frequency.ONCE:
        updated.due_after()   # a changed rule must still be computable
    repository.update(updated)
    return updated


def delete(repository, schedule_id: str) -> Schedule:
    found = get(repository, schedule_id)
    repository.delete(found.id)
    return found


def delete_for_project(repository, project_id: str) -> list[Schedule]:
    found = repository.list(project_id)
    for schedule in found:
        repository.delete(schedule.id)
    return found


def migrate(repository, schedule: Schedule) -> str:
    if repository.get(schedule.id) is None:
        repository.add(schedule)
        return 'new'
    repository.update(schedule)
    return 'updated'


OUTCOME_MAX = 255


def set_enabled(repository, schedule_id: str, enabled: bool, *, by: str, at: dt.datetime) -> Schedule:
    """Back on, it runs from now: what it missed while paused is not made up for."""
    current = get(repository, schedule_id)
    changes = {'next_run_at': current.due_after(at)} if enabled else {}
    updated = dataclasses.replace(current, enabled=enabled, updated_by=by, updated_at=at, **changes)
    repository.update(updated)
    return updated


def take_due(repository, *, at: dt.datetime, grace_seconds: int,
             project_disabled: Callable[[str], bool]) -> tuple[Schedule, bool, bool] | None:
    """The schedule that waited longest, moved on: (it, whether it runs now, whether it was missed). None when none is
    due. One at a time: if the scheduler dies, what it had not taken yet is still due."""
    due = sorted((s for s in repository.list_to_take() if s.is_due(at)), key=lambda s: (s.next_run_at, s.id))
    if not due:
        return None
    updated, runs, missed = due[0].taken(at, grace_seconds=grace_seconds, project_disabled=project_disabled(due[0].project_id))
    repository.update(updated)
    return updated, runs, missed


def report(repository, schedule_id: str, outcome: str) -> Schedule | None:
    """What came of the last run; None when the schedule is gone."""
    current = repository.get(schedule_id)
    if current is None:
        return None
    updated = dataclasses.replace(current, last_outcome=outcome[:OUTCOME_MAX])
    repository.update(updated)
    return updated
