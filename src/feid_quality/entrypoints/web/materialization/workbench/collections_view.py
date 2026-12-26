"""Collections in the workbench (E6.2b-2f): the second level of permanence — what someone keeps at hand without it
being a test of the project. The «Colecciones» section of the tree; «Guardar» of a new tab, which asks only where
(a test of the project, or a collection); «Agregar a colección» from a tab or a history record, with its response
pinned if wanted; an item's details (its note, pin or unpin the response, «Convertir en prueba»); and exporting a
collection or one page to Markdown, HTML, PDF or Word, or copying it as a brief for an agent. Running an item never
counts."""
from __future__ import annotations

import base64
from urllib.parse import urlsplit

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, confirm, dict_editor, guard

from . import collection_import_view, drafts, header

ui.add_css('.wb-drop { outline: 2px dashed #3b82f6; outline-offset: -2px; background: var(--ltw-info-soft); }', shared=True)
KIND_ICONS = {'HTTP': None, 'UI': 'web', 'CONVERSATION': 'forum'}
CLIENTS = (('postman', 'Postman'), ('bruno', 'Bruno'))
EXPORTS = (('md', 'Markdown', 'code'), ('html', 'HTML', 'language'), ('pdf', 'PDF', 'picture_as_pdf'),
           ('docx', 'Word', 'description'))


def _invoke(capability, payload, project_id):
    """A collection capability on the project the collection (or item) belongs to."""
    return session.invoke(capability, payload, project_id=project_id)


def visible(wb, full=False):
    """The collections the person sees from the active project (and their own loose ones)."""
    return _invoke('exploration.collections.list', {'full': full}, wb.pid)['collections']


# --------------------------------------------------------------------------- tree

def draw_tree(wb):
    with ui.row().classes('w-full items-center gap-1 no-wrap'):
        ui.label('Lo que guardas para tenerlo a mano; nunca cuenta.').classes('text-xs text-gray-500 grow')
        ui.button(icon='upload_file', on_click=lambda: collection_import_view.import_dialog(wb)) \
            .props('flat round dense size=sm color=primary') \
            .tooltip('Importar de Postman, Bruno, Insomnia o un HAR').mark('wb-import-collection')
        ui.button(icon='create_new_folder', on_click=lambda: new_collection_dialog(wb)) \
            .props('flat round dense size=sm color=primary').tooltip('Nueva colección').mark('wb-new-collection')
    query = wb.query.strip().lower()
    shown = {drafts.ITEM_KINDS[k] for k in wb.kinds} if wb.focus else None     # the kinds of its view (WB-21)
    found = visible(wb)
    if not found:
        ui.label('Todavía no tienes colecciones: guarda algo «En una colección» o créala con el botón de arriba.') \
            .classes('text-gray-500 text-sm')
    active_id = (wb.tab['draft'].get('source') or {}).get('id')
    for collection in found:
        items = [i for i in collection['items'] if (not shown or i['kind'] in shown)
                 and (not query or query in i['title'].lower() or query in collection['title'].lower())]
        if query and not items and query not in collection['title'].lower():
            continue
        with ui.expansion(value=True).props('dense header-class="px-1"').classes('w-full').mark('wb-collection') as exp:
            with exp.add_slot('header'):
                header_row = ui.row().classes('items-center gap-1 w-full no-wrap rounded')
                with header_row:
                    ui.icon('folder_shared' if collection['shared'] else 'folder', color='primary', size='sm')
                    ui.label(f'{collection["title"]} ({len(items)})').classes('text-sm font-medium grow truncate')
                    if not collection['project_id']:
                        badge('suelta', 'neutral', classes='text-xs')
                    with ui.button(icon='more_vert').props('flat round dense size=sm').on('click.stop', lambda: None) \
                            .mark('wb-collection-menu'):
                        _collection_menu(wb, collection)
                _drop_target(wb, header_row, collection, '')      # its top
            _draw_folder(wb, collection, '', items, active_id, show_all=not query and not shown)


