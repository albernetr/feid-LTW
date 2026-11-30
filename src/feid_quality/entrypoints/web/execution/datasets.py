"""Conjuntos de datos (CR-19): reference values of a project (names, tax ids, salary ranges…) a request takes at random
as {{random:nombre.columna}} and a flow draws one row of, shared by all its steps. They come from a file or are written
here, and are always edited here. It talks only to capabilities, through the web session."""
from __future__ import annotations

import base64

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard
from feid_quality.entrypoints.web.design_system.components.editors import read_upload
from feid_quality.entrypoints.web.shared.variable_hints import copy_text
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

LIST_ROUTE, EDIT_ROUTE = '/datasets', '/datasets/edit'
MAX_FILE_BYTES = 10_000_000   # execution.datasets.read_file says so too
PAGE = 50
PREVIEW = 10
TOKENS_SHOWN = 4


def _invoke(name: str, payload: dict | None, project_id: str) -> dict:
    return session.invoke(f'execution.datasets.{name}', payload, project_id=project_id)


def _table(columns: list[str], rows: list[dict]) -> None:
    """Values as they are. Columns go by position: a name may hold anything, and a value may repeat."""
    ui.table(columns=[{'name': str(i), 'label': c, 'field': str(i), 'align': 'left'} for i, c in enumerate(columns)],
             rows=[{'row': n, **{str(i): r.get(c, '') for i, c in enumerate(columns)}} for n, r in enumerate(rows)],
             row_key='row').classes('w-full').props('dense flat bordered')


