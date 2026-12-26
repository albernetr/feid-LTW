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
        self.options = _invoke('overview', None, project_id)
        _scheduler_card(self.options['scheduler_running'])
        found = session.invoke('materialization.workflows.list', project_id=project_id)['workflows']
        self.flows = {f['id']: f['title'] for f in found}
        if self.flows:
            self._form()
        else:
            ui.label('Crea un flujo primero.').classes('text-amber-700')
        self.view = ui.refreshable(self._list)
        self.view()

    # ------------------------------------------------------------------ what a schedule says

    def _fields(self, current: dict | None = None):
        """The fields of a schedule (new, or `current` as it is): (what they say, as its capability takes it; the
        zone field)."""
        current = current or {}
        flows = dict(self.flows)
        if current.get('workflow_id') and current['workflow_id'] not in flows:
            flows[current['workflow_id']] = 'flujo eliminado'
        flow = ui.select(flows, value=current.get('workflow_id') or next(iter(flows)), label='Flujo', with_input=True) \
            .props('outlined dense').classes('w-96 max-w-full').mark('schedule-flow')
        frequency = ui.select(self.options['frequencies'], value=current.get('frequency') or 'daily',
                              label='Frecuencia').props('outlined dense').classes('w-60').mark('schedule-frequency')
        with ui.row().classes('gap-3 items-center'):
            at = ui.input('Hora (HH:MM)', value=current.get('time') or '02:00').props('outlined dense') \
                .classes('w-36').mark('schedule-time')
            at.bind_visibility_from(frequency, 'value', lambda v: v in WITH_TIME)
            weekday = ui.select(dict(enumerate(self.options['weekdays'])), value=current.get('weekday') or 0,
                                label='Día').props('outlined dense').classes('w-40')
            weekday.bind_visibility_from(frequency, 'value', lambda v: v == 'weekly')
            run_at = ui.input('Fecha y hora (AAAA-MM-DDTHH:MM)', value=current.get('run_at') or '',
                              placeholder='2026-12-01T09:30').props('outlined dense').classes('w-72 max-w-full')
            run_at.bind_visibility_from(frequency, 'value', lambda v: v == 'once')
            interval = ui.number('Cada (minutos)', value=current.get('interval_minutes') or 60, min=1, max=10080,
                                 precision=0).props('outlined dense').classes('w-44')
            interval.bind_visibility_from(frequency, 'value', lambda v: v == 'interval')
            timezone = ui.input('Zona horaria IANA', value=current.get('timezone') or 'UTC') \
                .props('outlined dense').classes('w-60').mark('schedule-timezone')
            timezone.bind_visibility_from(frequency, 'value', lambda v: v != 'interval')
        missed = ui.select(self.options['missed_policies'], value=current.get('missed_policy') or 'run_once',
                           label='Si el equipo estuvo apagado').props('outlined dense').classes('w-80 max-w-full')

        def payload() -> dict:
            chosen = frequency.value
            values = {'workflow_id': flow.value, 'frequency': chosen, 'missed_policy': missed.value,
                      'timezone': (timezone.value or 'UTC').strip() if chosen != 'interval' else 'UTC'}
            if chosen in WITH_TIME:
                values['time'] = (at.value or '').strip()
            if chosen == 'weekly':
                values['weekday'] = int(weekday.value or 0)
            if chosen == 'once':
                values['run_at'] = (run_at.value or '').strip() or None
            if chosen == 'interval':
                values['interval_minutes'] = int(interval.value or 0)
            return values
        return payload, timezone

    # ------------------------------------------------------------------ a new one, or one changed

    def _form(self) -> None:
        with ui.card().classes('w-full'):
            ui.label('Nueva programación').classes('text-lg font-semibold')
            payload, timezone = self._fields()

            async def here():
                """The zone of whoever is looking."""
                timezone.set_value(await ui.run_javascript('Intl.DateTimeFormat().resolvedOptions().timeZone') or 'UTC')
            ui.timer(0.1, here, once=True)

            def store():
                _invoke('create', payload(), self.project_id)
                ui.notify('Programación guardada', type='positive')
                self.view.refresh()
            ui.button('Programar', icon='schedule', on_click=guard(store)).props('color=primary').mark('schedule-save')

    def edit(self, schedule: dict) -> None:
        current = next((s for s in _invoke('list', {}, self.project_id)['schedules'] if s['id'] == schedule['id']), None)
        if current is None:
            ui.notify('La programación ya no existe', type='warning')
            self.view.refresh()
            return
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[640px] max-w-full'):
            ui.label('Editar programación').classes('text-lg font-semibold')
            payload, _ = self._fields(current)

            def store():
                _invoke('update', {'schedule_id': current['id'], **payload()}, self.project_id)
                ui.notify('Programación actualizada', type='positive')
                dialog.close()
                self.view.refresh()
            with ui.row().classes('justify-end w-full gap-2'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Guardar', icon='save', on_click=guard(store)).props('color=primary').mark('schedule-update')
        dialog.open()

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
            ui.button(icon='edit', on_click=guard(lambda: self.edit(schedule))).props('flat round dense') \
                .tooltip('Editar').mark('schedule-edit')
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
