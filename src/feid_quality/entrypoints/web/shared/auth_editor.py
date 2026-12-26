"""The editor of an AuthSpec (WB-6), the same for a request of the bench and for an environment: it edits the dict
in place and holds only NAMES of secrets (the values live in the credential store, created in «Secretos»)."""
from __future__ import annotations

from typing import Callable

from nicegui import ui

from feid_quality.shared_kernel.auth import AUTH_LABELS

NEVER_STORED = 'Los valores nunca se guardan en la base ni en exportaciones: elige el NOMBRE de un secreto (créalo en ' \
               '«Secretos», en la lista de ambientes).'


def _secret(auth: dict, key: str, names: list[str], label: str, mark: str):
    current = auth.get(key) or None
    options = names if current in names or current is None else [*names, current]
    # a name may also be typed: a secret of another machine, or an environment variable with that name
    return ui.select(options, value=current, label=label, clearable=True, with_input=True, new_value_mode='add-unique',
                     on_change=lambda e: auth.__setitem__(key, e.value or '')) \
        .props('outlined dense').classes('w-72').mark(mark)


def _text(auth: dict, key: str, label: str, mark: str, placeholder: str = '', classes: str = 'w-72'):
    return ui.input(label, value=auth.get(key) or '', placeholder=placeholder,
                    on_change=lambda e: auth.__setitem__(key, e.value or '')) \
        .props('outlined dense').classes(classes).mark(mark)


def basic_fields(auth: dict, names: list[str]) -> None:
    with ui.row().classes('gap-3 w-full'):
        _text(auth, 'username', 'Usuario', 'auth-username', 'qa o {{usuario}}')
        _secret(auth, 'secret', names, 'Secreto con la contraseña', 'auth-password-secret')
    ui.label('Se envía Authorization: Basic con usuario:contraseña en base64.').classes('text-xs text-gray-500')


def oauth2_fields(auth: dict, names: list[str]) -> None:
    auth.setdefault('grant', 'client_credentials')
    auth.setdefault('client_auth', 'body')

    @ui.refreshable
    def by_grant():
        if auth.get('grant') == 'password':
            with ui.row().classes('gap-3 w-full'):
                _text(auth, 'username', 'Usuario', 'auth-oauth2-username', 'qa o {{usuario}}')
                _secret(auth, 'secret', names, 'Secreto con la contraseña', 'auth-oauth2-password')
    ui.toggle({'client_credentials': 'Client credentials', 'password': 'Password'}, value=auth['grant'],
              on_change=lambda e: (auth.__setitem__('grant', e.value), by_grant.refresh())) \
        .props('dense no-caps size=sm').mark('auth-oauth2-grant')
    _text(auth, 'token_url', 'URL del token', 'auth-oauth2-token-url', 'https://auth.ejemplo.com/oauth/token',
          'w-full')
    with ui.row().classes('gap-3 w-full'):
        _text(auth, 'client_id', 'Client ID', 'auth-oauth2-client-id')
        _secret(auth, 'client_secret', names, 'Secreto con el client secret (opcional)', 'auth-oauth2-client-secret')
    by_grant()
    with ui.row().classes('gap-3 w-full items-center'):
        _text(auth, 'scope', 'Scope (opcional)', 'auth-oauth2-scope', 'read write')
        ui.select({'body': 'Credenciales del cliente en el body', 'header': 'Credenciales del cliente en header Basic'},
                  value=auth['client_auth'], on_change=lambda e: auth.__setitem__('client_auth', e.value)) \
            .props('outlined dense').classes('w-80').mark('auth-oauth2-client-auth')
    ui.label('El token se pide la primera vez que hace falta y se reutiliza (solo en memoria, nunca se guarda) hasta '
             'poco antes de expirar; si el servicio responde 401 se pide uno nuevo y se reintenta una vez. Los textos '
             'admiten {{variables}}.').classes('text-xs text-gray-500')


def auth_editor(auth: dict, names: list[str], *, inherited: Callable[[], str] | None = None,
                on_change: Callable[[], None] | None = None) -> None:
    """Every kind, chosen in the editor itself (the bench). `inherited`: what the environment sends, when the
    request takes it."""
    auth.setdefault('type', 'inherit' if inherited else 'none')
    types = {k: v for k, v in AUTH_LABELS.items() if inherited or k != 'inherit'}

    @ui.refreshable
    def fields():
        kind = auth.get('type')
        if kind == 'inherit':
            ui.label(f'Usa la del ambiente: {inherited() if inherited else "—"}.').classes('text-sm text-gray-600') \
                .mark('auth-inherited')
            return
        if kind == 'none':
            ui.label('No se envía ninguna autenticación, aunque el ambiente tenga una.').classes('text-sm text-gray-600')
            return
        if kind in ('bearer', 'api_key'):
            with ui.row().classes('gap-3 w-full'):
                _secret(auth, 'secret', names, 'Secreto con el token' if kind == 'bearer' else 'Secreto con la clave',
                        'auth-secret')
                _text(auth, 'env_var', '…o variable de entorno', 'auth-env-var', 'QA_TOKEN', 'w-60')
            if kind == 'api_key':
                auth.setdefault('in', 'header')
                with ui.row().classes('gap-3 items-center'):
                    _text(auth, 'header', 'Nombre', 'auth-key-name', 'X-API-Key', 'w-60')
                    ui.toggle({'header': 'En un header', 'query': 'En la query'}, value=auth['in'],
                              on_change=lambda e: auth.__setitem__('in', e.value)) \
                        .props('dense no-caps size=sm').mark('auth-key-in')
            else:
                ui.label('Se envía Authorization: Bearer <token>. Para obtener el token solo, configúralo en el '
                         'ambiente.').classes('text-xs text-gray-500')
        elif kind == 'basic':
            basic_fields(auth, names)
        elif kind == 'oauth2':
            oauth2_fields(auth, names)
        ui.label(NEVER_STORED).classes('text-xs text-gray-500')

    def choose(kind):
        keep = {k: v for k, v in auth.items() if k not in ('type',)}
        auth.clear()
        auth.update(keep, type=kind)
        fields.refresh()
        if on_change:
            on_change()
    ui.select(types, value=auth['type'], label='Autenticación', on_change=lambda e: choose(e.value)) \
        .props('outlined dense').classes('w-60').mark('auth-type')
    fields()
