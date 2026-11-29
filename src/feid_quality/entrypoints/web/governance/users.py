"""Moved from the v1 `app/pages/users.py` as it was (no redesign). Every name it takes from the v1 goes through the
host (`users_host.py`), whose Protocol is the exact inventory of what still lives there.

Usuarios: lista de cuentas (nombre, correo, método, alta) — la base para que la app sea multiusuario. Sin
roles/permisos: cualquier cuenta logueada tiene el mismo acceso completo que hoy; esto es solo atribución.
"""
from nicegui import ui
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard

from .users_host import host


AUTH_METHOD_LABEL = {'password': 'Correo y contraseña', 'windows': 'Usuario de Windows'}


def users_list():
    with host().frame('Usuarios', '/users'):
        items = sorted(host().list_items('users'), key=lambda u: (u.get('first_name', ''), u.get('last_name', '')))
        if not items:
            empty_state('No hay usuarios.')
        for item in items:
            with ui.card().classes('w-full'):
                with ui.row().classes('items-center gap-3 w-full no-wrap'):
                    ui.icon('account_circle').classes('text-2xl')
                    with ui.column().classes('gap-0 grow'):
                        name = f'{item.get("first_name", "")} {item.get("last_name", "")}'.strip()
                        ui.label(name + (' (vos)' if item.get('id') == host().current_user_id() else '')).classes('font-semibold')
                        detail = f'{item.get("email", "")} · {AUTH_METHOD_LABEL.get(item.get("auth_method"), item.get("auth_method"))}'
                        if item.get('auth_method') == 'windows' and item.get('windows_username'):
                            detail += f' («{item["windows_username"]}»)'
                        ui.label(detail).classes('text-sm text-gray-500')

                    def remove(i=item):
                        host().delete_user(i['id'])
                        ui.navigate.reload()
                    ui.button(icon='delete', on_click=lambda _, i=item, r=remove: confirm(f'¿Eliminar la cuenta de «{name}»?', r)) \
                        .props('flat round color=negative').tooltip('Eliminar')
