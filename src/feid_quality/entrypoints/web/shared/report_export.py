"""A report from any screen (CR-24): of a requirement, a test case, an executable test, a suite or the matrix, as a file
or in a tab, with the output document chosen."""
from __future__ import annotations

import base64
import json

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard

FORMATS = (('html', 'HTML', 'download'), ('pdf', 'PDF', 'picture_as_pdf'), ('docx', 'Word', 'description'),
           ('md', 'Markdown', 'code'))
REPORTS = 'representation.reports'
DESIGN = ' (diseño visual)'


def documents(project_id: str, kind: str) -> list[dict]:
    """{key, name, design} of the output documents that report can take."""
    return session.invoke(f'{REPORTS}.documents', {'kind': kind}, project_id=project_id)['documents']


def options(found: list[dict]) -> dict[str, str]:
    return {d['key']: d['name'] + (DESIGN if d['design'] else '') for d in found}


def preferred(choices: dict[str, str], word: str) -> str | None:
    """The first document whose name has that word, or else the first one."""
    return next((k for k, name in choices.items() if word in name.lower()), next(iter(choices), None))


async def download(project_id: str, payload: dict) -> None:
    out = await run.io_bound(session.in_background(f'{REPORTS}.export', payload, project_id=project_id))
    ui.download.content(base64.b64decode(out['content_base64']), out['filename'], out['media_type'])
    ui.notify('Reporte generado', type='positive')


async def open_in_tab(project_id: str, payload: dict) -> None:
    left = await run.io_bound(session.in_background(f'{REPORTS}.view', payload, project_id=project_id))
    ui.run_javascript(f'window.open({json.dumps("/evidence/" + left["record_id"] + "/" + left["file"])}, "_blank")')


def menu_items(project_id: str, payload: dict) -> None:
    """Preview and every format, inside a menu or a row."""
    ui.button('Vista previa', icon='open_in_new', on_click=guard(lambda: open_in_tab(project_id, payload))) \
        .props('flat dense no-caps')
    for fmt, label, icon in FORMATS:
        ui.button(label, icon=icon, on_click=guard(lambda fmt=fmt: download(project_id, {**payload, 'format': fmt}))) \
            .props('flat dense no-caps')


def panel(project_id: str, kind: str, record: dict | None, mark: str, unsaved: str, word: str = '',
          viewer: str = '') -> None:
    """`record`: the saved requirement or test case; `unsaved`: what to say while there is none; `viewer`: the route
    where it is read on the screen."""
    if not record:
        ui.label(unsaved).classes('text-sm text-gray-400')
        return
    choices = options(documents(project_id, kind))
    if not choices:
        ui.label('No hay plantillas de salida disponibles.').classes('text-sm text-gray-400')
        return
    choice = ui.select(choices, value=preferred(choices, word), label='Plantilla de salida') \
        .props('outlined dense').classes('w-full').mark(f'{mark}-template')

    def payload(**more) -> dict:
        return {'kind': kind, 'ids': [record['id']], 'document_key': choice.value, **more}

    if viewer:
        ui.button('Abrir en el visor', icon='tab', on_click=lambda: ui.navigate.to(f'{viewer}?id={record["id"]}', new_tab=True)) \
            .props('flat dense no-caps').classes('w-full').mark(f'{mark}-viewer') \
            .tooltip('Leerlo en pantalla, con las secciones que la plantilla separa como pestañas')
    ui.button('Vista previa', icon='open_in_new', on_click=guard(lambda: open_in_tab(project_id, payload()))) \
        .props('flat dense no-caps').classes('w-full').mark(f'{mark}-preview')
    with ui.row().classes('gap-1 w-full').style('flex-wrap:wrap'):
        for fmt, label, icon in FORMATS:
            ui.button(label, icon=icon, on_click=guard(lambda fmt=fmt: download(project_id, payload(format=fmt)))) \
                .props('flat dense no-caps').mark(f'{mark}-{fmt}')
