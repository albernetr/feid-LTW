"""Flujos (CR-13): the flows of a project — run one, some of its steps, many or all; copy them; delete them. A flow is
edited in the workbench (`/suites/edit` opens it there). It talks only to capabilities, through the web session."""
from __future__ import annotations

import asyncio

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import empty_state
from feid_quality.entrypoints.web.shared.run_page import RunPage
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

ROUTE, EDIT_ROUTE = '/suites', '/suites/edit'
MAX_TIMES = 500


def _invoke(capability: str, payload: dict | None, project_id: str) -> dict:
    return session.invoke(f'materialization.workflows.{capability}', payload, project_id=project_id)


def _ask_count(title: str, hint: str, accept_label: str) -> asyncio.Future:
    """How many (None: cancelled)."""
    answer = asyncio.get_running_loop().create_future()
    with ui.dialog() as dialog, ui.card().classes('w-80').mark('flow-count'):
        ui.label(title).classes('text-lg font-semibold')
        ui.label(hint).classes('text-sm text-gray-500')
        count = ui.number('Cantidad', value=10, min=1, max=MAX_TIMES, precision=0).props('outlined dense autofocus').classes('w-full')
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=lambda: dialog.submit(None)).props('flat')
            ui.button(accept_label, icon='play_arrow', on_click=lambda: dialog.submit(int(count.value or 0))).props('color=primary')
    return _answer(dialog, answer)


def _ask_steps(flow: dict) -> asyncio.Future:
    """Which steps to run (None: cancelled). What the others answered last time is still there for the chosen ones."""
    answer = asyncio.get_running_loop().create_future()
    with ui.dialog() as dialog, ui.card().classes('w-96').mark('flow-steps'):
        ui.label(f'Pasos a correr de «{flow["title"]}»').classes('text-lg font-semibold')
        ui.label('Desmarca los que no quieres repetir.').classes('text-xs text-gray-500')
        with ui.column().classes('w-full gap-0').style('max-height:50vh;overflow:auto'):
            checks = {alias: ui.checkbox(alias, value=True) for alias in flow['aliases']}
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=lambda: dialog.submit(None)).props('flat')
            ui.button('Ejecutar', icon='play_arrow',
                      on_click=lambda: dialog.submit([alias for alias, c in checks.items() if c.value])).props('color=primary')
    return _answer(dialog, answer)


def _answer(dialog: ui.dialog, answer: asyncio.Future) -> asyncio.Future:
    async def wait():
        result = await dialog
        if not answer.done():
            answer.set_result(result)
    asyncio.get_running_loop().create_task(wait())
    return answer


class _Flows(RunPage):
    target_type = 'WORKFLOW'
    labels = {'none': 'Marca al menos un flujo', 'all': 'Ejecutando los {} flujo(s)',
              'selected': 'Ejecutando {} flujo(s) seleccionados', 'remove': '¿Eliminar {} flujo(s) seleccionados?',
              'one_removed': 'Flujo eliminado', 'removed': '{} flujos eliminados',
              'all_button': 'Ejecutar todos los Flujos', 'selected_button': 'Ejecutar seleccionados',
              'remove_button': 'Eliminar seleccionados'}

    def load(self) -> list[dict]:
        return _invoke('overview', None, self.project_id)['workflows']

    def remove(self, item: dict) -> None:
        _invoke('delete', {'workflow_id': item['id']}, self.project_id)

    # ------------------------------------------------------------------ running and copies

    async def run_some_steps(self, flow: dict) -> None:
        with self.stage:
            aliases = await _ask_steps(flow)
        if aliases is None:
            return
        if not aliases:
            raise ValueError('Elige al menos un paso')
        await self.follow(flow, f'{flow["title"]} ({len(aliases)} paso(s) seleccionados)', only_aliases=sorted(aliases))

    async def run_many_times(self, flow: dict) -> None:
        with self.stage:
            count = await _ask_count(f'Ejecutar «{flow["title"]}» varias veces',
                                     'Cada corrida vuelve a sortear sus Sorteos y sus {{random:…}} de forma independiente. '
                                     'Queda registrada en el Historial, no se guarda nada nuevo.', 'Ejecutar')
        if count:
            await self.batch([(flow['id'], f'Corrida {n}') for n in range(1, count + 1)], f'Ejecutando «{flow["title"]}» × {count}')

    async def variants(self, flow: dict) -> None:
        with self.stage:
            count = await _ask_count(f'Generar copias de «{flow["title"]}»',
                                     'Crea N flujos nuevos, cada uno con sus Sorteos ya resueltos a valores fijos — quedan '
                                     'como flujos propios, editables y re-ejecutables.', 'Generar')
            if not count:
                return
            made = await run.io_bound(session.in_background(
                'materialization.workflows.variants', {'workflow_id': flow['id'], 'count': count}, project_id=self.project_id))
            ui.notify(f'{len(made["workflows"])} flujo(s) generado(s)', type='positive')
        self.view.refresh()

    def clone(self, flow: dict) -> None:
        made = _invoke('clone', {'workflow_id': flow['id']}, self.project_id)['workflow']
        ui.notify(f'Creado «{made["title"]}»', type='positive')
        self.view.refresh()

    # ------------------------------------------------------------------ drawing

    def new_button(self) -> None:
        ui.button('Nuevo flujo', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')

    def empty(self) -> None:
        empty_state('No hay flujos. Agrupa casos en el orden en que deben ejecutarse; cada paso puede apuntar a otro '
                    'ambiente/componente.')

    def describe(self, flow: dict, creator: str) -> None:
        self.title_row(flow, flow['feature'])
        policy = 'se detiene al primer fallo' if flow['on_failure'] == 'STOP' else 'continúa tras fallos'
        parts = [f'{len(flow["aliases"])} casos', ' → '.join(flow['route']), policy, f'{flow["retries"]} reintento(s)']
        if flow['enriched']:
            parts.append(f'{flow["enriched"]} paso(s) enriquecido(s)')
        ui.label(' · '.join(p for p in parts if p) + f' · creado por {creator}').classes('text-sm text-gray-500')

    def actions(self, flow: dict) -> None:
        self.action('play_arrow', 'Ejecutar', lambda: self.run_one(flow), 'positive')
        self.action('checklist', 'Ejecutar solo algunos pasos (retest parcial)', lambda: self.run_some_steps(flow), 'positive')
        self.action('repeat', 'Ejecutar N veces (datos aleatorios distintos en cada una)', lambda: self.run_many_times(flow), 'positive')
        self.action('dynamic_feed', 'Generar N copias con sus Sorteos ya resueltos', lambda: self.variants(flow), 'primary')
        self.action('edit', 'Editar', lambda: ui.navigate.to(f'{EDIT_ROUTE}?id={flow["id"]}'))
        self.action('content_copy', 'Duplicar', lambda: self.clone(flow))
        self.action('delete', 'Eliminar', lambda: self.delete([flow], f'¿Eliminar el flujo «{flow["title"]}»?'), 'negative')


def workflows_list() -> None:
    with frame('Flujos', ROUTE):
        project_id = require_project()
        if project_id:
            _Flows(project_id).view()


def register() -> None:
    protected_page(ROUTE)(workflows_list)
