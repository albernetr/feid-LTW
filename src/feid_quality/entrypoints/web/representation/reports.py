"""Reportes (CR-24): a screen per kind, to take one document of one, several or every record of it. It talks only to
capabilities, through the web session."""
from __future__ import annotations

import dataclasses

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import empty_state, guard
from feid_quality.entrypoints.web.shared import report_export
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

STORIES_ROUTE, TEST_CASES_ROUTE = '/reports/user-story', '/reports/test-case'
CASES_ROUTE, SUITES_ROUTE = '/reports/case', '/reports/suite-group'
EVIDENCE_ROUTE, MATRIX_ROUTE = '/reports/evidence', '/reports/matrix'
HEADER_MODES = {'per_item': 'Por cada elemento (como reportes separados, en un solo documento)',
                'single': 'Único para todo el documento'}
DEFAULT_DOCUMENT = ''


@dataclasses.dataclass(frozen=True)
class Report:
    kind: str
    label: str
    route: str


REPORTS = (Report('story', 'Historias de usuario', STORIES_ROUTE), Report('test_case', 'Casos de prueba', TEST_CASES_ROUTE),
           Report('case', 'Casos ejecutables (API/UI)', CASES_ROUTE), Report('suite', 'Suites', SUITES_ROUTE),
           Report('evidence', 'Evidencias de ejecución', EVIDENCE_ROUTE), Report('matrix', 'Matriz de trazabilidad', MATRIX_ROUTE))


class _Screen:
    def __init__(self, report: Report, project_id: str) -> None:
        self.report = report
        self.project_id = project_id
        self.items: list[dict] = []
        self.chosen: set[str] = set()
        if report.kind == 'matrix':
            ui.label('Toda la especificación del proyecto: historias, criterios y casos de prueba, con su estado.') \
                .classes('text-sm text-gray-500')
        else:
            found = session.invoke('representation.reports.items', {'kind': report.kind}, project_id=project_id)
            self.items = found['items']
            if not self.items:
                empty_state('No hay elementos de este tipo en el proyecto activo.')
                return
            self._choice(found['total'])
        self._controls()

    # ------------------------------------------------------------------ which ones

    def _choice(self, total: int) -> None:
        self.boxes: dict[str, ui.checkbox] = {}
        self.rows: dict[str, ui.row] = {}
        if total > len(self.items):
            ui.label(f'Las {len(self.items)} más recientes de {total}.').classes('text-sm text-gray-500')
        with ui.row().classes('items-center gap-3 w-full'):
            self.every = ui.checkbox('Seleccionar todos', on_change=self._choose_shown).props('dense').mark('report-all')
            self.count = ui.label('0 seleccionado(s)').classes('text-sm text-gray-500')
            ui.space()
            self.filter = ui.input(placeholder='Filtrar', on_change=self._show).props('outlined dense clearable') \
                .classes('w-64').mark('report-filter')
        with ui.column().classes('w-full gap-0').style('max-height:320px;overflow:auto'):
            for item in self.items:
                with ui.row().classes('items-center gap-2 no-wrap') as self.rows[item['id']]:
                    self.boxes[item['id']] = ui.checkbox(
                        on_change=lambda e, i=item['id']: self._choose(i, e.value)).props('dense')
                    ui.label(item['name'] or '(sin nombre)').classes('text-sm')
                    ui.label(item['detail']).classes('text-xs text-gray-500')

    def _shown(self) -> list[str]:
        wanted = (self.filter.value or '').strip().casefold()
        return [i['id'] for i in self.items if wanted in f'{i["name"]} {i["detail"]}'.casefold()]

    def _show(self) -> None:
        shown = set(self._shown())
        for item_id, row in self.rows.items():
            row.set_visibility(item_id in shown)

    def _choose(self, item_id: str, value: bool) -> None:
        (self.chosen.add if value else self.chosen.discard)(item_id)
        self.count.set_text(f'{len(self.chosen)} seleccionado(s)')

    def _choose_shown(self) -> None:
        """Those the filter shows: what it hides keeps its mark."""
        for item_id in self._shown():
            self.boxes[item_id].value = self.every.value

    # ------------------------------------------------------------------ how, and the document

    def _controls(self) -> None:
        found = report_export.documents(self.project_id, self.report.kind)
        self.designs = {d['key'] for d in found if d['design']}
        self.document = ui.select({DEFAULT_DOCUMENT: 'Por defecto', **report_export.options(found)}, value=DEFAULT_DOCUMENT,
                                  label='Plantilla de salida / Diseño visual').props('outlined dense').classes('w-full') \
            .mark('report-document')
        self.header_mode = ui.select(HEADER_MODES, value='per_item', label='Encabezado y pie del diseño (con varios elementos)') \
            .props('outlined dense').classes('w-full').mark('report-header-mode')
        self.header_mode.bind_visibility_from(self.document, 'value', lambda key: key in self.designs)
        self.format = ui.select({f: label for f, label, _ in report_export.FORMATS}, value='html', label='Formato') \
            .props('outlined dense').classes('w-60')
        with ui.row().classes('items-center gap-2 mt-2'):
            ui.button('Vista previa', icon='open_in_new', on_click=guard(self._preview)).props('outline no-caps') \
                .mark('report-preview')
            ui.button('Generar', icon='download', on_click=guard(self._generate)).props('color=primary no-caps') \
                .mark('report-generate')

    def _payload(self, **more) -> dict:
        return {'kind': self.report.kind, 'ids': [i['id'] for i in self.items if i['id'] in self.chosen],
                'document_key': self.document.value or None, 'header_mode': self.header_mode.value, **more}

    async def _preview(self) -> None:
        await report_export.open_in_tab(self.project_id, self._payload())

    async def _generate(self) -> None:
        await report_export.download(self.project_id, self._payload(format=self.format.value))


def _page(report: Report):
    def page() -> None:
        with frame(f'Reporte · {report.label}', report.route):
            project_id = require_project()
            if project_id:
                _Screen(report, project_id)
    page.__name__ = f'report_{report.kind}_page'
    return page


def register() -> None:
    for report in REPORTS:
        protected_page(report.route)(_page(report))
