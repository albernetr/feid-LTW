"""«Importar» in the Colecciones of the bench (WB-10): a Postman, Bruno, Insomnia or HAR file becomes a collection.
First what it would bring — its requests, where they go (environments of the project, reused by base URL, or new),
the secrets to create and what is not translated — and only then, all at once, the import."""
from __future__ import annotations

import base64

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard
from feid_quality.entrypoints.web.design_system.components.editors import read_upload

MAX_FILE = 20 * 1024 * 1024
ACCEPT = '.json,.zip,.har'


def import_dialog(wb) -> None:
    state = {'content': None, 'preview': None, 'choices': {}}
    environments = session.invoke('execution.environments.list', project_id=wb.pid)['environments'] if wb.pid else []

    with ui.dialog() as dialog, ui.card().classes('w-[760px] max-w-full'):
        ui.label('Importar una colección').classes('text-lg font-semibold')
        ui.label('De Postman (v2.1, el .json o un .zip con sus ambientes), Bruno (la carpeta en .zip), Insomnia (v4) o '
                 'un HAR. Entra como colección, nunca como pruebas; ningún valor de credencial se importa.') \
            .classes('text-xs text-gray-500')

        async def receive(event):
            content = await read_upload(event)
            event.sender.reset()
            try:
                found = session.invoke('exploration.collections.import_preview',
                                       {'content_base64': base64.b64encode(content).decode('ascii')}, project_id=wb.pid)
            except Exception as exc:
                ui.notify(str(getattr(exc, 'message', exc)), type='negative')
                return
            state.update(content=base64.b64encode(content).decode('ascii'), preview=found,
                         choices={d['key']: _initial(d) for d in found['destinations']})
            title.set_value(found['title'])
            body.refresh()
        ui.upload(label='Elige o arrastra el archivo', on_upload=receive, auto_upload=True, max_files=1,
                  max_file_size=MAX_FILE, on_rejected=lambda: ui.notify('El archivo pasa de 20 MB', type='negative')) \
            .props(f'flat bordered accept="{ACCEPT}"').classes('w-full').mark('wb-import-file')
        with ui.row().classes('w-full items-center gap-3'):
            title = ui.input('Nombre de la colección').props('outlined dense').classes('grow').mark('wb-import-title')
            shared = ui.checkbox('Compartida con el proyecto', value=bool(wb.pid)).mark('wb-import-shared')
            shared.set_enabled(bool(wb.pid))

        @ui.refreshable
        def body():
            found = state['preview']
            if not found:
                return
            folders = f', {found["folders"]} carpeta(s)' if found['folders'] else ''
            envs = f'; trae los ambientes {", ".join(found["environments"])}' if found['environments'] else ''
            ui.label(f'{found["format"]}: {found["requests"]} petición(es){folders}{envs}.') \
                .classes('text-sm font-medium').mark('wb-import-summary')
            if found['destinations']:
                ui.label('A dónde van').classes('text-sm font-medium mt-2')
                if not found['in_project']:
                    ui.label('Sin proyecto activo no hay ambientes: cada petición guarda su dirección completa.') \
                        .classes('text-xs text-amber-700')
                for destination in found['destinations']:
                    _destination_row(destination, state['choices'][destination['key']], environments,
                                     found['in_project'])
            if found['secrets']:
                with ui.expansion(f'Secretos a crear ({len(found["secrets"])})', value=True) \
                        .props('dense').classes('w-full').mark('wb-import-secrets'):
                    ui.label('Sus valores no se importan: créalos en «Secretos» (lista de ambientes) con estos nombres.') \
                        .classes('text-xs text-gray-500')
                    for name, where in found['secrets'].items():
                        ui.label(f'{name} — {where}').classes('text-xs font-mono')
            if found['warnings']:
                with ui.expansion(f'Lo que no se tradujo o cambió ({len(found["warnings"])})') \
                        .props('dense').classes('w-full').mark('wb-import-warnings'):
                    for text in found['warnings']:
                        ui.label(f'• {text}').classes('text-xs')
        body()

        def run_import():
            if not state['content']:
                raise ValueError('Elige primero el archivo')
            choices = [{'key': key, **choice} for key, choice in state['choices'].items()]
            done = session.invoke('exploration.collections.import', {
                'content_base64': state['content'], 'title': (title.value or '').strip() or None,
                'shared': bool(shared.value), 'destinations': choices}, project_id=wb.pid)
            dialog.close()
            made = f'; ambientes nuevos: {", ".join(done["created_environments"])}' if done['created_environments'] else ''
            ui.notify(f'Colección «{done["title"]}» importada con {done["items"]} petición(es){made}', type='positive')
            if done['secrets']:
                ui.notify(f'Faltan {len(done["secrets"])} secreto(s) por crear para que corran las que los usan',
                          type='warning')
            wb.tree_list.refresh()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Importar', icon='download', on_click=guard(run_import)).props('color=primary') \
                .mark('wb-import-run')
    dialog.open()


def _initial(destination: dict) -> dict:
    choice = {'action': destination['action']}
    if destination['action'] == 'reuse':
        choice['environment_id'] = destination['environment_id']
    return choice


def _destination_row(destination: dict, choice: dict, environments: list, in_project: bool) -> None:
    options = {'none': 'Sin ambiente (dirección completa)'}
    if in_project:
        options = {'create': f'Crear el ambiente «{destination["name"]}»',
                   **{f'env:{e["id"]}': f'Usar «{e["name"]}»' for e in environments}, **options}
    current = f'env:{choice["environment_id"]}' if choice['action'] == 'reuse' else choice['action']

    def chosen(value):
        choice.clear()
        if value.startswith('env:'):
            choice.update(action='reuse', environment_id=value[4:])
        else:
            choice.update(action=value)
        base.set_visibility(value == 'create')
    with ui.row().classes('w-full items-center gap-2 no-wrap').mark('wb-import-destination'):
        with ui.column().classes('gap-0 grow min-w-0'):
            ui.label(destination['base_url'] or destination['key']).classes('text-sm font-mono truncate')
            ui.label(f'{destination["source"]} · {destination["requests"]} petición(es)').classes('text-xs text-gray-500')
        base = ui.input('URL base', value=destination['base_url'] if destination['base_url'].startswith('http') else '',
                        on_change=lambda e: choice.__setitem__('base_url', e.value or '')) \
            .props('outlined dense').classes('w-56')
        base.set_visibility(current == 'create' and not destination['base_url'].startswith('http'))
        ui.select(options, value=current if current in options else 'none', on_change=lambda e: chosen(e.value)) \
            .props('outlined dense options-dense').classes('w-64').mark('wb-import-action')
