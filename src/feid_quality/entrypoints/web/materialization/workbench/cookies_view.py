"""The cookies of the bench (WB-14): those a person's sends keep for an environment (or, without one, an origin) —
only in memory, while the application is open. Seen, changed, added, removed or all cleared."""
from __future__ import annotations

from nicegui import ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard
from feid_quality.entrypoints.web.design_system.tokens import BORDER


def _scope(draft: dict) -> dict:
    if draft.get('env_id'):
        return {'environment_id': draft['env_id']}
    url = (draft.get('url') or '').strip()
    if not url.startswith(('http://', 'https://')):
        url = f'{draft.get("scheme") or "https"}://{url}' if url else ''
    return {'url': url}


def cookies_dialog(wb) -> None:
    scope = _scope(wb.tab['draft'])
    found = session.invoke('execution.cookies.get', scope, project_id=wb.pid)
    rows = [dict(c) for c in found['cookies']]
    line = f'1px solid {BORDER}'
    with ui.dialog() as dialog, ui.card().classes('w-[860px] max-w-full'):
        ui.label(f'Cookies · {found["label"]}').classes('text-lg font-semibold')
        ui.label('Las que pone el servicio se guardan solas y se envían en las próximas peticiones del banco a ese '
                 'dominio. Viven solo en memoria, para ti, mientras la aplicación está abierta; las ejecuciones '
                 'programadas, los flujos y las suites no las usan.').classes('text-xs text-gray-500')

        @ui.refreshable
        def table():
            if not rows:
                ui.label('No hay cookies guardadas.').classes('text-sm text-gray-500').mark('wb-cookies-empty')
                return
            with ui.element('div').classes('w-full').style(f'border:{line};border-radius:6px;overflow:hidden') \
                    .mark('wb-cookies'):
                with ui.row().classes('w-full items-center no-wrap gap-0 text-xs font-medium text-gray-600') \
                        .style(f'background:var(--ltw-surface-muted);min-height:28px;border-bottom:{line}'):
                    for label, width in (('Nombre', '22%'), ('Valor', None), ('Dominio', '20%'), ('Ruta', '12%')):
                        ui.label(label).classes('px-2' + ('' if width else ' grow')).style(
                            (f'width:{width};' if width else '') + f'border-left:{line}')
                    ui.element('div').style('width:32px')
                for index, cookie in enumerate(rows):
                    with ui.row().classes('w-full items-center no-wrap gap-0') \
                            .style(f'border-bottom:{line}' if index < len(rows) - 1 else ''):
                        ui.input(value=cookie.get('name', ''), placeholder='nombre',
                                 on_change=lambda e, c=cookie: c.__setitem__('name', e.value or '')) \
                            .props('borderless dense').classes('px-2 text-sm font-mono').style('width:22%')
                        ui.input(value=cookie.get('value', ''), password=True, password_toggle_button=True,
                                 on_change=lambda e, c=cookie: c.__setitem__('value', e.value or '')) \
                            .props('borderless dense').classes('px-2 grow text-sm font-mono') \
                            .style(f'border-left:{line}').mark('wb-cookie-value')
                        ui.input(value=cookie.get('domain', ''), placeholder=found['host'],
                                 on_change=lambda e, c=cookie: c.__setitem__('domain', e.value or '')) \
                            .props('borderless dense').classes('px-2 text-sm font-mono') \
                            .style(f'width:20%;border-left:{line}')
                        ui.input(value=cookie.get('path', '/'),
                                 on_change=lambda e, c=cookie: c.__setitem__('path', e.value or '/')) \
                            .props('borderless dense').classes('px-2 text-sm font-mono') \
                            .style(f'width:12%;border-left:{line}')
                        with ui.element('div').classes('flex justify-center').style('width:32px'):
                            ui.button(icon='close', on_click=lambda _, c=cookie: (rows.remove(c), table.refresh())) \
                                .props('flat round dense size=xs color=grey').tooltip('Quitar')
        table()

        def save():
            kept = [{k: c.get(k) for k in ('name', 'value', 'domain', 'path', 'expires', 'secure')}
                    for c in rows if (c.get('name') or '').strip()]
            session.invoke('execution.cookies.put', {**scope, 'cookies': kept}, project_id=wb.pid)
            dialog.close()
            ui.notify(f'{len(kept)} cookie(s) guardada(s)' if kept else 'Cookies borradas', type='positive')

        def clear():
            rows.clear()
            table.refresh()
        with ui.row().classes('w-full items-center gap-2'):
            ui.button('Agregar', icon='add', on_click=lambda: (rows.append({'name': '', 'value': '', 'domain': '',
                                                                            'path': '/'}), table.refresh())) \
                .props('flat dense size=sm color=primary').mark('wb-cookie-add')
            ui.button('Borrar todas', icon='delete_sweep', on_click=clear) \
                .props('flat dense size=sm color=negative').mark('wb-cookies-clear')
            ui.space()
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar', on_click=guard(save)).props('color=primary').mark('wb-cookies-save')
    dialog.open()
