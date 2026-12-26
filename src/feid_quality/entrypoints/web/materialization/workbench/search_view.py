"""Ctrl+K in the bench (WB-19): one box that finds tests, flows, suites, collection items and the history at once;
↑/↓ to choose, Enter (or a click) opens it in a tab, Esc closes."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard

from . import collections_view, header

GROUPS = {'test': ('Pruebas', 'task_alt'), 'flow': ('Flujos', 'account_tree'), 'suite': ('Suites', 'folder_special'),
          'collection_item': ('Colecciones', 'bookmarks'), 'record': ('Historial', 'history')}


def open_hit(wb, hit: dict) -> None:
    if hit['kind'] == 'test':
        wb.open_implementation_id(hit['id'])
    elif hit['kind'] in ('flow', 'suite'):
        wb.open_saved_composite(hit['kind'], hit['id'])
    elif hit['kind'] == 'collection_item':
        collections_view.open_item(wb, hit['collection'], {'id': hit['id']})
    else:
        wb.open_record(hit['record'])


def search_dialog(wb) -> None:
    state = {'hits': [], 'index': 0}
    with ui.dialog().props('position=top') as dialog, ui.card().classes('w-[680px] max-w-full gap-1 mt-16'):
        box = ui.input(placeholder='Buscar pruebas, flujos, suites, colecciones e historial…') \
            .props('outlined dense autofocus clearable').classes('w-full').mark('wb-search-box')

        @ui.refreshable
        def results():
            hits = state['hits']
            if not (box.value or '').strip():
                ui.label('Escribe parte del nombre, el método o la dirección. ↑/↓ elige, Enter abre, Esc cierra.') \
                    .classes('text-xs text-gray-500 px-1')
                return
            if not hits:
                ui.label('Nada coincide.').classes('text-sm text-gray-500 px-1').mark('wb-search-none')
                return
            group = None
            with ui.column().classes('w-full gap-0').style('max-height:60vh;overflow:auto'):
                for index, hit in enumerate(hits):
                    if hit['kind'] != group:
                        group = hit['kind']
                        label, icon = GROUPS[group]
                        with ui.row().classes('items-center gap-1 px-1 pt-2'):
                            ui.icon(icon, size='xs', color='grey')
                            ui.label(label).classes('text-xs font-medium text-gray-500 uppercase')
                    chosen = index == state['index']
                    row = ui.row().classes('w-full items-center gap-2 no-wrap px-2 py-1 rounded cursor-pointer '
                                           + ('bg-blue-50' if chosen else 'hover:bg-gray-100')).mark('wb-search-hit')
                    row.on('click', lambda _, h=hit: guard(lambda: (dialog.close(), open_hit(wb, h)))())
                    with row:
                        if hit.get('method'):
                            header.method_tag(hit['method'])
                        ui.label(hit['title']).classes('text-sm font-medium truncate')
                        ui.label(hit['detail']).classes('text-xs text-gray-500 truncate grow')

        def search(value):
            text = (value or '').strip()
            state['hits'] = session.invoke('exploration.search', {'query': text}, project_id=wb.pid)['hits'] \
                if text else []
            state['index'] = 0
            results.refresh()

        def key(event):
            hits = state['hits']
            if event.args.get('key') == 'ArrowDown' and hits:
                state['index'] = (state['index'] + 1) % len(hits)
                results.refresh()
            elif event.args.get('key') == 'ArrowUp' and hits:
                state['index'] = (state['index'] - 1) % len(hits)
                results.refresh()
            elif event.args.get('key') == 'Enter' and hits:
                dialog.close()
                guard(lambda: open_hit(wb, hits[state['index']]))()
        # the box keeps the focus while the results below are redrawn (they are not inside it)
        box.on('update:model-value', lambda e: search(e.args), throttle=0.25, leading_events=False)
        box.on('keydown', key, args=['key'])
        results()
    dialog.open()
    ui.timer(0.15, lambda: box.run_method('focus'), once=True)     # type right away after Ctrl+K
