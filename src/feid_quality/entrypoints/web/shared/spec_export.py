"""Exporting a report from any screen: of a requirement, a test case or the matrix (CR-8), or of how a suite or an
executable test has done (CR-14)."""
from __future__ import annotations

import base64
import json

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard

FORMATS = (('html', 'HTML', 'download'), ('pdf', 'PDF', 'picture_as_pdf'), ('docx', 'Word', 'description'),
           ('md', 'Markdown', 'code'))
REPORTS = 'representation.specification_reports'
HEALTH = 'representation.health_reports'


def documents(project_id: str) -> dict[str, str]:
    """{key: name} of the output documents the project can choose."""
    found = session.invoke('representation.documents.list', {'target': 'SPECIFICATION'}, project_id=project_id)['documents']
    return {d['key']: d['name'] for d in found}


def preferred(options: dict[str, str], word: str) -> str | None:
    """The first document whose name has that word, or else the first one."""
    return next((k for k, name in options.items() if word in name.lower()), next(iter(options), None))


async def download(project_id: str, payload: dict, reports: str = REPORTS) -> None:
    out = await run.io_bound(session.in_background(f'{reports}.export', payload, project_id=project_id))
    ui.download(base64.b64decode(out['content_base64']), out['filename'])


async def open_in_tab(project_id: str, payload: dict, reports: str = REPORTS) -> None:
    left = await run.io_bound(session.in_background(f'{reports}.view', payload, project_id=project_id))
    ui.run_javascript(f'window.open({json.dumps("/evidence/" + left["record_id"] + "/" + left["file"])}, "_blank")')


def panel(project_id: str, kind: str, record: dict | None, mark: str, unsaved: str, word: str = '') -> None:
    """`record`: the saved requirement or test case; `unsaved`: what to say while there is none."""
    if not record:
        ui.label(unsaved).classes('text-sm text-gray-400')
        return
    options = documents(project_id)
    if not options:
        ui.label('No hay plantillas de salida disponibles.').classes('text-sm text-gray-400')
        return
    choice = ui.select(options, value=preferred(options, word), label='Plantilla de salida') \
        .props('outlined dense').classes('w-full').mark(f'{mark}-template')

    def payload(**more) -> dict:
        return {'kind': kind, 'record_id': record['id'], 'document_key': choice.value, **more}

    async def preview():
        await open_in_tab(project_id, payload())

    async def export(fmt):
        await download(project_id, payload(format=fmt))
        ui.notify('Reporte generado', type='positive')
    ui.button('Vista previa', icon='open_in_new', on_click=guard(preview)).props('flat dense no-caps').classes('w-full') \
        .mark(f'{mark}-preview')
    with ui.row().classes('gap-1 w-full').style('flex-wrap:wrap'):
        for fmt, label, icon in FORMATS:
            ui.button(label, icon=icon, on_click=guard(lambda fmt=fmt: export(fmt))).props('flat dense no-caps') \
                .mark(f'{mark}-{fmt}')
