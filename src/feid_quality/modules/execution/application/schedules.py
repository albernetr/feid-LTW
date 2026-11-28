"""Schedule use cases and the dispatcher (E6.3c-2). Which workflow exists is checked by the capability
(materialization owns it); running it goes through a port."""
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


@dataclasses.dataclass(frozen=True)
class DispatchPorts:
    advance: Callable[..., None]                 # (schedule, **changes): keeps the new state of the schedule
    project_disabled: Callable[[str], bool]
    run: Callable[[str], dict | None]            # runs the workflow; None when it no longer exists
    now: Callable[[], dt.datetime]
    log: Callable[..., None] = lambda event, **fields: None


def dispatch_due(schedules: list[Schedule], ports: DispatchPorts, *, now_utc: dt.datetime | None = None,
                 grace_seconds: int = 120) -> list[dict]:
    """Called from ONE scheduler process. The schedule moves on BEFORE it runs, so a failing run is never replayed
    forever; a run missed beyond `grace_seconds` follows the schedule's policy."""
    current = now_utc or ports.now()
    completed = []
    for schedule in schedules:
        if not schedule.enabled or not schedule.next_run_at or schedule.next_run_at > current:
            continue
        missed = (current - schedule.next_run_at).total_seconds() > grace_seconds
        should_run = not (missed and schedule.missed_policy is MissedPolicy.SKIP)
        disabled = ports.project_disabled(schedule.project_id)
        changes = {'last_trigger_at': ports.now(),
                   'last_outcome': ('omitida (proyecto deshabilitado)' if disabled else
                                    'ejecutada' if should_run else 'omitida (perdida)')}
        if schedule.frequency is Frequency.ONCE:
            changes['enabled'] = False
        else:
            changes['next_run_at'] = schedule.due_after(current)
        if missed:
            changes['last_missed_at'] = ports.now()
        ports.advance(schedule, **changes)
        ports.log('schedule.triggered', schedule=schedule.id, missed=missed, ran=should_run and not disabled)
        if should_run and not disabled:
            try:
                result = ports.run(schedule.workflow_id)
                if result is not None:
                    completed.append(result)
            except Exception as exc:
                ports.log('schedule.error', schedule=schedule.id, error=str(exc))
    return completed