def _draw_folder(wb, collection, path: str, items: list, active_id, show_all: bool) -> None:
    """A folder's subfolders (nested, collapsible) and then its items, in their order."""
    children = [f for f in collection.get('folders') or [] if f.rpartition(' / ')[0] == path and f != path]
    for child in children:
        below = [i for i in items if (i.get('folder') or '') == child or (i.get('folder') or '').startswith(child + ' / ')]
        if not below and not show_all:
            continue
        with ui.expansion(value=True).props('dense header-class="px-1 py-0" expand-icon-class="q-pa-none"') \
                .classes('w-full pl-2').mark('wb-collection-folder') as box:
            with box.add_slot('header'):
                row = ui.row().classes('items-center gap-1 w-full no-wrap rounded').mark('wb-folder-row')
                with row:
                    ui.icon('folder_open', size='xs', color='grey')
                    ui.label(f'{child.rpartition(" / ")[2]} ({len(below)})').classes('text-xs text-gray-700 grow truncate')
                    with ui.button(icon='more_vert').props('flat round dense size=xs color=grey') \
                            .on('click.stop', lambda: None).mark('wb-folder-menu'):
                        _folder_menu(wb, collection, child)
                _drag_source(wb, row, {'kind': 'folder', 'path': child, 'collection': collection})
                _drop_target(wb, row, collection, child)
            _draw_folder(wb, collection, child, below, active_id, show_all)
    for item in sorted((i for i in items if (i.get('folder') or '') == path), key=lambda i: i['position']):
        _item_row(wb, collection, item, item['id'] == active_id, indent=bool(path))


def _drag_source(wb, element, payload: dict) -> None:
    """What is dragged is remembered on the server: a drop then knows what came."""
    element.props('draggable=true')
    element.on('dragstart', lambda: setattr(wb, 'dragging', payload))


def _drop_target(wb, element, collection, folder: str, before: dict | None = None) -> None:
    element.on('dragover', js_handler='(e) => { e.preventDefault(); e.currentTarget.classList.add("wb-drop"); }')
    element.on('dragleave', js_handler='(e) => e.currentTarget.classList.remove("wb-drop")')
    element.on('drop', lambda: guard(lambda: _dropped(wb, collection, folder, before))(),
               js_handler='(e) => { e.preventDefault(); e.stopPropagation(); '
                          'e.currentTarget.classList.remove("wb-drop"); emit(); }')


def _dropped(wb, collection, folder: str, before: dict | None) -> None:
    """An item into a folder (or before another item); a folder into another. Only inside its own collection."""
    dragged, wb.dragging = getattr(wb, 'dragging', None), None
    if not dragged:
        return
    if dragged['collection']['id'] != collection['id']:
        raise ValueError('Se mueve solo dentro de su colección; para llevarlo a otra, ábrelo y agrégalo allí')
    if dragged['kind'] == 'item':
        if before and before['id'] == dragged['item']['id']:
            return
        _invoke('exploration.collections.items.move', {'item_id': dragged['item']['id'], 'folder': folder,
                                                       'before_id': before['id'] if before else None},
                collection['project_id'])
    else:
        if dragged['path'] == folder or dragged['path'].rpartition(' / ')[0] == folder:
            return
        _invoke('exploration.collections.folders.move', {'collection_id': collection['id'], 'path': dragged['path'],
                                                         'into': folder}, collection['project_id'])
    wb.tree_list.refresh()


def _folder_menu(wb, collection, path: str) -> None:
    with ui.menu():
        ui.menu_item('Nueva subcarpeta', on_click=lambda: folder_dialog(wb, collection, parent=path)) \
            .mark('wb-folder-new')
        ui.menu_item('Renombrar', on_click=lambda: folder_dialog(wb, collection, rename=path)).mark('wb-folder-rename')
        ui.menu_item('Documentación', on_click=lambda: docs_dialog(
            f'Carpeta «{path.rpartition(" / ")[2]}»', (collection.get('folder_docs') or {}).get(path, ''),
            lambda text: (_invoke('exploration.collections.folders.document', {'collection_id': collection['id'],
                                                                               'path': path, 'docs': text},
                                  collection['project_id']), wb.tree_list.refresh()))).mark('wb-folder-docs')
        ui.menu_item('Eliminar la carpeta', on_click=lambda: confirm(
            f'Se quita la carpeta «{path.rpartition(" / ")[2]}»; lo que tenía sube a la carpeta de arriba (no se borra '
            'ningún elemento).', guard(lambda: (_invoke('exploration.collections.folders.delete',
                                                        {'collection_id': collection['id'], 'path': path},
                                                        collection['project_id']), wb.tree_list.refresh())))) \
            .mark('wb-folder-delete')


