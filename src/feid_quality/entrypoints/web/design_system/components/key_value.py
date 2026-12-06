"""Key/value editing. Two contracts on purpose, because the data differs:

- `key_value_rows`: a list of rows `{'on', 'key', 'value'}`; a row can be switched off and kept (headers,
  query, variables of a request), with a bulk-text mode.
- `dict_editor`: a plain `dict[str, str]` edited in place, no on/off.

Both take their data by reference so they keep working when the host replaces its draft."""
import re
from typing import Callable, Iterable, Optional

from nicegui import ui

from ..tokens import BORDER


def row(key: str = '', value: str = '', on: bool = True, description: str = '') -> dict:
    return {'on': on, 'key': key, 'value': value, 'description': description}


def parse_bulk(text: str) -> list:
    """'Key: value' / 'key=value' lines -> rows; a leading '#' keeps the row but switches it off."""
    rows = []
    for line in (text or '').splitlines():
        line = line.strip()
        if not line:
            continue
        on = not line.startswith('#')
        line = line.lstrip('#').strip()
        match = re.match(r'^([^:=]+?)\s*[:=]\s*(.*)$', line)
        rows.append(row(match.group(1).strip(), match.group(2).strip(), on) if match else row(line, '', on))
    return rows


def format_bulk(rows: list) -> str:
    return '\n'.join(('' if r.get('on', True) else '# ') + f'{r["key"]}: {r["value"]}' for r in rows if (r.get('key') or '').strip())


def key_value_rows(get_rows: Callable[[], list], key_label: str = 'Nombre', value_label: str = 'Valor',
                   on_change: Optional[Callable[[], None]] = None, suggestions: Iterable[tuple] = (),
                   described: bool = False):
    """Rows with an on/off checkbox (switched-off rows are kept but not sent) and a bulk-text mode. Takes a
    GETTER so it keeps working when the draft is replaced. `suggestions`: (label, key, value) quick-add buttons.
    `described`: a third column, what each row is for (as Bruno's Description); the bulk text does not carry it."""
    key_width = '30%' if described else '40%'
    state = {'bulk': False}

    @ui.refreshable
    def view():
        rows = get_rows()
        if state['bulk']:
            area = ui.textarea(value=format_bulk(rows), placeholder=f'{key_label}: {value_label}  (una por línea; # al inicio la desactiva)') \
                .props('outlined dense autogrow input-class=font-mono').classes('w-full')

            def apply(e=None):
                described_as = {r.get('key'): r.get('description', '') for r in rows}   # the text mode does not carry them
                rows[:] = [{**r, 'description': described_as.get(r['key'], '')} for r in parse_bulk(area.value)]
                if on_change:
                    on_change()
            area.on('blur', apply)
        else:
            # A compact table, as in the API clients people already know: a header, thin lines, borderless cells.
            line = f'1px solid {BORDER}'
            with ui.element('div').classes('w-full').style(f'border:{line};border-radius:6px;overflow:hidden') \
                    .mark('kv-table'):
                with ui.row().classes('w-full items-center no-wrap gap-0 text-xs font-medium text-gray-600') \
                        .style(f'background:var(--ltw-surface-muted);min-height:30px' + (f';border-bottom:{line}' if rows else '')):
                    ui.element('div').style('width:36px')
                    ui.label(key_label).classes('px-2').style(f'width:{key_width};border-left:{line}')
                    ui.label(value_label).classes('px-2 grow').style(f'border-left:{line}')
                    if described:
                        ui.label('Descripción').classes('px-2').style(f'width:30%;border-left:{line}')
                    ui.element('div').style('width:32px')
                for index, item in enumerate(list(rows)):
                    with ui.row().classes('w-full items-center no-wrap gap-0') \
                            .style(f'border-bottom:{line}' if index < len(rows) - 1 else ''):
                        with ui.element('div').classes('flex justify-center').style('width:36px'):
                            ui.checkbox(value=item.get('on', True)).props('dense size=xs') \
                                .on_value_change(lambda e, r=item: (r.__setitem__('on', e.value), on_change and on_change()))
                        ui.input(placeholder=key_label, value=item['key']).props('borderless dense') \
                            .classes('px-2 text-sm font-mono').style(f'width:{key_width};border-left:{line}') \
                            .on_value_change(lambda e, r=item: (r.__setitem__('key', e.value), on_change and on_change()))
                        ui.input(placeholder=value_label, value=item['value']).props('borderless dense') \
                            .classes('px-2 grow text-sm font-mono').style(f'border-left:{line}') \
                            .on_value_change(lambda e, r=item: (r.__setitem__('value', e.value), on_change and on_change()))
                        if described:
                            ui.input(placeholder='Para qué sirve', value=item.get('description', '')).props('borderless dense') \
                                .classes('px-2 text-sm text-gray-600').style(f'width:30%;border-left:{line}') \
                                .mark('kv-description') \
                                .on_value_change(lambda e, r=item: (r.__setitem__('description', e.value or ''),
                                                                    on_change and on_change()))
                        with ui.element('div').classes('flex justify-center').style('width:32px'):
                            ui.button(icon='close', on_click=lambda _, r=item: (rows.remove(r), view.refresh(), on_change and on_change())) \
                                .props('flat round dense size=xs color=grey').tooltip('Quitar')
        with ui.row().classes('items-center gap-2'):
            if not state['bulk']:
                ui.button('Agregar', icon='add', on_click=lambda: (rows.append(row()), view.refresh())).props('flat dense color=primary size=sm')
            for label, key, value in suggestions:
                ui.button(label, on_click=lambda _, k=key, v=value: (rows.append(row(k, v)), view.refresh(), on_change and on_change())).props('flat dense size=sm color=grey no-caps')
            ui.space()
            ui.switch('Texto', value=state['bulk'], on_change=lambda e: (state.__setitem__('bulk', e.value), view.refresh())).props('dense').tooltip('Edición masiva: una línea por elemento')
    view()
    return view


def dict_editor(state: dict, key_label: str = 'Nombre', value_label: str = 'Valor'):
    """Visual editor for a dict[str, str]; `state` is mutated in place."""
    @ui.refreshable
    def rows():
        for key in list(state):
            with ui.row().classes('w-full items-center gap-2 no-wrap'):
                name = ui.input(key_label, value=key).props('outlined dense').classes('w-48')
                value = ui.input(value_label, value=str(state[key])).props('outlined dense').classes('grow')

                held = {'key': key}   # the row's key in `state` now: a rename does not redraw the row

                def rename(_, held=held, widget=name):
                    new = (widget.value or '').strip()
                    if new and new != held['key'] and new not in state:
                        state[new] = state.pop(held['key'])
                        held['key'] = new

                name.on('blur', rename)
                value.on_value_change(lambda e, held=held: state.__setitem__(held['key'], e.value))
                ui.button(icon='delete', on_click=lambda _, held=held: (state.pop(held['key'], None), rows.refresh())).props('flat round dense color=negative').tooltip('Quitar')
        ui.button('Agregar', icon='add', on_click=lambda: (state.setdefault(f'nuevo_{len(state) + 1}', ''), rows.refresh())).props('flat dense color=primary')
    rows()
    return rows
