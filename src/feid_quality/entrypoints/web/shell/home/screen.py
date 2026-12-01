"""Inicio (CR-1): the active project, how battle-tested each part is, the first steps still pending, what the project
holds, whether the scheduler is running and the latest executions (with their detail). It talks only to
capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, guard, local_time
from feid_quality.entrypoints.web.shared import execution_detail

from ..frame import frame, protected_page
from . import maturity

ROUTE = '/'

_OUTCOME = {'PASSED': ('Pasó', 'positive'), 'FAILED': ('Falló', 'negative'), 'ERROR': ('Error', 'warning'),
            'CANCELLED': ('Cancelada', 'neutral'), 'SKIPPED': ('Omitido', 'neutral')}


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
    with frame('Inicio', ROUTE):
        pid = session.active_project_id()
        project = session.invoke('projects.get', {}, project_id=pid) if pid else None
        if pid:
            held = {k['kind']: k['count'] for k in session.invoke('projects.contents', project_id=pid)['kinds']}
            counts = {'modules': held['components'], 'environments': held['environments'], 'cases': held['cases'],
                      'workflows': held['workflows'], 'schedules': held['schedules']}
            names = {i['id']: i['title'] for i in   # the «cases»: not a specification's own implementation
                     session.invoke('materialization.implementations.list', {}, project_id=pid)['implementations']
                     if not i['own']}
            executions = session.invoke('execution.executions.list', {'limit': 8}, project_id=pid)['executions']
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
            ('Encadenar casos en un flujo', counts['workflows'] > 0, '/suites'),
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
            active = session.invoke('execution.scheduler.status')['running']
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
                    ui.label(local_time(execution['started_at'])).classes('text-gray-500 text-sm')
                    ui.button('Detalle', on_click=guard(lambda e=execution: execution_detail.show(pid, e['id']))) \
                        .props('flat dense')
        ui.label(f'Carpeta del workspace: {session.data_folder()}').classes('text-xs text-gray-500')


def register() -> None:
    protected_page(ROUTE)(home_page)