def docs_dialog(title: str, text: str, save) -> None:
    """The documentation of a folder or a collection, in Markdown (WB-18): seen rendered, or edited."""
    state = {'text': text or '', 'editing': not (text or '').strip()}
    with ui.dialog() as dialog, ui.card().classes('w-[720px] max-w-full'):
        ui.label(f'Documentación · {title}').classes('text-lg font-semibold')

        @ui.refreshable
        def view():
            if state['editing']:
                ui.textarea(placeholder='Para qué sirve, qué hay dentro, qué hay que saber… (Markdown)',
                            value=state['text'], on_change=lambda e: state.__setitem__('text', e.value or ''))                     .props('outlined autogrow').classes('w-full font-mono text-sm').mark('wb-docs-dialog-editor')
            elif state['text'].strip():
                ui.markdown(state['text']).classes('w-full text-sm').style('max-height:60vh;overflow:auto')
            else:
                ui.label('Sin documentación todavía.').classes('text-sm text-gray-500')
        ui.toggle({False: 'Ver', True: 'Editar'}, value=state['editing'],
                  on_change=lambda e: (state.__setitem__('editing', e.value), view.refresh()))             .props('dense no-caps size=sm')
        view()

        def done():
            save(state['text'])
            dialog.close()
            ui.notify('Documentación guardada', type='positive')
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar', on_click=guard(done)).props('color=primary').mark('wb-docs-dialog-save')
    dialog.open()


def folder_dialog(wb, collection, parent: str = '', rename: str | None = None) -> None:
    """A new folder (at the top of the collection, or inside `parent`), or a new name for `rename`."""
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label('Renombrar carpeta' if rename else 'Nueva carpeta').classes('text-lg font-semibold')
        if parent and not rename:
            ui.label(f'Dentro de «{parent}»').classes('text-xs text-gray-500')
        name = ui.input('Nombre', value=rename.rpartition(' / ')[2] if rename else '') \
            .props('outlined dense autofocus').classes('w-full').mark('wb-folder-name')

        def save():
            text = (name.value or '').strip()
            if rename:
                _invoke('exploration.collections.folders.rename', {'collection_id': collection['id'], 'path': rename,
                                                                   'name': text}, collection['project_id'])
            else:
                _invoke('exploration.collections.folders.create', {
                    'collection_id': collection['id'], 'path': f'{parent} / {text}' if parent else text},
                    collection['project_id'])
            dialog.close()
            wb.tree_list.refresh()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar' if rename else 'Crear', on_click=guard(save)).props('color=primary') \
                .mark('wb-folder-save')
    dialog.open()


def _item_row(wb, collection, item, active, indent=False):
    row = ui.row().classes('wb-tree-row items-center w-full no-wrap gap-1 cursor-pointer px-1 rounded hover:bg-gray-100'
                           + (' bg-blue-50' if active else '') + (' pl-4' if indent else '')).mark('wb-collection-item')
    row.on('click', lambda _, c=collection, i=item: guard(lambda: open_item(wb, c, i))())
    _drag_source(wb, row, {'kind': 'item', 'item': item, 'collection': collection})
    _drop_target(wb, row, collection, item.get('folder') or '', before=item)
    with row:
        icon = KIND_ICONS.get(item['kind'])
        if icon:
            header.kind_tag(icon)
        else:
            header.method_tag((item.get('summary') or {}).get('method') or item.get('method') or 'API')
        ui.label(item['title']).classes('text-sm grow truncate')
        if item['pinned']:
            ui.icon('push_pin', size='xs', color='grey').tooltip('Con su respuesta fijada')
        if item.get('note'):
            ui.icon('sticky_note_2', size='xs', color='grey').tooltip(item['note'][:200])
        if item.get('converted_to'):
            ui.icon('task_alt', size='xs', color='positive').tooltip('Ya se convirtió en una prueba del proyecto')


def _collection_menu(wb, collection):
    with ui.menu():
        for fmt, label, icon in EXPORTS:
            ui.menu_item(f'Exportar a {label}', on_click=lambda _, f=fmt: guard(lambda: export(wb, collection['id'], f))()) \
                .mark(f'wb-export-{fmt}')
        for fmt, label in CLIENTS:
            ui.menu_item(f'Exportar a {label}', on_click=lambda _, f=fmt: guard(lambda: export_client(
                'exploration.collections.export_client', {'collection_id': collection['id'], 'format': f},
                collection['project_id']))()).mark(f'wb-export-{fmt}')
        ui.menu_item('Copiar como brief para un agente',
                     on_click=lambda: guard(lambda: copy_brief(wb, collection['id']))()).mark('wb-copy-brief')
        ui.separator()
        ui.menu_item('Nueva carpeta', on_click=lambda: folder_dialog(wb, collection)).mark('wb-collection-new-folder')
        ui.menu_item('Documentación', on_click=lambda: docs_dialog(
            f'Colección «{collection["title"]}»', collection.get('description') or '',
            lambda text: (_invoke('exploration.collections.update', {'collection_id': collection['id'],
                                                                     'description': text}, collection['project_id']),
                          wb.tree_list.refresh()))).mark('wb-collection-docs')
        ui.menu_item(f'Variables ({len(collection.get("variables") or {})})',
                     on_click=lambda: variables_dialog(wb, collection)).mark('wb-collection-variables')
        if collection['mine']:
            ui.menu_item('Renombrar', on_click=lambda: rename_dialog(wb, collection))
            if collection['project_id']:
                ui.menu_item('Dejar de compartir' if collection['shared'] else 'Compartir con el proyecto',
                             on_click=lambda: guard(lambda: _share(wb, collection))())
            ui.menu_item('Eliminar', on_click=lambda: confirm(
                f'Se elimina la colección «{collection["title"]}» con sus {len(collection["items"])} elemento(s). '
                'Las pruebas en que se convirtieron se conservan.', guard(lambda: _delete(wb, collection)))) \
                .mark('wb-delete-collection')
        else:
            ui.menu_item('Compartida por otra persona del proyecto').props('disable')


