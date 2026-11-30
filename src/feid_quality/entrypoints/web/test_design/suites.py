"""Suites (CR-14): flows and loose tests that run together for one combined result. Unlike a flow (ONE ordered sequence
of chained steps) nothing is chained between its members: they share the environment (for the loose tests) and the
report. A suite is edited in the workbench (`/suite-groups/edit` opens it there)."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import empty_state, guard
from feid_quality.entrypoints.web.shared import spec_export
from feid_quality.entrypoints.web.shared.run_page import RunPage
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

ROUTE, EDIT_ROUTE = '/suite-groups', '/suite-groups/edit'


class _Suites(RunPage):
    target_type = 'SUITE'
    labels = {'none': 'Marca al menos una suite', 'all': 'Ejecutando las {} suite(s)',
              'selected': 'Ejecutando {} suite(s) seleccionadas', 'remove': '¿Eliminar {} suite(s) seleccionadas?',
              'one_removed': 'Suite eliminada', 'removed': '{} suites eliminadas',
              'all_button': 'Ejecutar todas las Suites', 'selected_button': 'Ejecutar seleccionadas',
              'remove_button': 'Eliminar seleccionadas'}

    def load(self) -> list[dict]:
        return session.invoke('test_design.suites.overview', project_id=self.project_id)['suites']

    def remove(self, item: dict) -> None:
        session.invoke('test_design.suites.delete', {'suite_id': item['id']}, project_id=self.project_id)

    async def report(self, suite: dict, fmt: str | None) -> None:
        """As a file, or in a new tab (no format)."""
        payload = {'kind': 'suite', 'target_id': suite['id']}
        if fmt is None:
            await spec_export.open_in_tab(self.project_id, payload, spec_export.HEALTH)
            return
        await spec_export.download(self.project_id, {**payload, 'format': fmt}, spec_export.HEALTH)
        ui.notify('Reporte generado', type='positive')

    def new_button(self) -> None:
        ui.button('Nueva suite', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')

    def empty(self) -> None:
        empty_state('No hay suites. Una suite junta varios Flujos y/o Casos sueltos para correrlos todos de una vez.')

    def describe(self, suite: dict, creator: str) -> None:
        self.title_row(suite)
        policy = 'se detiene al primer fallo' if suite['on_failure'] == 'STOP' else 'continúa tras fallos'
        ui.label(f'{suite["flows"]} flujo(s) · {suite["cases"]} caso(s) suelto(s)'
                 + (f' en {suite["environment"]}' if suite['cases'] and suite['environment'] else '')
                 + f' · {policy} · creado por {creator}').classes('text-sm text-gray-500')

    def actions(self, suite: dict) -> None:
        self.action('play_arrow', 'Ejecutar', lambda: self.run_one(suite), 'positive')
        with ui.button(icon='assessment').props('flat round').tooltip('Reporte'), ui.menu().props('auto-close'), ui.column().classes('p-2 gap-1'):
            for label, icon, fmt in [('Vista previa', 'open_in_new', None)] + [(f[1], f[2], f[0]) for f in spec_export.FORMATS]:
                ui.button(label, icon=icon, on_click=guard(lambda fmt=fmt: self.report(suite, fmt))).props('flat dense no-caps')
        self.action('edit', 'Editar', lambda: ui.navigate.to(f'{EDIT_ROUTE}?id={suite["id"]}'))
        self.action('delete', 'Eliminar', lambda: self.delete([suite], f'¿Eliminar la suite «{suite["title"]}»?'), 'negative')


def suites_list() -> None:
    with frame('Suites', ROUTE):
        project_id = require_project()
        if project_id:
            _Suites(project_id).view()


def register() -> None:
    protected_page(ROUTE)(suites_list)
