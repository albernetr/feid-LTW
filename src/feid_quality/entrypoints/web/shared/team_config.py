"""«Exportar / importar configuración del equipo» (CR-25): what the whole team needs the same and cannot go to git, in one
file sealed with a phrase. The same card in Modelos de IA and in Base de datos."""
from __future__ import annotations

import base64

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard
from feid_quality.entrypoints.web.design_system.components.editors import read_upload

MAX_FILE = 1_000_000


class _Card:
    def __init__(self, on_imported) -> None:
        self.on_imported = on_imported
        self.file: str | None = None
        with ui.card().classes('w-full'):
            ui.label('Exportar / importar configuración del equipo').classes('text-lg font-semibold')
            ui.label('Los modelos de IA (con su clave) y la conexión a la base de datos (con su contraseña) en un solo archivo '
                     'cifrado: lo que no puede ir a git y el equipo necesita igual. Comparte la frase por un canal distinto del '
                     'archivo (nunca en el mismo correo o chat).').classes('text-sm text-gray-500')
            with ui.row().classes('w-full gap-8'):
                with ui.column().classes('gap-2'):
                    self._export()
                with ui.column().classes('gap-2'):
                    self._import()

    def _export(self) -> None:
        ui.label('Exportar').classes('font-semibold')
        models = ui.checkbox('Modelos de IA', value=True).mark('team-config-export-models')
        storage = ui.checkbox('Base de datos', value=True).mark('team-config-export-db')
        phrase = self._phrase('team-config-export-phrase')

        async def export() -> None:
            out = await run.io_bound(session.in_background('governance.team_config.export', {
                'phrase': self._given(phrase), 'models': models.value, 'storage': storage.value}))
            phrase.set_value('')
            ui.download.content(base64.b64decode(out['content_base64']), out['filename'], 'application/json')
            ui.notify('Archivo descargado. Comparte la frase por un canal aparte.', type='positive')
        ui.button('Exportar', icon='download', on_click=guard(export)).props('color=primary no-caps') \
            .mark('team-config-export-submit')

    def _import(self) -> None:
        ui.label('Importar').classes('font-semibold')

        async def receive(event) -> None:
            self.file = base64.b64encode(await read_upload(event)).decode('ascii')
            chosen.set_text(f'«{event.file.name}» listo: escribe la frase y pulsa Importar.')
            event.sender.reset()
        ui.upload(label='Elige el archivo', on_upload=receive, auto_upload=True, max_files=1, max_file_size=MAX_FILE,
                  on_rejected=lambda: ui.notify('Solo un archivo .json de hasta 1 MB', type='negative')) \
            .props('accept=.json flat bordered').classes('w-64').mark('team-config-import-upload')
        chosen = ui.label('').classes('text-xs text-gray-500')
        phrase = self._phrase('team-config-import-phrase')

        async def load() -> None:
            if self.file is None:
                raise ValueError('Primero elige el archivo exportado por tu equipo')
            out = await run.io_bound(session.in_background('governance.team_config.import', {
                'phrase': self._given(phrase), 'content_base64': self.file}))
            self.file = None
            for text, options in _told(out):
                session.notify_next(text, **options)
            self.on_imported()
        ui.button('Importar', icon='upload', on_click=guard(load)).props('outline no-caps').mark('team-config-import-submit')

    @staticmethod
    def _phrase(mark: str) -> ui.input:
        return ui.input('Frase de cifrado', password=True, password_toggle_button=True).props('outlined dense') \
            .classes('w-64').mark(mark)

    @staticmethod
    def _given(phrase: ui.input) -> str:
        if not (phrase.value or '').strip():
            raise ValueError('Indica la frase de cifrado')
        return phrase.value.strip()


def _told(out: dict) -> list[tuple[str, dict]]:
    done = (['la conexión a la base de datos'] if out['storage'] else []) + \
        ([f'{len(out["models"])} modelo(s) de IA'] if out['models'] else [])
    told = [('Importado: ' + (' y '.join(done) or 'nada nuevo') + '. Nada se puso en uso solo.', {'type': 'positive'})]
    if out['unauthorized']:
        told.append((f'Llegan sin autorizar: {", ".join(out["unauthorized"])}. Activa «Permitir enviar datos fuera de esta '
                     'máquina» en cada uno para usarlo.', {'type': 'warning', 'multi_line': True}))
    return told + [(f'Se omitió el modelo «{s["name"]}»: {s["reason"]}', {'type': 'warning', 'multi_line': True})
                   for s in out['skipped']]


def card(on_imported=ui.navigate.reload) -> None:
    _Card(on_imported)