def _share(wb, collection):
    _invoke('exploration.collections.update', {'collection_id': collection['id'],
                                                   'shared': not collection['shared']}, collection['project_id'])
    ui.notify('Ahora la ve el proyecto' if not collection['shared'] else 'Ahora es solo tuya', type='positive')
    wb.tree_list.refresh()


def _delete(wb, collection):
    _invoke('exploration.collections.delete', {'collection_id': collection['id']}, collection['project_id'])
    for tab in wb.tabs:      # open tabs of its items are kept, as unsaved drafts
        source = tab['draft'].get('source') or {}
        if source.get('type') == 'collection_item' and source.get('collection_id') == collection['id']:
            tab['draft']['source'] = None
    ui.notify(f'Colección «{collection["title"]}» eliminada', type='positive')
    wb.tree_list.refresh()
    wb._redraw()


def new_collection_dialog(wb, on_created=None):
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label('Nueva colección').classes('text-lg font-semibold')
        name = ui.input('Nombre').props('outlined dense autofocus').classes('w-full').mark('wb-collection-name')
        shared = ui.checkbox('Compartida con el proyecto', value=False).mark('wb-collection-shared')
        if not wb.pid:
            shared.set_enabled(False)
            ui.label('Sin proyecto activo queda personal y suelta.').classes('text-xs text-gray-500')

        def create():
            created = _invoke('exploration.collections.create',
                              {'title': (name.value or '').strip(), 'shared': bool(shared.value)}, wb.pid)['collection']
            dialog.close()
            ui.notify(f'Colección «{created["title"]}» creada', type='positive')
            wb.tree_list.refresh()
            if on_created:
                on_created(created)
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Crear', on_click=guard(create)).props('color=primary').mark('wb-collection-create')
    dialog.open()


def variables_dialog(wb, collection):
    """What all its items share: between the environment's and each request's own."""
    values = dict(collection.get('variables') or {})
    with ui.dialog() as dialog, ui.card().classes('w-[560px] max-w-full'):
        ui.label(f'Variables de «{collection["title"]}»').classes('text-lg font-semibold')
        ui.label('Valen para todos sus elementos: las del ambiente quedan debajo, las de cada petición encima. Nunca '
                 'escribas credenciales: usa {{secret:NOMBRE}}.').classes('text-xs text-gray-500')
        dict_editor(values, 'Variable', 'Valor')

        def save():
            _invoke('exploration.collections.update', {'collection_id': collection['id'], 'variables': values},
                    collection['project_id'])
            dialog.close()
            ui.notify('Variables guardadas', type='positive')
            wb.tree_list.refresh()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar', on_click=guard(save)).props('color=primary').mark('wb-collection-variables-save')
    dialog.open()


def rename_dialog(wb, collection):
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label('Renombrar colección').classes('text-lg font-semibold')
        name = ui.input('Nombre', value=collection['title']).props('outlined dense autofocus').classes('w-full')

        def rename():
            _invoke('exploration.collections.update', {'collection_id': collection['id'],
                                                           'title': (name.value or '').strip()}, collection['project_id'])
            dialog.close()
            wb.tree_list.refresh()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar', on_click=guard(rename)).props('color=primary')
    dialog.open()


def open_item(wb, collection, item):
    full = _invoke('exploration.collections.items.get', {'item_id': item['id']}, collection['project_id'])['item']
    result = drafts.result_of_record({'summary': full['summary'], 'response': full['response']}) if full['pinned'] else None
    wb.open_tab(drafts.from_item(full, collection), result)


# --------------------------------------------------------------------------- keeping what was tried

