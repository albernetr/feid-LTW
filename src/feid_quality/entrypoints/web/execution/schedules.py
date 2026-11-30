"""Programaciones (CR-17): when a flow runs on its own — schedule it, pause it, run it now, delete it — and whether the
scheduler that runs them is alive. It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard, local_time
from feid_quality.entrypoints.web.shared import execution_detail, run_follow
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

ROUTE = '/schedules'
WITH_TIME = ('daily', 'weekdays', 'weekly')


def _invoke(capability: str, payload: dict | None, project_id: str) -> dict:
    return session.invoke(f'execution.schedules.{capability}', payload, project_id=project_id)


def _scheduler_card(running: bool) -> None:
    with ui.card().classes('w-full ' + ('bg-green-50' if running else 'bg-amber-50')):
        ui.label('Scheduler activo' if running else 'Scheduler detenido').classes('font-semibold')
        ui.label('Hay un proceso scheduler atendiendo este workspace.' if running else
                 'Las programaciones solo se ejecutan mientras «scripts\\scheduler.bat» (o «python run.py --scheduler») esté '
                 'abierto y el equipo encendido. Solo puede haber un scheduler por workspace.').classes('text-sm')


class _Schedules:
    """The page. Dialogs open in `self.stage`, outside the list, so it can be drawn again while they are open."""

    def __init__(self, project_id: str) -> None:
        self.project_id = project_id
        self.stage = ui.element('div')
        found = _invoke('overview', None, project_id)
        _scheduler_card(found['scheduler_running'])
        flows = session.invoke('materialization.workflows.list', project_id=project_id)['workflows']
        if flows:
            self._form({f['id']: f['title'] for f in flows}, found)
        else:
            ui.label('Crea un flujo primero.').classes('text-amber-700')
        self.view = ui.refreshable(self._list)
        self.view()

    # ------------------------------------------------------------------ a new one

    def _form(self, flows: dict[str, str], options: dict) -> None:
        with ui.card().classes('w-full'):
            ui.label('Nueva programación').classes('text-lg font-semibold')
            flow = ui.select(flows, value=next(iter(flows)), label='Flujo', with_input=True) \
                .props('outlined dense').classes('w-96 max-w-full').mark('schedule-flow')
            frequency = ui.select(options['frequencies'], value='daily', label='Frecuencia') \
                .props('outlined dense').classes('w-60').mark('schedule-frequency')
            with ui.row().classes('gap-3 items-center'):
                at = ui.input('Hora (HH:MM)', value='02:00').props('outlined dense').classes('w-36')
                at.bind_visibility_from(frequency, 'value', lambda v: v in WITH_TIME)
                weekday = ui.select(dict(enumerate(options['weekdays'])), value=0, label='Día').props('outlined dense').classes('w-40')
                weekday.bind_visibility_from(frequency, 'value', lambda v: v == 'weekly')
                run_at = ui.input('Fecha y hora (AAAA-MM-DDTHH:MM)', placeholder='2026-12-01T09:30').props('outlined dense').classes('w-72 max-w-full')
                run_at.bind_visibility_from(frequency, 'value', lambda v: v == 'once')
                interval = ui.number('Cada (minutos)', value=60, min=1, max=10080, precision=0).props('outlined dense').classes('w-44')
                interval.bind_visibility_from(frequency, 'value', lambda v: v == 'interval')
                timezone = ui.input('Zona horaria IANA', value='UTC').props('outlined dense').classes('w-60').mark('schedule-timezone')
                timezone.bind_visibility_from(frequency, 'value', lambda v: v != 'interval')
            missed = ui.select(options['missed_policies'], value='run_once', label='Si el equipo estuvo apagado') \
                .props('outlined dense').classes('w-80 max-w-full')

            async def here():
                """The zone of whoever is looking."""
                timezone.set_value(await ui.run_javascript('Intl.DateTimeFormat().resolvedOptions().timeZone') or 'UTC')
            ui.timer(0.1, here, once=True)

            def store():
                chosen = frequency.value
                payload = {'workflow_id': flow.value, 'frequency': chosen, 'missed_policy': missed.value,
                           'timezone': (timezone.value or 'UTC').strip() if chosen != 'interval' else 'UTC'}
                if chosen in WITH_TIME:
                    payload['time'] = (at.value or '').strip()
                if chosen == 'weekly':
                    payload['weekday'] = int(weekday.value or 0)
                if chosen == 'once':
                    payload['run_at'] = (run_at.value or '').strip() or None
                if chosen == 'interval':
                    payload['interval_minutes'] = int(interval.value or 0)
                _invoke('create', payload, self.project_id)
                ui.notify('Programación guardada', type='positive')
                self.view.refresh()
            ui.button('Programar', icon='schedule', on_click=guard(store)).props('color=primary').mark('schedule-save')

    # ------------------------------------------------------------------ the ones there are

    def _list(self) -> None:
        found = _invoke('overview', None, self.project_id)['schedules']
        if not found:
            empty_state('No hay programaciones.')
        for schedule in found:
            self._card(schedule)

    def _card(self, schedule: dict) -> None:
        enabled = schedule['enabled']
        with ui.card().classes('w-full'), ui.row().classes('items-center gap-3 w-full sm:flex-nowrap'):
            with ui.column().classes('gap-0 grow min-w-0'):
                ui.label(f'{schedule["workflow"] or "flujo eliminado"} · {schedule["rule"]}').classes('font-semibold')
                ui.label(f'Próxima: {local_time(schedule["next_run_at"]) if enabled else "—"} · Última: {local_time(schedule["last_trigger_at"])}'
                         + (f' · {schedule["last_outcome"]}' if schedule['last_outcome'] else '')).classes('text-sm text-gray-500')
            ui.badge('Activa' if enabled else 'Pausada', color='positive' if enabled else 'grey')
            ui.button('Pausar' if enabled else 'Activar', on_click=guard(lambda: self.toggle(schedule))).props('outline dense')
            if schedule['workflow']:
                ui.button(icon='play_arrow', on_click=guard(lambda: self.run_now(schedule))) \
                    .props('flat round dense color=positive').tooltip('Ejecutar ahora')
            ui.button(icon='delete', on_click=lambda: self.delete(schedule)).props('flat round dense color=negative').tooltip('Eliminar')

    def toggle(self, schedule: dict) -> None:
        _invoke('set_enabled', {'schedule_id': schedule['id'], 'enabled': not schedule['enabled']}, self.project_id)
        self.view.refresh()

    async def run_now(self, schedule: dict) -> None:
        with self.stage:
            finished = await run_follow.run_and_follow('WORKFLOW', schedule['workflow_id'], schedule['workflow'],
                                                       project_id=self.project_id)
            execution_detail.show(self.project_id, finished['id'])

    def delete(self, schedule: dict) -> None:
        def accept():
            _invoke('delete', {'schedule_id': schedule['id']}, self.project_id)
            ui.notify('Programación eliminada', type='positive')
            self.view.refresh()
        with self.stage:
            confirm(f'¿Eliminar esta programación? ({schedule["workflow"] or "flujo eliminado"} · {schedule["rule"]})', accept)


def schedules() -> None:
    with frame('Programaciones', ROUTE):
        project_id = require_project()
        if project_id:
            _Schedules(project_id)


def register() -> None:
    protected_page(ROUTE)(schedules)
