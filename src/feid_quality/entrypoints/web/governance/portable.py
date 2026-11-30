"""Importar / Exportar (CR-23): packages that carry work between installations, the diagnostics of this one and starting
it from zero. It talks only to capabilities, through the web session."""
from __future__ import annotations

import base64
import datetime as dt

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, guard
from feid_quality.entrypoints.web.design_system.components.editors import read_upload
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

ROUTE = '/portable'
MAX_ZIP = 50_000_000   # portable.import says so too
SCOPES = {'workspace': 'Todo el workspace', 'project': 'Solo el proyecto activo', 'selection': 'Flujos y casos seleccionados'}
STRATEGIES = {'merge': 'Fusionar (deja como está lo que ya existe)', 'replace': 'Reemplazar lo que ya existe',
              'copy': 'Importar como copia nueva'}
DONE = {'new': 'nuevo(s)', 'replaced': 'reemplazado(s)', 'kept': 'sin cambios', 'skipped': 'omitido(s)'}


def _download(found: dict) -> None:
    ui.download.content(base64.b64decode(found['content_base64']), found['filename'], found['media_type'])


def _counts(kind: dict) -> str:
    return ', '.join(f'{kind[k]} {label}' for k, label in DONE.items() if kind[k])


class _Export:
    def __init__(self, project_id: str | None) -> None:
        self.project_id = project_id
        scopes = SCOPES if project_id else {'workspace': SCOPES['workspace']}
        with ui.card().classes('w-full'):
            ui.label('Exportar').classes('text-lg font-semibold')
            ui.label('Nunca lleva secretos, variables sensibles, headers de autorización ni lo que se recibió al ejecutar. '
                     'Las programaciones viajan desactivadas.').classes('text-sm text-gray-500')
            self.scope = ui.select(scopes, value='project' if project_id else 'workspace', label='Qué exportar') \
                .props('outlined dense').classes('w-72').mark('export-scope')
            with ui.column().classes('w-full gap-2').bind_visibility_from(self.scope, 'value', lambda v: v == 'selection'):
                ui.label('Van con lo que necesitan para correr: casos, ambientes, componentes, conjuntos de datos, '
                         'consecutivos y lo que especifican.').classes('text-sm text-gray-500')
                self.workflows = self._pick('Flujos', 'materialization.workflows.list', {}, 'workflows')
                self.cases = self._pick('Casos', 'materialization.implementations.list', {'standalone': True},
                                        'implementations')
            self.history = ui.checkbox('Incluir el historial (sin lo que se envió ni lo que se recibió)') \
                .bind_visibility_from(self.scope, 'value', lambda v: v != 'selection')
            ui.button('Exportar (.zip)', icon='download', on_click=guard(self.export)).props('color=primary no-caps') \
                .mark('export-run')

    def _pick(self, label: str, capability: str, payload: dict, key: str):
        found = session.invoke(capability, payload, project_id=self.project_id)[key] if self.project_id else []
        return ui.select({i['id']: i['title'] for i in found}, multiple=True, label=label, value=[], with_input=True) \
            .props('outlined dense use-chips').classes('w-full')

    async def export(self) -> None:
        scope = self.scope.value
        payload = {'scope': scope, 'history': bool(self.history.value) and scope != 'selection'}
        if scope == 'selection':
            payload.update(workflow_ids=self.workflows.value, implementation_ids=self.cases.value)
        project_id = None if scope == 'workspace' else self.project_id
        _download(await run.io_bound(session.in_background('portable.export', payload, project_id=project_id)))