def _response_of(tab):
    """What is pinned of the tab's last response (none when it has not run)."""
    result = tab.get('result')
    if not result:
        return {}, {}
    kind = drafts.kind_of(tab['draft'])
    if kind == 'ui':
        response = {'steps': result.get('steps') or []}
    else:
        response = {k: result.get(k) for k in ('headers', 'body', 'size', 'assertions') if k in result}
    summary = {k: result.get(k) for k in ('status', 'http_status', 'duration_ms', 'error') if k in result}
    if kind == 'api':
        summary['method'] = tab['draft'].get('method')
    return response, summary


def store_item(wb, *, collection_id, new_title, shared, title, kind, request, response, summary, note,
               source_record_id=None):
    """Keeps what was tried in the collection `collection_id`, or in a new one called `new_title`; answers
    (item, collection_id, project_id). What is pinned is `response` and `summary` as given (empty: nothing)."""
    project_id = None
    if (new_title or '').strip():
        created = _invoke('exploration.collections.create',
                          {'title': new_title.strip(), 'shared': bool(shared) and bool(wb.pid)}, wb.pid)['collection']
        collection_id, project_id = created['id'], created['project_id']
    elif collection_id:
        project_id = next((c['project_id'] for c in visible(wb) if c['id'] == collection_id), None)
    else:
        raise ValueError('Elige una colección o escribe el nombre de una nueva')
    item = _invoke('exploration.collections.items.add', {
        'collection_id': collection_id, 'kind': kind, 'title': title, 'request': request, 'response': response,
        'summary': summary, 'note': note or '', 'source_record_id': source_record_id}, project_id)['item']
    return item, collection_id, project_id


def add_dialog(wb, *, title, kind, request, response, summary, source_record_id=None, on_added=None):
    """Choose a collection (or make one) for what was tried; with its response pinned if wanted."""
    found = visible(wb)
    options = {c['id']: f'{c["title"]}{" · compartida" if c["shared"] else ""}' for c in found}
    with ui.dialog() as dialog, ui.card().classes('w-[440px] max-w-full'):
        ui.label('Agregar a una colección').classes('text-lg font-semibold')
        ui.label('Para tenerlo a mano; no es una prueba del proyecto y nunca cuenta.').classes('text-xs text-gray-500')
        name = ui.input('Nombre', value=title).props('outlined dense').classes('w-full').mark('wb-item-title')
        target = ui.select(options, value=next(iter(options), None), label='Colección', with_input=True) \
            .props('outlined dense options-dense').classes('w-full').mark('wb-item-collection')
        new_name = ui.input('… o una colección nueva', placeholder='Nombre de la colección nueva') \
            .props('outlined dense').classes('w-full').mark('wb-item-new-collection')
        shared = ui.checkbox('La nueva, compartida con el proyecto', value=False)
        shared.bind_visibility_from(new_name, 'value', backward=lambda v: bool((v or '').strip()) and bool(wb.pid))
        pinned = ui.checkbox('Fijar la respuesta', value=bool(response)).mark('wb-item-pin')
        pinned.set_enabled(bool(response))
        note = ui.textarea('Nota (opcional)').props('outlined dense autogrow').classes('w-full')

        def add():
            item, collection_id, project_id = store_item(
                wb, collection_id=target.value, new_title=new_name.value, shared=shared.value,
                title=(name.value or '').strip() or title, kind=kind, request=request,
                response=response if pinned.value else {}, summary=summary if pinned.value else {},
                note=note.value, source_record_id=source_record_id)
            dialog.close()
            ui.notify(f'Agregado a la colección{" con su respuesta fijada" if item["pinned"] else ""}', type='positive')
            wb.tree_list.refresh()
            if on_added:
                on_added(item, collection_id, project_id)
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Agregar', icon='bookmark_add', on_click=guard(add)).props('color=primary').mark('wb-item-add')
    dialog.open()


def add_tab(wb):
    """«Agregar a colección» from the open tab: a copy that is kept at hand (the tab stays as it is)."""
    tab = wb.tab
    response, summary = _response_of(tab)
    add_dialog(wb, title=drafts.title_of(tab['draft']), kind=drafts.ITEM_KINDS[drafts.kind_of(tab['draft'])],
               request=drafts.snapshot(tab['draft']), response=response, summary=summary,
               source_record_id=tab.get('record_id'))


