"""SQL repository of schedules."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select, update

from feid_quality.platform.persistence.engine import to_change

from ...domain.schedule import Frequency, MissedPolicy, Schedule
from .tables import SCHEDULES

S = SCHEDULES.c
_FIELDS = ('id', 'project_id', 'workflow_id', 'time', 'weekday', 'run_at', 'interval_minutes', 'timezone', 'enabled',
           'next_run_at', 'last_trigger_at', 'last_missed_at', 'last_outcome', 'attributes', 'created_by',
           'created_at', 'updated_by', 'updated_at')


class SqlScheduleRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, schedule_id: str) -> Schedule | None:
        row = self._connection.execute(to_change(select(SCHEDULES).where(S.id == schedule_id), SCHEDULES)).mappings().first()
        return _schedule(row) if row else None

    def list_to_take(self) -> list[Schedule]:
        """Two schedulers on the same database never take the same one."""
        return [_schedule(row) for row in self._connection.execute(to_change(select(SCHEDULES).order_by(S.id), SCHEDULES)).mappings()]

    def list(self, project_id: str | None = None) -> list[Schedule]:
        query = select(SCHEDULES).order_by(S.created_at.desc(), S.id)
        if project_id is not None:
            query = query.where(S.project_id == project_id)
        return [_schedule(r) for r in self._connection.execute(query).mappings()]

    def add(self, schedule: Schedule) -> None:
        self._connection.execute(insert(SCHEDULES).values(**_row(schedule)))

    def update(self, schedule: Schedule) -> None:
        self._connection.execute(update(SCHEDULES).where(S.id == schedule.id).values(**_row(schedule)))

    def delete(self, schedule_id: str) -> None:
        self._connection.execute(delete(SCHEDULES).where(S.id == schedule_id))


def _row(s: Schedule) -> dict:
    values = {name: getattr(s, name) for name in _FIELDS}
    values.update(frequency=s.frequency.value, missed_policy=s.missed_policy.value)
    return values


def _schedule(row) -> Schedule:
    values = {name: row[name] for name in _FIELDS}
    values.update(frequency=Frequency(row['frequency']), missed_policy=MissedPolicy(row['missed_policy']),
                  enabled=bool(row['enabled']), attributes=row['attributes'] or {}, last_outcome=row['last_outcome'] or '')
    return Schedule(**values)
