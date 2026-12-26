"""What the list of requirements offers besides creating one: import it from a source (with the AI model) and export
the project's traceability matrix."""
from __future__ import annotations

import base64
from pathlib import Path

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard
from feid_quality.entrypoints.web.design_system.components.editors import read_upload
from feid_quality.entrypoints.web.shared import report_export

EDIT_ROUTE = '/stories/edit'
IMPORT_TEXT_EXTENSIONS = ('.md', '.txt', '.csv', '.json')


def open_export_matrix(pid):
    options = report_export.options(report_export.documents(pid, 'matrix'))
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label('Exportar matriz de trazabilidad').classes('text-lg font-semibold')
        ui.label('Toda la Especificación del proyecto: Requisitos, Criterios y Casos de prueba, con su estado.').classes('text-sm text-gray-500')
        template_select = ui.select(options, value=report_export.preferred(options, 'trazabilidad'), label='Plantilla de salida').props('outlined dense').classes('w-full').mark('matrix-export-template')
        kind_select = ui.select({'html': 'HTML', 'pdf': 'PDF', 'docx': 'Word', 'md': 'Markdown'}, value='html', label='Formato').props('outlined dense').classes('w-full')

        async def do_export():
            await report_export.download(pid, {'kind': 'matrix', 'document_key': template_select.value, 'format': kind_select.value})
            dialog.close()
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Exportar', icon='download', on_click=guard(do_export)).props('color=primary').mark('matrix-export-confirm')
    dialog.open()


def open_import(pid):
    """Pasted text, a file (.md/.txt/.csv/.json) or an image, and/or a URL, combined into one source for
    generate_from_source(); the result (a story and candidate test cases) is reviewed here before anything is
    saved."""
    source = {'image_b64': None, 'image_media_type': None, 'image_name': None}
    bundle = {'result': None}

    with ui.dialog() as dialog, ui.card().classes('w-full').style('max-width:640px'):
        ui.label('Importar desde texto, archivo, imagen o URL').classes('text-lg font-semibold')
        ui.label('Arma un borrador de requisito y sus casos de prueba; lo revisas aquí antes de que se guarde algo.').classes('text-sm text-gray-500')

        text_area = ui.textarea('Texto fuente (pégalo, o cárgalo con el archivo o la URL de abajo)').props('outlined autogrow').classes('w-full').mark('story-import-text')

        async def on_text_file(event):
            # never guard(): on_upload needs the event and guard() never forwards it
            try:
                ext = Path(event.file.name).suffix.lower()
                if ext not in IMPORT_TEXT_EXTENSIONS:
                    raise ValueError(f'Extensión no soportada «{ext or event.file.name}»: usa .md, .txt, .csv o .json')
                raw = await read_upload(event)
                try:
                    text_area.set_value(raw.decode('utf-8'))
                except UnicodeDecodeError as exc:
                    raise ValueError(f'No se pudo leer «{event.file.name}» como texto (¿no es UTF-8?)') from exc
            except Exception as exc:
                ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
        ui.upload(label='Archivo de texto (.md/.txt/.csv/.json)', on_upload=on_text_file, auto_upload=True) \
            .props('flat bordered accept=".md,.txt,.csv,.json"').classes('w-full')

        image_label = ui.label('').classes('text-xs text-gray-500')

        async def on_image(event):
            try:
                raw = await read_upload(event)
                source['image_b64'] = base64.b64encode(raw).decode('ascii')
                source['image_media_type'] = event.file.content_type or 'image/png'
                source['image_name'] = event.file.name
                image_label.set_text(f'Imagen cargada: {event.file.name}')
            except Exception as exc:
                ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
        ui.upload(label='O una imagen (captura, diagrama, historia escrita a mano)', on_upload=on_image, auto_upload=True) \
            .props('flat bordered accept="image/*"').classes('w-full').mark('story-import-image')

        with ui.row().classes('w-full gap-2 items-center'):
            url_input = ui.input('O una URL').props('outlined dense').classes('grow').mark('story-import-url')

            async def fetch_url():
                found = await run.io_bound(session.in_background('requirements.drafts.page_text', {'url': url_input.value or ''}))
                text_area.set_value(found['text'])
                ui.notify('Texto traído de la URL', type='positive')
            ui.button('Traer texto', on_click=guard(fetch_url)).props('outline dense').mark('story-import-fetch-url')

        @ui.refreshable
        def preview_view():
            if not bundle['result']:
                return
            story, cases = bundle['result']['requirement'], bundle['result']['test_cases']
            with ui.card().classes('w-full bg-blue-50').props('flat'):
                ui.label('Vista previa').classes('font-semibold')
                ui.label(f'Requisito: {story["title"]}').classes('text-sm font-medium')
                for c in story['criteria']:
                    ui.label(f'• {c["text"]}').classes('text-xs text-gray-600 ml-3')
                if cases:
                    ui.label(f'{len(cases)} caso(s) de prueba:').classes('text-sm font-medium mt-2')
                    for tc in cases:
                        ui.label(f'• {tc["title"]}').classes('text-xs text-gray-600 ml-3')

                def confirm_import():
                    saved = session.invoke('requirements.drafts.save', {'requirement': story, 'test_cases': cases, 'source': 'import'},
                                           project_id=pid)
                    dialog.close()
                    session.notify_next(f'Importado: 1 requisito y {len(cases)} caso(s) de prueba', type='positive')
                    ui.navigate.to(f'{EDIT_ROUTE}?id={saved["requirement_id"]}')
                ui.button('Confirmar importación', icon='check', on_click=guard(confirm_import)).props('color=primary').mark('story-import-confirm')
        preview_view()

        async def generate():
            bundle['result'] = await run.io_bound(session.in_background('requirements.drafts.from_source', {
                'text': text_area.value or '', 'image_base64': source['image_b64'],
                'image_media_type': source['image_media_type'] or 'image/png'}, project_id=pid))
            preview_view.refresh()
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Generar propuesta', icon='auto_awesome', on_click=guard(generate)).props('color=primary').mark('story-import-generate')
    dialog.open()