def add_record(wb, record):
    """«Agregar a colección» from a history record: what was sent and what came back."""
    request = dict(record.get('request') or {})
    kind = record.get('kind') or 'HTTP'
    title = (record.get('summary') or {}).get('name') or request.get('name') or request.get('url') or 'Sin nombre'
    summary = {k: (record.get('summary') or {}).get(k) for k in ('status', 'http_status', 'duration_ms', 'error')}
    if kind == 'HTTP':
        summary['method'] = request.get('method')
    add_dialog(wb, title=title, kind=kind, request=request, response=record.get('response') or {},
               summary=summary, source_record_id=record['id'])


def destination_dialog(wb):
    """«Guardar» of a tab that was never saved: as a test of the project, or in a collection."""
    tab = wb.tab
    with ui.dialog() as dialog, ui.card().classes('w-[440px] max-w-full'):
        ui.label('¿Dónde la guardas?').classes('text-lg font-semibold')
        with ui.column().classes('w-full gap-2'):
            with ui.card().props('flat bordered').classes('w-full cursor-pointer hover:bg-gray-50') \
                    .on('click', guard(lambda: (dialog.close(), wb.save(destination='test')))) \
                    .mark('wb-destination-test'):
                ui.label('Como prueba del proyecto').classes('font-medium')
                ui.label('Con versiones, en flujos y suites, implementa casos de prueba. Sus ejecuciones cuentan.') \
                    .classes('text-xs text-gray-500')
            with ui.card().props('flat bordered').classes('w-full cursor-pointer hover:bg-gray-50') \
                    .on('click', lambda: (dialog.close(), _to_collection(wb, tab))).mark('wb-destination-collection'):
                ui.label('En una colección').classes('font-medium')
                ui.label('Para tenerla a mano, personal o compartida, con su respuesta fijada si quieres. Nunca '
                         'cuenta; luego puedes convertirla en prueba.').classes('text-xs text-gray-500')
        ui.button('Cancelar', on_click=dialog.close).props('flat').classes('self-end')
    dialog.open()


def _became(wb, tab, item, collection_id, project_id):
    """The tab now shows the item it was saved as."""
    title = next((c['title'] for c in visible(wb) if c['id'] == collection_id), '')
    tab['draft']['source'] = drafts.from_item(item, {'id': collection_id, 'title': title,
                                                     'project_id': project_id})['source']
    if not tab['draft'].get('name'):
        tab['draft']['name'] = item['title']
    tab['clean'] = drafts.fingerprint(tab['draft'])
    wb._redraw()


def _to_collection(wb, tab):
    response, summary = _response_of(tab)
    add_dialog(wb, title=drafts.title_of(tab['draft']), kind=drafts.ITEM_KINDS[drafts.kind_of(tab['draft'])],
               request=drafts.snapshot(tab['draft']), response=response, summary=summary,
               source_record_id=tab.get('record_id'), on_added=lambda *kept: _became(wb, tab, *kept))


def keep_for_assistant(wb, tab, change) -> str:
    """What the model proposed and the person confirmed: the tab kept in the collection `change` names (a new, personal
    one when it has no `collection_id`), with its response pinned if it has run. A tab never saved becomes the item
    (as with «Guardar» → colección); one that comes from somewhere stays as it is and a copy is kept (as «Agregar a
    colección»). Says what it did, for the model."""
    draft = tab['draft']
    kind = drafts.ITEM_KINDS.get(drafts.kind_of(draft))
    if kind is None:
        raise ValueError('Este tipo de pestaña no se puede guardar en una colección')
    response, summary = _response_of(tab)
    item, collection_id, project_id = store_item(
        wb, collection_id=change.get('collection_id'),
        new_title=None if change.get('collection_id') else change['collection'], shared=False,
        title=change.get('name') or drafts.title_of(draft), kind=kind, request=drafts.snapshot(draft),
        response=response, summary=summary, note=change.get('note') or '', source_record_id=tab.get('record_id'))
    wb.tree_list.refresh()
    if not draft.get('source'):
        _became(wb, tab, item, collection_id, project_id)
    return (f'«{item["title"]}» está en la colección «{change["collection"]}»'
            + (' (nueva, personal)' if not change.get('collection_id') else '')
            + (' con su respuesta fijada' if item.get('pinned') else '') + '.')


def save_item(wb, tab):
    """«Guardar» of an item's tab: updates what it runs (P13), unless someone changed it meanwhile."""
    draft = tab['draft']
    source = draft['source']
    current = _invoke('exploration.collections.items.get', {'item_id': source['id']}, source['project_id'])['item']
    if str(current['updated_at']) != source.get('updated_at'):
        raise ValueError('Otra persona cambió este elemento mientras lo editabas: ábrelo de nuevo desde la colección.')
    saved = _invoke('exploration.collections.items.update',
                    {'item_id': source['id'], 'title': drafts.title_of(draft), 'request': drafts.snapshot(draft),
                     'note': draft.get('docs') or ''},
                    source['project_id'])['item']
    source.update(updated_at=str(saved['updated_at']))
    tab['clean'] = drafts.fingerprint(draft)
    ui.notify(f'«{saved["title"]}» guardado en «{source.get("collection_title")}»', type='positive')
    wb.tree_list.refresh()
    wb._redraw()