class Grid:
    """A sheet to edit columns and rows, a page at a time. Cells go by position, so renaming a column moves nothing."""

    def __init__(self, columns: list[str], rows: list[dict]) -> None:
        """`rows`: {id?, values}."""
        self.start(columns, rows)
        self.view = ui.refreshable(self._draw)
        self.view()

    def start(self, columns: list[str], rows: list[dict]) -> None:
        self.columns = list(columns)
        self.rows = [{'id': r.get('id'), 'cells': [r['values'].get(c, '') for c in columns]} for r in rows]
        self.page = 1

    def reset(self, columns: list[str], rows: list[dict]) -> None:
        self.start(columns, rows)
        self.view.refresh()

    def value(self) -> dict:
        names = [c.strip() for c in self.columns]
        for index, name in enumerate(names, 1):
            if not name or name in names[:index - 1]:   # else two columns would become one
                raise ValueError(f'La columna «{name}» está repetida' if name else f'La columna {index} no tiene nombre')
        return {'columns': names, 'rows': [{'id': r['id'], 'values': dict(zip(names, r['cells']))} for r in self.rows]}

    @property
    def pages(self) -> int:
        return max(1, -(-len(self.rows) // PAGE))

    def _draw(self) -> None:
        self.page = min(self.page, self.pages)
        first = (self.page - 1) * PAGE
        with ui.element('div').classes('w-full overflow-auto'):
            with ui.row().classes('items-center gap-1 no-wrap'):
                ui.label('').classes('w-10 shrink-0')
                for index in range(len(self.columns)):
                    with ui.row().classes('items-center gap-0 no-wrap w-48 shrink-0'):
                        ui.input(value=self.columns[index], placeholder='columna').props('outlined dense maxlength=255') \
                            .classes('grow').on_value_change(lambda e, i=index: self.columns.__setitem__(i, e.value or ''))
                        ui.button(icon='close', on_click=lambda _, i=index: self._remove_column(i)) \
                            .props('flat round dense size=sm color=negative').tooltip('Quitar columna')
                ui.button(icon='add', on_click=self._add_column).props('flat round dense color=primary') \
                    .tooltip('Agregar columna')
            for number, row in enumerate(self.rows[first:first + PAGE], first + 1):
                with ui.row().classes('items-center gap-1 no-wrap mt-1'):
                    ui.label(str(number)).classes('w-10 shrink-0 text-right text-xs text-gray-400')
                    for index in range(len(self.columns)):
                        ui.input(value=row['cells'][index]).props('outlined dense').classes('w-48 shrink-0') \
                            .on_value_change(lambda e, r=row, i=index: r['cells'].__setitem__(i, e.value or ''))
                    ui.button(icon='close', on_click=lambda _, r=row: self._remove_row(r)) \
                        .props('flat round dense size=sm color=negative').tooltip('Quitar fila')
        if not self.rows:
            ui.label('Sin filas todavía.').classes('text-gray-500 text-sm mt-1')
        with ui.row().classes('items-center gap-3 mt-2'):
            ui.button('Agregar fila', icon='add', on_click=self._add_row).props('flat dense color=primary')
            ui.label(f'{len(self.rows)} fila(s)').classes('text-xs text-gray-500')
            if self.pages > 1:
                ui.pagination(1, self.pages, value=self.page, direction_links=True).props('max-pages=5') \
                    .on_value_change(lambda e: self._go(e.value))

    def _go(self, page: int) -> None:
        self.page = page
        self.view.refresh()

    def _add_column(self) -> None:
        number = len(self.columns) + 1
        while f'columna{number}' in self.columns:
            number += 1
        self.columns.append(f'columna{number}')
        for row in self.rows:
            row['cells'].append('')
        self.view.refresh()

    def _remove_column(self, index: int) -> None:
        if len(self.columns) <= 1:
            ui.notify('Necesitás al menos una columna', type='negative')
            return
        del self.columns[index]
        for row in self.rows:
            del row['cells'][index]
        self.view.refresh()

    def _add_row(self) -> None:
        self.rows.append({'id': None, 'cells': [''] * len(self.columns)})
        self.page = self.pages
        self.view.refresh()

    def _remove_row(self, row: dict) -> None:
        self.rows = [r for r in self.rows if r is not row]
        self.view.refresh()


# --------------------------------------------------------------------------- the list

class _Datasets:
    def __init__(self, project_id: str) -> None:
        self.project_id = project_id
        with ui.card().classes('w-full'):
            ui.label('Nuevo conjunto de datos').classes('text-lg font-semibold')
            ui.label('Subí un archivo, o armalo a mano abajo.').classes('text-sm text-gray-500')
            self._from_file()
            ui.separator().classes('my-2')
            self._by_hand()
        self.stage = ui.element('div')   # what opens before the list is redrawn lives here
        self.cards = ui.refreshable(self._cards)
        self.cards()

    def _created(self, payload: dict) -> None:
        saved = _invoke('create', payload, self.project_id)['dataset']
        ui.notify(f'Conjunto «{saved["name"]}» guardado', type='positive')

    def _from_file(self) -> None:
        ui.label('Un .txt (un valor por línea), un .csv (primera fila = columnas; separado por comas, punto y coma, '
                 'tabuladores o barras) o un .json (lista de objetos, o lista de valores sueltos).') \
            .classes('text-xs text-gray-500')

        async def uploaded(event):
            found_box.clear()
            content = base64.b64encode(await read_upload(event)).decode('ascii')
            found = await run.io_bound(session.in_background('execution.datasets.read_file', {
                'filename': event.file.name, 'content_base64': content}))
            with found_box:
                self._found(event.file.name, found, found_box.clear)

        async def on_upload(event):
            try:
                await uploaded(event)
            except ValueError as exc:
                ui.notify(str(exc), type='negative', multi_line=True)
            finally:
                upload.reset()
        upload = ui.upload(label='Elige o arrastra un archivo', on_upload=on_upload, auto_upload=True,
                           max_file_size=MAX_FILE_BYTES,
                           on_rejected=lambda: ui.notify(f'Solo archivos .txt, .csv o .json de hasta '
                                                         f'{MAX_FILE_BYTES // 1_000_000} MB', type='negative')) \
            .props('accept=.txt,.csv,.json flat bordered').classes('w-full')
        found_box = ui.column().classes('w-full gap-2')

    def _found(self, filename: str, found: dict, done) -> None:
        name = ui.input('Nombre del conjunto', value=filename.rsplit('.', 1)[0]) \
            .props('outlined dense maxlength=255').classes('w-72 max-w-full').mark('dataset-file-name')
        ui.label(f'{len(found["rows"])} fila(s) · columnas: {", ".join(found["columns"])}') \
            .classes('text-sm text-gray-600 break-all')
        with ui.element('div').classes('w-full overflow-auto').style('max-height:260px'):
            _table(found['columns'], found['rows'][:PREVIEW])
        if len(found['rows']) > PREVIEW:
            ui.label(f'… y {len(found["rows"]) - PREVIEW} fila(s) más.').classes('text-xs text-gray-500')

        def save():
            self._created({'name': name.value or '', 'columns': found['columns'],
                           'rows': [{'values': r} for r in found['rows']]})
            self.cards.refresh()
            done()
        with ui.row().classes('gap-2'):
            ui.button('Guardar conjunto', icon='save', on_click=guard(save)).props('color=primary')
            ui.button('Descartar', on_click=done).props('flat')

    def _by_hand(self) -> None:
        ui.label('O creá uno a mano').classes('font-medium text-sm')
        empty = (['valor'], [{'values': {}}])
        name = ui.input('Nombre del conjunto').props('outlined dense maxlength=255').classes('w-72 max-w-full') \
            .mark('dataset-name')
        grid = Grid(*empty)

        def save():
            self._created({'name': name.value or '', **grid.value()})
            name.set_value('')
            self.cards.refresh()
            grid.reset(*empty)
        ui.button('Guardar conjunto', icon='save', on_click=guard(save)).props('outline color=primary').classes('mt-2') \
            .mark('dataset-save')

    def _cards(self) -> None:
        found = _invoke('list', None, self.project_id)['datasets']
        if not found:
            empty_state('No hay conjuntos de datos todavía. Subí uno o creá uno a mano, arriba.')
            return
        usage = {u['dataset_id']: u for u in _invoke('usage', None, self.project_id)['datasets']}
        for dataset in found:
            self._card(dataset, usage[dataset['id']])

    def _card(self, dataset: dict, usage: dict) -> None:
        with ui.card().classes('w-full'):
            with ui.row().classes('items-center gap-3 w-full sm:flex-nowrap'):
                with ui.column().classes('gap-0 grow min-w-0'):
                    ui.label(dataset['name']).classes('font-semibold break-all')
                    ui.label(f'{dataset["row_count"]} fila(s) · {", ".join(dataset["columns"])}') \
                        .classes('text-sm text-gray-500 break-all')
                    used = _used(usage)
                    if used:
                        ui.label(used).classes('text-xs text-gray-500 break-words')
                ui.button('Ver muestra', icon='casino', on_click=lambda: self._sample(dataset)).props('outline dense')
                ui.button(icon='edit', on_click=lambda: ui.navigate.to(f'{EDIT_ROUTE}?id={dataset["id"]}')) \
                    .props('flat round dense').tooltip('Editar')
                ui.button(icon='delete', on_click=lambda: self._delete(dataset, usage)) \
                    .props('flat round dense color=negative').tooltip('Eliminar')
            with ui.row().classes('items-center gap-1 flex-wrap mt-1'):
                ui.label('Uso:').classes('text-xs text-gray-500')
                for token in dataset['tokens'][:TOKENS_SHOWN]:
                    ui.label(token).classes('text-xs font-mono bg-gray-100 px-1 rounded cursor-pointer break-all') \
                        .on('click', lambda _, token=token: copy_text(token)).tooltip('Copiar')
                if len(dataset['tokens']) > TOKENS_SHOWN:
                    ui.label(f'… y {len(dataset["tokens"]) - TOKENS_SHOWN} más').classes('text-xs text-gray-500')

    def _sample(self, dataset: dict) -> None:
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[700px] max-w-full'):
            ui.label(f'Muestra de «{dataset["name"]}»').classes('text-lg font-semibold')

            @ui.refreshable
            def row():
                found = _invoke('sample', {'dataset_id': dataset['id']}, self.project_id)
                ui.label(f'Fila {found["number"]} de {dataset["row_count"]}').classes('text-sm text-gray-600')
                with ui.element('div').classes('w-full overflow-auto'):
                    _table(dataset['columns'], [found['values']])
            row()
            ui.label('Una fila elegida al azar: así se ve exactamente lo que {{random:…}} devolvería.') \
                .classes('text-xs text-gray-500')
            with ui.row().classes('gap-2'):
                ui.button('Otra fila', icon='casino', on_click=guard(lambda: row.refresh())).props('outline dense')
                ui.button('Cerrar', on_click=dialog.close).props('flat')
        dialog.on('hide', dialog.delete)
        dialog.open()

    def _delete(self, dataset: dict, usage: dict) -> None:
        def accept():
            _invoke('delete', {'dataset_id': dataset['id']}, self.project_id)
            ui.notify(f'Conjunto «{dataset["name"]}» eliminado', type='positive')
            self.cards.refresh()
        named = f' Dejará de resolver en: {", ".join(usage["tests"])}.' if usage['tests'] else ''
        with self.stage:
            confirm(f'¿Eliminar «{dataset["name"]}»?{named}', accept)


def _used(usage: dict) -> str:
    parts = []
    if usage['flows']:
        parts.append('Sortean de él: ' + ', '.join(usage['flows']))
    if usage['tests']:
        parts.append('Lo nombran: ' + ', '.join(usage['tests']))
    return ' · '.join(parts)


# --------------------------------------------------------------------------- one of them

def _editor(project_id: str, dataset_id: str) -> None:
    ui.link('← Volver a Conjuntos de datos', LIST_ROUTE).classes('text-sm')
    try:
        found = _invoke('get', {'dataset_id': dataset_id}, project_id)
    except ValueError:
        ui.label('Ese conjunto ya no existe en el proyecto activo.').classes('text-amber-700')
        return
    dataset = found['dataset']
    usage = next(u for u in _invoke('usage', None, project_id)['datasets'] if u['dataset_id'] == dataset['id'])
    with ui.card().classes('w-full gap-2'):
        ui.label(f'Editando «{dataset["name"]}»').classes('text-lg font-semibold break-all')
        name = ui.input('Nombre', value=dataset['name']).props('outlined dense maxlength=255').classes('w-72 max-w-full') \
            .mark('dataset-name')
        if usage['tests']:
            ui.label(f'Lo nombran con {{{{random:…}}}}: {", ".join(usage["tests"])}. Si le cambias el nombre, o el de una '
                     'columna, cámbialo también ahí.').classes('text-xs text-amber-700 break-words')
        grid = Grid(dataset['columns'], found['rows'])

        def save():
            _invoke('update', {'dataset_id': dataset['id'], 'name': name.value or '', **grid.value()}, project_id)
            session.notify_next('Conjunto actualizado', type='positive')
            ui.navigate.to(LIST_ROUTE)
        with ui.row().classes('gap-2 mt-2'):
            ui.button('Guardar cambios', icon='save', on_click=guard(save)).props('color=primary').mark('dataset-save')
            ui.button('Volver sin guardar', on_click=lambda: ui.navigate.to(LIST_ROUTE)).props('flat')


def datasets() -> None:
    with frame('Conjuntos de datos', LIST_ROUTE):
        project_id = require_project()
        if project_id:
            _Datasets(project_id)


def dataset_edit(id: str = '') -> None:
    with frame('Conjunto de datos', LIST_ROUTE):
        project_id = require_project()
        if project_id:
            _editor(project_id, id)


def register() -> None:
    protected_page(LIST_ROUTE)(datasets)
    protected_page(EDIT_ROUTE)(dataset_edit)
