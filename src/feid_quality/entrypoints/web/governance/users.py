"""Usuarios (CR-27): who can enter. Every account has the same access; it says who did what. It talks only to capabilities,
through the web session."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, guard, local_time
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

ROUTE, ENTRY = '/users', '/login'
PASSWORD = 'PASSWORD'


def _invoke(name: str, payload: dict | None = None) -> dict:
    return session.invoke(f'governance.accounts.{name}', payload)


def _how(account: dict) -> str:
    return 'Correo y contraseña' if account['sign_in'] == PASSWORD else f'Usuario de Windows («{account["windows_username"]}»)'


class _Users:
    def __init__(self) -> None:
        self.stage = ui.element('div')   # what opens before the list is drawn again lives here
        self.view = ui.refreshable(self._draw)
        self.view()

    def _draw(self) -> None:
        own = session.signed_in_id()
        for account in _invoke('list')['accounts']:
            with ui.card().classes('w-full'), ui.row().classes('items-center gap-3 w-full no-wrap'):
                ui.icon('account_circle').classes('text-2xl')
                with ui.column().classes('gap-0 grow min-w-0'):
                    with ui.row().classes('items-center gap-2'):
                        ui.label(account['name']).classes('font-semibold')
                        if account['id'] == own:
                            ui.badge('tú', color='primary').props('outline')
                    ui.label(f'{account["email"]} · {_how(account)} · desde el {local_time(account["created_at"])[:10]}') \
                        .classes('text-sm text-gray-500 break-all')
                self._actions(account, account['id'] == own)

    def _actions(self, account: dict, own: bool) -> None:
        def button(icon: str, tip: str, action, color: str = 'grey-8') -> None:
            ui.button(icon=icon, on_click=action).props(f'flat round dense color={color}').tooltip(tip) \
                .mark(f'user-{icon}-{account["id"]}')
        if own and account['sign_in'] == PASSWORD:
            button('key', 'Cambiar mi contraseña', self._password)
        button('edit', 'Editar', lambda: self._edit(account))
        button('delete', 'Eliminar', lambda: self._remove(account, own), 'negative')

    def _done(self, text: str) -> None:
        with self.stage:
            ui.notify(text, type='positive')
        self.view.refresh()

    def _buttons(self, save, label: str = 'Guardar') -> None:
        with ui.row().classes('justify-end w-full gap-2'):
            ui.button('Cancelar', on_click=self.dialog.close).props('flat no-caps')
            ui.button(label, icon='save', on_click=guard(save)).props('color=primary no-caps').mark('user-save')

    def _open(self, title: str):
        with self.stage, ui.dialog() as self.dialog, ui.card().classes('w-[420px] max-w-full') as card:
            ui.label(title).classes('text-lg font-semibold')
        self.dialog.on('hide', self.dialog.delete)
        self.dialog.open()
        return card

    def _edit(self, account: dict) -> None:
        with self._open('Editar cuenta'):
            fields = {name: ui.input(label, value=account[name]).props('outlined dense').classes('w-full').mark(f'user-{name}')
                      for name, label in (('first_name', 'Nombre'), ('last_name', 'Apellidos'), ('email', 'Correo'))}

            def save() -> None:
                _invoke('update', {'account_id': account['id'], **{k: f.value or '' for k, f in fields.items()}})
                self.dialog.close()
                if account['id'] == session.signed_in_id():     # the header says their name
                    session.notify_next('Cuenta guardada', type='positive')
                    ui.navigate.reload()
                    return
                self._done('Cuenta guardada')
            self._buttons(save)

    def _password(self) -> None:
        with self._open('Cambiar mi contraseña'):
            def secret(label: str, mark: str) -> ui.input:
                return ui.input(label, password=True, password_toggle_button=True).props('outlined dense').classes('w-full') \
                    .mark(mark)
            current, new, again = (secret(label, mark) for label, mark in (
                ('Contraseña actual', 'user-current'), ('Contraseña nueva', 'user-new'), ('Confirmar la nueva', 'user-again')))

            async def save() -> None:
                if (new.value or '') != (again.value or ''):
                    raise ValueError('Las contraseñas no coinciden')
                await run.io_bound(session.in_background('governance.accounts.change_password', {
                    'current': current.value or '', 'new': new.value or ''}))
                self.dialog.close()
                self._done('Contraseña cambiada')
            self._buttons(save, 'Cambiar')

    def _remove(self, account: dict, own: bool) -> None:
        def accept() -> None:
            _invoke('delete', {'account_id': account['id']})
            if own:
                session.sign_out()
                ui.navigate.to(ENTRY)
                return
            self._done(f'Cuenta de «{account["name"]}» eliminada')
        with self.stage:
            confirm('¿Eliminar tu cuenta? Saldrás de la aplicación.' if own else f'¿Eliminar la cuenta de «{account["name"]}»? '
                    'Lo que hizo queda.', accept)


def users_list() -> None:
    with frame('Usuarios', ROUTE):
        ui.label('Todas las cuentas tienen el mismo acceso: dicen quién creó y quién ejecutó cada cosa. Una nueva se crea en la '
                 'pantalla de entrada.').classes('text-sm text-gray-500')
        _Users()


def register() -> None:
    protected_page(ROUTE)(users_list)