# --------------------------------------------------------------------------- an item's details

def draw_item_details(wb):
    tab = wb.tab
    draft = tab['draft']
    source = draft['source']
    ui.label(f'En la colección «{source.get("collection_title")}»').classes('text-sm').mark('wb-details-state')
    ui.label('Se tiene a mano, no es una prueba: ejecutarla nunca cuenta. «Guardar» actualiza lo que ejecuta.') \
        .classes('text-xs text-gray-500')

    def update(**fields):
        saved = _invoke('exploration.collections.items.update', {'item_id': source['id'], **fields},
                        source['project_id'])['item']
        source.update(updated_at=str(saved['updated_at']), pinned=saved['pinned'], note=saved['note'],
                      converted_to=saved.get('converted_to'))
        wb.tree_list.refresh()
        wb.inspector_view.refresh()
        return saved

    ui.label('Su documentación (Markdown) está en «Documentación», en el riel; se guarda con «Guardar».') \
        .classes('text-xs text-gray-500')
    response, summary = _response_of(tab)
    with ui.row().classes('gap-1'):
        if response:
            ui.button('Fijar la respuesta actual', icon='push_pin', on_click=guard(lambda: (
                update(response=response, summary=summary), ui.notify('Respuesta fijada', type='positive')))) \
                .props('outline dense no-caps').mark('wb-item-pin-current')
        if source.get('pinned'):
            ui.button('Quitar la respuesta fijada', icon='push_pin', on_click=guard(lambda: (
                update(response={}), ui.notify('Ya no tiene respuesta fijada', type='positive')))) \
                .props('flat dense no-caps').mark('wb-item-unpin')
    with ui.row().classes('gap-1 mt-2'):
        if drafts.kind_of(draft) in ('api', 'ui', 'chat'):
            ui.button('Convertir en prueba', icon='task_alt', on_click=guard(lambda: convert(wb))) \
                .props('outline dense no-caps color=positive').mark('wb-convert') \
                .tooltip('Crea una prueba del proyecto con lo que ves; el elemento se queda en su colección')
        ui.button(icon='delete', on_click=lambda: confirm('Se quita este elemento de su colección.',
                                                          guard(lambda: remove_item(wb)), 'Quitar')) \
            .props('flat dense color=negative').tooltip('Quitar de la colección').mark('wb-item-delete')
    ui.label('Exportar esta página').classes('text-sm font-medium mt-3')
    with ui.row().classes('gap-1').style('flex-wrap:wrap'):
        for fmt, label, icon in EXPORTS:
            ui.button(label, icon=icon, on_click=lambda _, f=fmt: guard(lambda: export_page(wb, f))()) \
                .props('flat dense no-caps').mark(f'wb-page-export-{fmt}')


def convert(wb):
    """«Convertir en prueba»: a test of the project with what the tab shows; the item remembers it and stays."""
    tab = wb.tab
    source = dict(tab['draft']['source'])
    project_id = source.get('project_id') or wb.pid
    if not project_id:
        raise ValueError('Elige un proyecto activo para convertirla en prueba')
    suggested = _suggest_component(tab['draft'], project_id)
    tab['draft']['source'] = None
    try:
        wb.save(destination='test')
    except Exception:
        tab['draft']['source'] = source
        raise
    implementation_id = (tab['draft'].get('source') or {}).get('id')
    _invoke('exploration.collections.items.update', {'item_id': source['id'], 'converted_to': implementation_id},
            source['project_id'])
    ui.notify(f'Convertida en prueba del proyecto; sigue en «{source.get("collection_title")}»'
              + (f'. Componente: «{suggested["name"]}» (llama a {suggested["operation"]})' if suggested else ''),
              type='positive')
    wb.tree_list.refresh()


def _suggest_component(draft, project_id):
    """Q-024: the component a converted item goes with, by the operation of its contract that it calls (never by its
    host). Only when the person did not choose one; None when it is not unequivocal."""
    if draft.get('module_id') or draft.get('kind', 'api') != 'api':
        return None
    url = draft.get('url') or ''
    path = urlsplit(url).path if url.startswith(('http://', 'https://')) else url.partition('?')[0]
    found = _invoke('test_items.components.suggest', {'method': draft.get('method') or 'GET', 'path': path or '/',
                                                      'environment_id': draft.get('env_id') or None}, project_id)
    if not found['component_id']:
        return None
    draft['module_id'] = found['component_id']
    return found


