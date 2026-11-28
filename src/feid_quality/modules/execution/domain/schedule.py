"""`Schedule` (E6.3c-2): when a workflow runs on its own. Wall time is evaluated in the schedule's IANA timezone and
the next run is kept in UTC. A run missed while nothing was listening follows the schedule's policy."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from feid_quality.shared_kernel.errors import InvalidValue

__all__ = ['Frequency', 'MissedPolicy', 'Schedule', 'FREQUENCY_LABELS', 'MISSED_POLICY_LABELS', 'next_due', 'zone']


class Frequency(str, enum.Enum):
    DAILY = 'daily'
    WEEKDAYS = 'weekdays'
    WEEKLY = 'weekly'
    ONCE = 'once'
    INTERVAL = 'interval'


class MissedPolicy(str, enum.Enum):
    RUN_ONCE = 'run_once'
    SKIP = 'skip'


FREQUENCY_LABELS = {'daily': 'Diario', 'weekdays': 'Lunes a viernes', 'weekly': 'Semanal', 'once': 'Una sola vez',
                    'interval': 'Cada N minutos'}
MISSED_POLICY_LABELS = {'run_once': 'Ejecutar una vez al reiniciar', 'skip': 'Omitir ejecuciones perdidas'}


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise InvalidValue(f'Zona horaria inválida: {name}')


def next_due(frequency: str, timezone: str, *, time: str | None = None, weekday: int = 0, run_at: str | None = None,
             interval_minutes: int | None = None, from_time: dt.datetime | None = None) -> dt.datetime:
    """The next UTC instant after `from_time` (now by default)."""
    where = zone(timezone)
    now_utc = from_time or dt.datetime.now(dt.timezone.utc)
    current = now_utc.astimezone(where)
    if frequency not in FREQUENCY_LABELS:
        raise InvalidValue('Frecuencia inválida')
    if frequency == 'interval':
        minutes = int(interval_minutes or 0)
        if not 1 <= minutes <= 10080:
            raise InvalidValue('El intervalo debe estar entre 1 y 10080 minutos')
        return (now_utc + dt.timedelta(minutes=minutes)).astimezone(dt.timezone.utc)
    if frequency == 'once':
        try:
            moment = dt.datetime.fromisoformat(run_at).replace(tzinfo=where)
        except (ValueError, TypeError):
            raise InvalidValue('Fecha y hora de ejecución inválidas (use AAAA-MM-DDTHH:MM)')
        if moment <= current:
            raise InvalidValue('La fecha de la ejecución única ya pasó')
        return moment.astimezone(dt.timezone.utc)
    try:
        hour, minute = map(int, (time or '').split(':'))
    except (ValueError, AttributeError):
        raise InvalidValue('Hora inválida (HH:MM)')
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise InvalidValue('Hora inválida')
    if frequency == 'weekly' and not 0 <= int(weekday or 0) <= 6:
        raise InvalidValue('Día de semana inválido')
    for offset in range(0, 9):
        day = current.date() + dt.timedelta(days=offset)
        if frequency == 'weekdays' and day.weekday() >= 5:
            continue
        if frequency == 'weekly' and day.weekday() != int(weekday or 0):
            continue
        candidate = dt.datetime.combine(day, dt.time(hour, minute), where)
        if candidate > current:
            return candidate.astimezone(dt.timezone.utc)
    raise InvalidValue('No se pudo calcular próxima ejecución')


@dataclasses.dataclass(frozen=True)
class Schedule:
    id: str
    project_id: str
    workflow_id: str
    frequency: Frequency
    timezone: str
    enabled: bool
    missed_policy: MissedPolicy
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    time: str | None = None              # HH:MM for daily, weekdays and weekly
    weekday: int = 0                     # 0 = Monday, for weekly
    run_at: str | None = None            # local AAAA-MM-DDTHH:MM, for once
    interval_minutes: int | None = None
    next_run_at: dt.datetime | None = None
    last_trigger_at: dt.datetime | None = None
    last_missed_at: dt.datetime | None = None
    last_outcome: str = ''
    attributes: dict = dataclasses.field(default_factory=dict)

    def due_after(self, moment: dt.datetime | None = None) -> dt.datetime:
        return next_due(self.frequency.value, self.timezone, time=self.time, weekday=self.weekday, run_at=self.run_at,
                        interval_minutes=self.interval_minutes, from_time=moment)
