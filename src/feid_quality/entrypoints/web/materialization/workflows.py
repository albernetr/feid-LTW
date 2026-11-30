"""Flujos (CR-13): the flows of a project — run one, some of its steps, many or all; copy them; delete them. A flow is
edited in the workbench (`/suites/edit` opens it there). It talks only to capabilities, through the web session."""
from __future__ import annotations

import asyncio

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard
from feid_quality.entrypoints.web.shared import execution_detail, people, run_follow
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
        ui.label('Destildá los que no querés repetir.').classes('text-xs text-gray-500')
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


class _Flows:
    """The page. Dialogs open in `self.stage`, outside the list, so the list can be drawn again while they are open."""

    def __init__(self, project_id: str) -> None:
        self.project_id = project_id
        self.selected: dict[str, bool] = {}
        self.flows: list[dict] = []
        self.stage = ui.element('div')
        self.view = ui.refreshable(self._draw)

    # ------------------------------------------------------------------ running

    async def _follow(self, flow: dict, title: str, **options) -> None:
        with self.stage:
            finished = await run_follow.run_and_follow('WORKFLOW', flow['id'], title, project_id=self.project_id, **options)
            self.view.refresh()
            execution_detail.show(self.project_id, finished['id'])

    async def _batch(self, targets: list[tuple[str, str, str]], title: str) -> None:
        with self.stage:
            summary = await run_follow.run_batch(targets, title, project_id=self.project_id)
            self.view.refresh()
            run_follow.show_batch(summary, self.project_id)

    async def run_one(self, flow: dict) -> None:
        await self._follow(flow, flow['title'])

    async def run_some_steps(self, flow: dict) -> None:
        with self.stage:
            aliases = await _ask_steps(flow)
        if aliases is None:
            return
        if not aliases:
            raise ValueError('Elegí al menos un paso')
        await self._follow(flow, f'{flow["title"]} ({len(aliases)} paso(s) seleccionados)', only_aliases=sorted(aliases))

    async def run_many_times(self, flow: dict) -> None:
        with self.stage:
            count = await _ask_count(f'Ejecutar «{flow["title"]}» varias veces',
                                     'Cada corrida vuelve a sortear sus Sorteos y sus {{random:…}} de forma independiente. '
                                     'Queda registrada en el Historial, no se guarda nada nuevo.', 'Ejecutar')
        if count:
            await self._batch([('WORKFLOW', flow['id'], f'Corrida {n}') for n in range(1, count + 1)],
                              f'Ejecutando «{flow["title"]}» × {count}')

    def _picked(self) -> list[dict]:
        picked = [f for f in self.flows if self.selected.get(f['id'])]
        if not picked:
            raise ValueError('Marca al menos un flujo')
        return picked

    async def run_all(self) -> None:
        await self._batch([('WORKFLOW', f['id'], f['title']) for f in self.flows], f'Ejecutando los {len(self.flows)} flujo(s)')

    async def run_selected(self) -> None:
        picked = self._picked()
        await self._batch([('WORKFLOW', f['id'], f['title']) for f in picked], f'Ejecutando {len(picked)} flujo(s) seleccionados')

    # ------------------------------------------------------------------ copies and deletes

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

    def delete(self, flows: list[dict], question: str) -> None:
        blocked = [f'«{f["title"]}» ({f["used_by"]})' for f in flows if f['used_by']]
        if blocked:
            raise ValueError('No se puede eliminar, lo usan: ' + ', '.join(blocked))

        def remove():
            for flow in flows:
                _invoke('delete', {'workflow_id': flow['id']}, self.project_id)
                self.selected.pop(flow['id'], None)
            ui.notify('Eliminado' if len(flows) == 1 else f'{len(flows)} flujos eliminados', type='positive')
            self.view.refresh()
        with self.stage:
            confirm(question, remove)

    def delete_selected(self) -> None:
        picked = self._picked()
        self.delete(picked, f'¿Eliminar {len(picked)} flujo(s) seleccionados?')

    # ------------------------------------------------------------------ drawing

    def _draw(self) -> None:
        self.flows = _invoke('overview', None, self.project_id)['workflows']
        with ui.row().classes('items-center gap-2'):
            ui.button('Nuevo flujo', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')
            if self.flows:
                for label, icon, color, action in (
                        ('Ejecutar todos los Flujos', 'playlist_play', 'positive', self.run_all),
                        ('Ejecutar seleccionados', 'play_arrow', 'positive', self.run_selected),
                        ('Eliminar seleccionados', 'delete', 'negative', self.delete_selected)):
                    ui.button(label, icon=icon, on_click=guard(action)).props(f'outline color={color} no-caps')
        if not self.flows:
            empty_state('No hay flujos. Agrupa casos en el orden en que deben ejecutarse; cada paso puede apuntar a otro '
                        'ambiente/componente.')
        name_of = people.namer() if self.flows else None
        for flow in self.flows:
            self._card(flow, name_of(flow['created_by']))

    def _card(self, flow: dict, creator: str) -> None:
        with ui.card().classes('w-full'), ui.row().classes('items-center gap-3 w-full no-wrap'):
            ui.checkbox(value=self.selected.get(flow['id'], False),
                        on_change=lambda e: self.selected.__setitem__(flow['id'], e.value)) \
                .props('dense').tooltip('Marcar para «Ejecutar seleccionados»')
            with ui.column().classes('gap-0 grow'):
                with ui.row().classes('items-center gap-2'):
                    ui.label(flow['title']).classes('font-semibold')
                    if flow['last_run']:
                        execution_detail.status_badge(flow['last_run']['status'])
                    if flow['feature']:
                        ui.badge(flow['feature'], color='pink')
                policy = 'se detiene al primer fallo' if flow['on_failure'] == 'STOP' else 'continúa tras fallos'
                parts = [f'{len(flow["aliases"])} casos', ' → '.join(flow['route']), policy, f'{flow["retries"]} reintento(s)']
                if flow['enriched']:
                    parts.append(f'{flow["enriched"]} paso(s) enriquecido(s)')
                ui.label(' · '.join(p for p in parts if p) + f' · creado por {creator}').classes('text-sm text-gray-500')
            for icon, color, tip, action in (
                    ('play_arrow', 'positive', 'Ejecutar', self.run_one),
                    ('checklist', 'positive', 'Ejecutar solo algunos pasos (retest parcial)', self.run_some_steps),
                    ('repeat', 'positive', 'Ejecutar N veces (datos aleatorios distintos en cada una)', self.run_many_times),
                    ('dynamic_feed', 'primary', 'Generar N copias con sus Sorteos ya resueltos', self.variants)):
                ui.button(icon=icon, on_click=guard(lambda action=action: action(flow))).props(f'flat round color={color}').tooltip(tip)
            ui.button(icon='edit', on_click=lambda: ui.navigate.to(f'{EDIT_ROUTE}?id={flow["id"]}')).props('flat round').tooltip('Editar')
            ui.button(icon='content_copy', on_click=guard(lambda: self.clone(flow))).props('flat round').tooltip('Duplicar')
            ui.button(icon='delete', on_click=guard(lambda: self.delete([flow], f'¿Eliminar el flujo «{flow["title"]}»?'))) \
                .props('flat round color=negative').tooltip('Eliminar')


def workflows_list() -> None:
    with frame('Flujos', ROUTE):
        project_id = require_project()
        if project_id:
            _Flows(project_id).view()


def register() -> None:
    protected_page(ROUTE)(workflows_list)