def remove_item(wb):
    source = wb.tab['draft']['source']
    _invoke('exploration.collections.items.delete', {'item_id': source['id']}, source['project_id'])
    wb.tab['draft']['source'] = None
    wb.tab['clean'] = None
    ui.notify('Quitado de la colección: la pestaña queda abierta, sin guardar', type='positive')
    wb.tree_list.refresh()
    wb._redraw()


def draw_item_links(wb):
    source = wb.tab['draft']['source']
    converted = source.get('converted_to')
    ui.label('Prueba del proyecto').classes('text-sm font-medium')
    if not converted:
        ui.label('Todavía no se convirtió en prueba. «Convertir en prueba» (en Detalles) crea una con lo que ves.') \
            .classes('text-xs text-gray-500')
        return
    ui.label('Se convirtió en una prueba del proyecto').classes('text-sm')
    ui.button('Abrir la prueba', icon='open_in_new',
              on_click=guard(lambda: wb.open_implementation_id(converted))).props('flat dense no-caps') \
        .mark('wb-open-converted')


# --------------------------------------------------------------------------- export

def _full(wb, collection_id):
    found = next((c for c in visible(wb, full=True) if c['id'] == collection_id), None)
    if found is None:
        raise ValueError('La colección ya no existe')
    return found


def _document(collection):
    """What `exploration.collections.export/brief` take of a collection as the screen holds it."""
    return {'title': collection['title'], 'description': collection.get('description') or '',
            'shared': bool(collection.get('shared')), 'folder_docs': collection.get('folder_docs') or {},
            'items': [{'title': i['title'], 'kind': i.get('kind') or 'HTTP', 'request': i.get('request') or {},
                       'response': i.get('response'), 'summary': i.get('summary'), 'note': i.get('note') or '',
                       'pinned': bool(i.get('pinned')), 'converted_to': i.get('converted_to'),
                       'folder': i.get('folder') or ''}
                      for i in collection.get('items') or []]}


def _exporting(collection, fmt):
    """The export as a call to run in a thread (a PDF prints with a browser)."""
    return session.in_background('exploration.collections.export', {'collection': _document(collection), 'format': fmt})


def export_client(capability, payload, project_id):
    """To another API client (WB-11): the file, and what did not go."""
    exported = _invoke(capability, payload, project_id)
    _download(exported)
    if exported['warnings']:
        with ui.dialog() as dialog, ui.card().classes('w-[560px] max-w-full'):
            ui.label(f'Exportado: {exported["filename"]} ({exported["requests"]} petición(es))')                 .classes('text-lg font-semibold')
            ui.label('Ten en cuenta:').classes('text-sm font-medium')
            for text in exported['warnings']:
                ui.label(f'• {text}').classes('text-xs').mark('wb-export-warning')
            ui.button('Entendido', on_click=dialog.close).props('color=primary').classes('self-end')
        dialog.open()


def _download(exported):
    ui.download(base64.b64decode(exported['content_base64']), exported['filename'])
    ui.notify(f'Exportado: {exported["filename"]}', type='positive')


async def export(wb, collection_id, fmt):
    """Rendering (a PDF prints with a browser) runs outside the event loop."""
    _download(await run.io_bound(_exporting(_full(wb, collection_id), fmt)))


def copy_brief(wb, collection_id):
    ui.clipboard.write(session.invoke('exploration.collections.brief', {'collection': _document(_full(wb, collection_id))})['markdown'])
    ui.notify('Brief copiado: pégalo a otro agente', type='positive')


async def export_page(wb, fmt):
    """One item as its own document: what the tab shows now, with its pinned (or last) response."""
    tab = wb.tab
    source = tab['draft']['source']
    response, summary = _response_of(tab)
    item = {'id': source['id'], 'kind': drafts.ITEM_KINDS[drafts.kind_of(tab['draft'])],
            'title': drafts.title_of(tab['draft']), 'request': drafts.snapshot(tab['draft']),
            'response': response, 'summary': summary, 'note': source.get('note') or '', 'pinned': bool(response),
            'converted_to': source.get('converted_to')}
    _download(await run.io_bound(_exporting({'title': item['title'], 'shared': False, 'items': [item],
                                             'description': f'De la colección «{source.get("collection_title")}»'}, fmt)))
