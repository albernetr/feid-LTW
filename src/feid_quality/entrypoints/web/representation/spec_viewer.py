"""The report of a requirement or a test case, read on the screen: its document and, as tabs or side by side, the
sections its output document shows apart. It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components.documents import doc_typography, live_doc_html, typography_button
from feid_quality.entrypoints.web.design_system.components.preferences import remembered
from feid_quality.entrypoints.web.design_system.layouts import Panel, pages_view
from feid_quality.entrypoints.web.shared import report_export
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

STORY_ROUTE, TEST_CASE_ROUTE = '/stories/view', '/test-specs/view'
TABS, BESIDE = 'tabs', 'split'


class _Viewer:
    def __init__(self, project_id: str, kind: str, record_id: str, back: str, back_label: str) -> None:
        self.project_id, self.kind, self.record_id = project_id, kind, record_id
        found = report_export.documents(project_id, kind)
        self.designs = {d['key'] for d in found if d['design']}    # drawn whole, with this record's data
        self.choices = report_export.options(found)
        self.document = report_export.preferred(self.choices, 'detallada')
        self.compact, self.set_compact = remembered('spec_viewer_compact', default=True)
        self.mode, self.set_mode = remembered('spec_viewer_mode', default=TABS)
        self.body = ui.refreshable(self._body)
        try:
            title = self._read()['title']
        except ValueError as exc:
            ui.link(back_label, back).classes('text-sm p-4')
            ui.label(str(exc)).classes('text-amber-700 px-4')
            return
        with ui.column().classes('w-full p-4 gap-4 ltw-doc'):
            with ui.row().classes('w-full items-center justify-between no-wrap'):
                with ui.column().classes('gap-0'):
                    ui.link(back_label, f'{back}/edit?id={record_id}').classes('text-sm')
                    ui.label(title).classes('ltw-doc-title text-2xl font-semibold')
                with ui.row().classes('items-center gap-2 no-wrap'):
                    if self.choices:
                        ui.select(self.choices, value=self.document, label='Plantilla de salida').props('outlined dense') \
                            .classes('w-64').mark('viewer-template').on_value_change(lambda e: self._choose(e.value))
                    self.toggle = ui.refreshable(self._mode_button)
                    self.toggle()
                    ui.button(icon='fullscreen_exit' if self.compact else 'fullscreen', on_click=self._toggle_compact) \
                        .props('flat round dense').mark('viewer-toggle-compact') \
                        .tooltip('Ver la página completa' if self.compact else 'Ajustar a la ventana')
                    typography_button(self.body.refresh)
            self.body()

    def _read(self) -> dict:
        return session.invoke('representation.specification_reports.pages', {
            'kind': self.kind, 'record_id': self.record_id,
            'document_key': None if self.document in self.designs else self.document}, project_id=self.project_id)

    def _mode_button(self) -> None:
        ui.button(icon='vertical_split' if self.mode == TABS else 'view_column', on_click=self._toggle_mode) \
            .props('flat round dense').mark('viewer-toggle-mode') \
            .tooltip('Ver las pestañas lado a lado' if self.mode == TABS else 'Volver a pestañas')

    def _toggle_mode(self) -> None:
        self.mode = BESIDE if self.mode == TABS else TABS
        self.set_mode(self.mode)
        self.toggle.refresh()
        self.body.refresh()

    def _toggle_compact(self) -> None:
        self.set_compact(not self.compact)
        ui.navigate.reload()

    def _choose(self, key: str) -> None:
        self.document = key
        self.body.refresh()

    def _body(self) -> None:
        typography = doc_typography()[0]

        def page(number: int, found: dict) -> Panel:
            def draw() -> None:
                # every dynamic value is escaped by the renderer; sanitizing again would drop the links' target
                ui.html(live_doc_html(found['html'], typography), sanitize=False).classes('w-full')
            return Panel(key=f'page{number}', label=found['label'], icon='tab' if number else 'description', render=draw)
        if self.document in self.designs:
            shown = session.invoke('representation.reports.view', {
                'kind': self.kind, 'ids': [self.record_id], 'document_key': self.document}, project_id=self.project_id)
            ui.element('iframe').props(f'src="/evidence/{shown["record_id"]}/{shown["file"]}"')                 .classes('w-full border rounded').style('height:calc(100vh - 170px);min-height:600px')                 .mark('viewer-design')
            return
        with ui.element('div').classes('w-full').style('height:calc(100vh - 170px)' if self.compact else ''):
            pages_view([page(n, p) for n, p in enumerate(self._read()['pages'])], side_by_side=self.mode == BESIDE,
                       fill_height=self.compact)


def _page(kind: str, title: str, back: str, back_label: str):
    def page(id: str = '') -> None:
        with frame(title, back, full_width=True, doc_style=True):
            project_id = require_project()
            if project_id:
                _Viewer(project_id, kind, id, back, back_label)
    page.__name__ = f'{kind}_viewer'
    return page


def register() -> None:
    protected_page(STORY_ROUTE)(_page('story', 'Historia de usuario', '/stories', '← Volver a la historia'))
    protected_page(TEST_CASE_ROUTE)(_page('test_case', 'Caso de prueba', '/test-specs', '← Volver al caso de prueba'))
