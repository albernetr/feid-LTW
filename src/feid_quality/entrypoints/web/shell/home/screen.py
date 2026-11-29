"""Inicio (CR-1): the active project, how battle-tested each part is, the first steps still pending, what the project
holds and its latest executions. Moved from the v1 as it was (no redesign); it talks only to capabilities (R4) and
asks the host for what still lives in the v1."""
from __future__ import annotations

import datetime as dt

from nicegui import ui

from feid_quality.entrypoints.web.design_system.components import badge, guard

from . import maturity
from .host import host

ROUTE = '/'

_OUTCOME = {'PASSED': ('Pasó', 'positive'), 'FAILED': ('Falló', 'negative'), 'ERROR': ('Error', 'warning'),
            'CANCELLED': ('Cancelada', 'neutral'), 'SKIPPED': ('Omitido', 'neutral')}


def _when(value) -> str:
    if not value:
        return '—'
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value)
        except ValueError:
            return value
    return value.astimezone().strftime('%Y-%m-%d %H:%M:%S')


def _outcome_badge(execution: dict) -> None:
    if execution['execution_status'] != 'FINISHED':
        badge('En curso', 'info')
        return
    label, tone = _OUTCOME.get(execution['outcome'] or '', (execution['outcome'] or '—', 'neutral'))
    badge(label, tone)


def _maturity() -> None:
    with ui.expansion('Qué tan maduro está cada parte (léelo antes de confiar)', icon='info', value=True) \
            .classes('w-full border rounded bg-amber-50').mark('home-maturity'):
        ui.label(maturity.DISCLAIMER).classes('text-sm font-medium')
        for level in maturity.LEVELS:
            with ui.row().classes('items-start gap-2 w-full mt-2'):
                ui.icon(level['icon'], color=level['color']).classes('mt-1')
                with ui.column().classes('gap-0'):
                    ui.label(level['label']).classes('font-semibold')
                    ui.label(level['summary']).classes('text-xs text-gray-600')
                    ui.label(' · '.join(level['items'])).classes('text-xs text-gray-500')
        ui.label('Detalle completo en KNOWN_LIMITATIONS.md y en el README.').classes('text-xs text-gray-400 mt-2')


def home_page() -> None:
    h = host()
    with h.frame('Inicio', ROUTE):
        pid = h.active_project_id()
        project = h.invoke('projects.get', {}, project_id=pid) if pid else None
        if pid:
            counts = dict(h.legacy_counts(pid))
            implementations = [i for i in h.invoke('materialization.implementations.list', {}, project_id=pid)['implementations']
                               if not i['own']]   # the v1 «cases»: not a specification's own
            counts['cases'] = len(implementations)
            counts['workflows'] = len(h.invoke('materialization.workflows.list', {}, project_id=pid)['workflows'])
            counts['schedules'] = len(h.invoke('execution.schedules.list', {}, project_id=pid)['schedules'])
            executions = h.invoke('execution.executions.list', {'limit': 8}, project_id=pid)['executions']
            names = {i['id']: i['title'] for i in implementations}
        else:
            counts = {'modules': 0, 'environments': 0, 'cases': 0, 'workflows': 0, 'schedules': 0}
            executions, names = [], {}
        ui.label(f'Proyecto activo: {project["name"]}' if project else 'Aún no hay un proyecto activo') \
            .classes('text-gray-600').mark('home-project')

        _maturity()

        steps = [
            ('Crear un proyecto', bool(project), '/projects'),
            ('Registrar un componente (opcional: con contrato, manual, o se omite y se crean casos directamente)',
             counts['modules'] > 0, '/modules'),
            ('Registrar un ambiente', counts['environments'] > 0, '/environments'),
            ('Crear un caso de prueba', counts['cases'] > 0, '/cases'),
            ('Agrupar casos en una suite', counts['workflows'] > 0, '/suites'),
        ]
        if not all(done for _, done, _ in steps):
            with ui.card().classes('w-full').mark('home-first-steps'):
                ui.label('Primeros pasos').classes('text-lg font-semibold')
                for text, done, route in steps:
                    with ui.row().classes('items-center gap-2'):
                        ui.icon('check_circle' if done else 'radio_button_unchecked', color='positive' if done else 'grey')
                        ui.link(text, route).classes('text-gray-400 line-through' if done else '')

        ui.button('Ver el resumen ejecutivo (semáforo, tendencia y qué falla)', icon='monitor_heart',
                  on_click=lambda: ui.navigate.to('/resumen')).props('outline color=primary')
        ui.button('Abrir el Banco de trabajo (probar peticiones, lotes y conectividad, y guardar lo que sirve)',
                  icon='space_dashboard', on_click=lambda: ui.navigate.to('/workbench')).props('outline color=primary')
        with ui.row().classes('gap-3 flex-wrap').mark('home-counts'):
            for label, key, route in (('Componentes', 'modules', '/modules'), ('Ambientes', 'environments', '/environments'),
                                      ('Casos', 'cases', '/cases'), ('Flujos', 'workflows', '/suites'),
                                      ('Programaciones', 'schedules', '/schedules')):
                with ui.card().classes('w-40 cursor-pointer').on('click', lambda _, r=route: ui.navigate.to(r)) \
                        .mark(f'home-count-{key}'):
                    ui.label(str(counts[key])).classes('text-3xl font-bold text-primary')
                    ui.label(label).classes('text-gray-600')
        with ui.row().classes('items-center gap-2').mark('home-scheduler'):
            active = h.scheduler_active()
            ui.icon('schedule', color='positive' if active else 'grey')
            ui.label('Scheduler activo' if active else 'Scheduler detenido: las programaciones solo corren con '
                     '«scripts\\scheduler.bat» (o «python run.py --scheduler») abierto')

        ui.label('Últimas ejecuciones').classes('text-lg font-semibold')
        if not executions:
            ui.label('Todavía no hay ejecuciones.').classes('text-gray-500')
        with ui.column().classes('gap-1').mark('home-executions'):
            for execution in executions:
                with ui.row().classes('items-center gap-3'):
                    _outcome_badge(execution)
                    ui.label(names.get(execution['implementation_id'])
                             or (execution.get('attributes') or {}).get('case_name') or '')
                    ui.label(_when(execution['started_at'])).classes('text-gray-500 text-sm')
                    ui.button('Detalle', on_click=guard(lambda e=execution: h.show_execution(e['id']))) \
                        .props('flat dense')
        ui.label('Carpeta del workspace: ' + h.data_folder()).classes('text-xs text-gray-500')
