"""Value editors for typed custom fields (list, checklist, table, image/attachment, radio options), moved from
the v1 `app/pages/common.py` (E5.4). File uploads go through the saver the host registers (`set_file_saver`):
where files live is not the design system's business."""
from __future__ import annotations

import uuid
from typing import Callable

from nicegui import ui

_file_saver: Callable | None = None


def set_file_saver(saver: Callable) -> None:
    """`saver(raw: bytes, filename, content_type) -> {id, filename, content_type, size}`."""
    global _file_saver
    _file_saver = saver


def save_file(raw, filename, content_type):
    if _file_saver is None:
        raise RuntimeError('No hay dónde guardar archivos: el anfitrión no registró un almacén')
    return _file_saver(raw, filename, content_type)

async def read_upload(event):
    """Reads an uploaded file with the NiceGUI 3 API."""
    return await event.file.read()


def custom_list_editor(values, key, on_change, with_done=True):
    """Lista editable genérica. `with_done=True` (Check/legacy Lista): shape [{text, done}], con casilla por
    fila (mismo shape que ya usan Definición de Listo/Hecho). `with_done=False` (Lista, viñetas simples):
    shape [str, ...], sin casilla. Si el valor guardado no matchea la forma esperada (p. ej. quedó de cuando
    este field_key era otro field_type), se trata como vacío en vez de reventar — nunca se asume la forma de
    un valor ya existente."""
    items = values.get(key)
    if not isinstance(items, list):
        items = []
        values[key] = items

    @ui.refreshable
    def rows():
        if not items:
            ui.label('Ninguno todavía.').classes('text-sm text-gray-400')
        for i, item in enumerate(items):
            if with_done:
                if not isinstance(item, dict):
                    item = {'text': str(item), 'done': False}
                    items[i] = item
                with ui.row().classes('items-center gap-2 w-full no-wrap'):
                    ui.checkbox(value=bool(item.get('done'))).on_value_change(lambda e, item=item: (item.__setitem__('done', e.value), on_change()))
                    ui.input(value=item.get('text', '')).props('outlined dense').classes('grow').mark(f'list-item-{key}') \
                        .on_value_change(lambda e, item=item: (item.__setitem__('text', e.value), on_change()))
                    ui.button(icon='delete', on_click=lambda _, item=item: (items.remove(item) if item in items else None, rows.refresh(), on_change())) \
                        .props('flat round dense color=negative')
            else:
                with ui.row().classes('items-center gap-2 w-full no-wrap'):
                    ui.input(value=str(item)).props('outlined dense').classes('grow').mark(f'list-item-{key}') \
                        .on_value_change(lambda e, i=i: (items.__setitem__(i, e.value), on_change()))
                    ui.button(icon='delete', on_click=lambda _, i=i: (items.pop(i) if i < len(items) else None, rows.refresh(), on_change())) \
                        .props('flat round dense color=negative')
    rows()
    ui.button('Agregar', icon='add', on_click=lambda: (items.append({'text': '', 'done': False} if with_done else ''), rows.refresh(), on_change())) \
        .props('outline dense color=primary').mark(f'list-add-{key}')


def custom_table_editor(values, key, on_change):
    """Tabla genérica {headers: [str], rows: [[str]]} — filas y columnas editables. Mismo criterio que la lista:
    un valor existente que no matchea esa forma se trata como una tabla nueva, vacía."""
    raw = values.get(key)
    if not isinstance(raw, dict) or not isinstance(raw.get('headers'), list):
        raw = {'headers': ['Columna 1', 'Columna 2'], 'rows': []}
        values[key] = raw

    @ui.refreshable
    def grid():
        with ui.row().classes('items-center gap-2 w-full no-wrap'):
            for i, h in enumerate(raw['headers']):
                ui.input(value=h).props('outlined dense').classes('grow') \
                    .on_value_change(lambda e, i=i: (raw['headers'].__setitem__(i, e.value), on_change()))
            ui.button(icon='add', on_click=lambda: (raw['headers'].append(f'Columna {len(raw["headers"]) + 1}'),
                      [r.append('') for r in raw['rows']], grid.refresh(), on_change())).props('flat round dense').tooltip('Agregar columna')
        for row in raw['rows']:
            while len(row) < len(raw['headers']):
                row.append('')
            with ui.row().classes('items-center gap-2 w-full no-wrap'):
                for c in range(len(raw['headers'])):
                    ui.input(value=row[c]).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, row=row, c=c: (row.__setitem__(c, e.value), on_change()))
                ui.button(icon='delete', on_click=lambda _, row=row: (raw['rows'].remove(row) if row in raw['rows'] else None, grid.refresh(), on_change())) \
                    .props('flat round dense color=negative')
    grid()
    ui.button('Agregar fila', icon='add', on_click=lambda: (raw['rows'].append([''] * len(raw['headers'])), grid.refresh(), on_change())) \
        .props('outline dense color=primary')


def _custom_file_editor(values, key, on_change, accept):
    """Imagen/adjunto: sube el archivo con el almacén del anfitrión (`set_file_saver`) y guarda solo la
    referencia {id, filename, content_type, size} en `values` — nunca el blob."""
    label = ui.label('')

    def refresh_label():
        ref = values.get(key)
        label.set_text(f'Archivo: {ref["filename"]} ({ref.get("size", 0)} bytes)' if isinstance(ref, dict) and ref.get('filename') else 'Ningún archivo todavía.')

    async def on_upload(event):
        try:
            raw = await read_upload(event)
            values[key] = save_file(raw, event.file.name, event.file.content_type)
            refresh_label()
            on_change()
        except Exception as exc:
            ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
    ui.upload(on_upload=on_upload, auto_upload=True).props(f'flat bordered accept="{accept}"').classes('w-full')
    refresh_label()

    def remove():
        values[key] = None
        refresh_label()
        on_change()
    ui.button('Quitar archivo', icon='close', on_click=remove).props('flat dense color=negative')


def radio_options_editor(node):
    """Opciones FIJAS de un campo 'radio' — mismo patrón visual que una lista editable, pero de strings
    planos (sin casilla): cada registro que use esta plantilla elige UNA de estas opciones, nunca escribe
    las suyas (se limpian y deduplican al guardar)."""
    options = node.setdefault('options', [])

    @ui.refreshable
    def rows():
        for i, opt in enumerate(options):
            with ui.row().classes('items-center gap-2 w-full no-wrap'):
                ui.input(value=opt).props('outlined dense').classes('grow').mark('template-node-radio-option') \
                    .on_value_change(lambda e, i=i: options.__setitem__(i, e.value))
                ui.button(icon='delete', on_click=lambda _, i=i: (options.pop(i) if i < len(options) else None, rows.refresh())) \
                    .props('flat round dense color=negative')
    rows()
    ui.button('Agregar opción', icon='add', on_click=lambda: (options.append(''), rows.refresh())) \
        .props('outline dense color=primary').mark('template-node-radio-add')