class _Import:
    def __init__(self) -> None:
        self.content: str | None = None
        self.filename = ''
        with ui.card().classes('w-full'):
            ui.label('Importar').classes('text-lg font-semibold')
            ui.label('Primero se muestra qué haría; nada se escribe hasta que confirmes. Es todo o nada.') \
                .classes('text-sm text-gray-500')
            self.strategy = ui.select(STRATEGIES, value='merge', label='Estrategia').props('outlined dense') \
                .classes('w-80').mark('import-strategy')
            self.strategy.on_value_change(lambda: self.preview())
            ui.upload(label='Elige o arrastra un .zip (hasta 50 MB)', on_upload=self.receive, auto_upload=True, max_files=1,
                      max_file_size=MAX_ZIP, on_rejected=lambda: ui.notify(
                          'Solo un archivo .zip de hasta 50 MB', type='negative')) \
                .props('accept=.zip flat bordered').classes('w-full')
            self.box = ui.column().classes('w-full gap-2')

    async def receive(self, event) -> None:
        self.content = base64.b64encode(await read_upload(event)).decode('ascii')
        self.filename = event.file.name
        event.sender.reset()     # so another one, or the same one corrected, can be chosen
        await self.preview()

    def _payload(self) -> dict:
        return {'content_base64': self.content, 'strategy': self.strategy.value}

    async def preview(self) -> None:
        if self.content is None:
            return
        payload = self._payload()
        self.box.clear()
        with self.box:
            ui.spinner()
        try:
            found = await run.io_bound(session.in_background('portable.preview', payload))
        except ValueError as exc:
            self.box.clear()
            with self.box, ui.row().classes('items-center gap-2 no-wrap'):
                ui.icon('error', color='negative')
                ui.label(f'{self.filename}: no se puede importar. {exc}').classes('text-sm text-red-700')
            return
        if payload != self._payload():      # another package or strategy meanwhile
            return
        self.box.clear()
        with self.box:
            self._show(found)

    def _show(self, found: dict) -> None:
        made = f' · exportado el {dt.datetime.fromisoformat(found["created_at"]).astimezone():%Y-%m-%d %H:%M}' \
            if found['created_at'] else ''
        ui.label(f'{self.filename} · {SCOPES.get(found["scope"], "paquete")}{made}').classes('font-semibold')
        if found['projects']:
            ui.label('Proyectos: ' + ', '.join(found['projects'])).classes('text-sm')
        with ui.element('div').classes('grid gap-x-6 gap-y-1 text-sm').style('grid-template-columns: auto auto 1fr'):
            for kind in found['kinds']:
                ui.label(kind['label'])
                ui.label(str(kind['total'])).classes('text-right')
                ui.label(_counts(kind)).classes('text-gray-600')
        for warning in found['warnings']:
            with ui.row().classes('items-center gap-2 no-wrap'):
                ui.icon('warning', color='warning')
                ui.label(warning[:1].upper() + warning[1:]).classes('text-sm')
        if any(k['new'] or k['replaced'] for k in found['kinds']):
            self.accept = ui.button('Confirmar importación', icon='check', on_click=guard(self.apply)) \
                .props('color=primary no-caps').mark('import-confirm')
        else:
            ui.label('No hay nada que importar: todo lo que trae ya está aquí.').classes('text-sm text-gray-500')

    async def apply(self) -> None:
        self.accept.props('loading')
        try:
            found = await run.io_bound(session.in_background('portable.import', self._payload()))
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)
            await self.preview()
            return
        totals = {k: sum(kind[k] for kind in found['kinds']) for k in DONE}
        session.notify_next('Importación completada: ' + _counts(totals), type='positive')
        ui.navigate.reload()


def _diagnostics() -> None:
    with ui.card().classes('w-full'):
        ui.label('Diagnóstico').classes('text-lg font-semibold')
        ui.label('Versiones, cuánto hay de cada cosa, los ambientes y el registro reciente, sin secretos, para reportar '
                 'problemas.').classes('text-sm text-gray-500')

        async def download() -> None:
            _download(await run.io_bound(session.in_background('workspace.diagnostics', {})))
        ui.button('Descargar diagnóstico', icon='bug_report', on_click=guard(download)).props('outline no-caps')


def _danger() -> None:
    with ui.card().classes('w-full border-2 border-red-300'):
        ui.label('Zona de peligro').classes('text-lg font-semibold text-red-700')
        ui.label('Borra permanentemente TODO: proyectos, componentes, ambientes, historias, casos, flujos, programaciones, '
                 'historial, defectos, usuarios, modelos de IA, la memoria del asistente y la configuración. No se puede '
                 'deshacer; exporta antes si quieres conservar algo. Los secretos guardados en el Administrador de '
                 'credenciales no se tocan.').classes('text-sm text-gray-600')
        keep = ui.checkbox('Conservar evidencias (capturas, trazas y videos)', value=False)
        stage = ui.element('div')

        async def reset() -> None:
            await run.io_bound(session.in_background('workspace.reset', {'confirmation': 'REINICIAR',
                                                                          'keep_evidence': bool(keep.value)}))
            session.sign_out()       # whoever asked no longer exists here either
            ui.navigate.to('/login')

        def ask() -> None:
            with stage:
                confirm('Esto borra TODO el workspace y no se puede deshacer.', reset, 'Borrar todo y reiniciar',
                        phrase='REINICIAR')
        ui.button('Reiniciar workspace (borra todo)', icon='delete_forever', on_click=ask) \
            .props('outline color=negative no-caps')


def portable() -> None:
    with frame('Importar y exportar', ROUTE):
        _Export(session.active_project_id())
        _Import()
        _diagnostics()
        _danger()


def register() -> None:
    protected_page(ROUTE)(portable)
