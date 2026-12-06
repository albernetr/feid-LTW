"""Entering (CR-27): with email and password, or as whoever is signed in to this machine's Windows (the application only
listens on this machine). It stands on its own, without the menu: nobody has entered yet."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web.design_system.components.preferences import remembered
from feid_quality.entrypoints.web.design_system.tokens import apply_theme
from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard

ROUTE, HOME = '/login', '/'
PASSWORD, WINDOWS = 'PASSWORD', 'WINDOWS'


async def _enter(capability: str, payload: dict) -> None:
    """Away from the page: checking a password takes its time, and the database may be far."""
    account = (await run.io_bound(session.in_background(f'governance.accounts.{capability}', payload)))['account']
    session.sign_in(account['id'])
    ui.navigate.to(HOME)


def _text(label: str, mark: str, **more) -> ui.input:
    return ui.input(label, **more).props('outlined dense').classes('w-full').mark(mark)


def _secret(label: str, mark: str) -> ui.input:
    return _text(label, mark, password=True, password_toggle_button=True)


class _Person:
    """Who a new account is of."""

    def __init__(self, mark: str) -> None:
        self.first = _text('Nombre', f'{mark}-first')
        self.last = _text('Apellidos', f'{mark}-last')
        self.email = _text('Correo', f'{mark}-email')

    def payload(self) -> dict:
        return {'first_name': self.first.value or '', 'last_name': self.last.value or '', 'email': self.email.value or ''}


class _NewPassword:
    def __init__(self, mark: str) -> None:
        self.password = _secret('Contraseña', f'{mark}-password')
        self.confirm = _secret('Confirmar contraseña', f'{mark}-confirm')

    def value(self) -> str:
        if (self.password.value or '') != (self.confirm.value or ''):
            raise ValueError('Las contraseñas no coinciden')
        return self.password.value or ''


def _first_account(windows: str) -> None:
    ui.label('Bienvenido a Local Test Workspace').classes('text-xl font-semibold')
    ui.label('Crea la primera cuenta para empezar.').classes('text-gray-600')
    person = _Person('login-boot')
    methods = {PASSWORD: 'Elegir una contraseña', **({WINDOWS: f'Usar mi usuario de Windows («{windows}»)'} if windows else {})}
    method = ui.radio(methods, value=PASSWORD).props('inline').mark('login-boot-method')
    with ui.column().classes('w-full gap-2').bind_visibility_from(method, 'value', lambda v: v == PASSWORD):
        password = _NewPassword('login-boot')

    async def create() -> None:
        await _enter('register', {**person.payload(), 'sign_in': method.value,
                                  'password': password.value() if method.value == PASSWORD else None})
    ui.button('Crear cuenta y entrar', icon='person_add', on_click=guard(create)).props('color=primary no-caps') \
        .mark('login-boot-submit')


def _with_password() -> None:
    email = _text('Correo', 'login-email')
    password = _secret('Contraseña', 'login-password')

    async def enter() -> None:
        await _enter('sign_in', {'email': email.value or '', 'password': password.value or ''})
    for field in (email, password):
        field.on('keydown.enter', guard(enter))
    ui.button('Entrar', icon='login', on_click=guard(enter)).props('color=primary no-caps').mark('login-submit')


def _with_windows(windows: str, account: str | None) -> None:
    if not windows:
        ui.label('No se pudo saber qué usuario de Windows tiene abierta la sesión de este equipo.').classes('text-gray-600')
        return
    ui.label(f'Usuario de Windows de este equipo: «{windows}»').classes('text-gray-700')
    if account:
        ui.button(f'Entrar como {account}', icon='login', on_click=guard(lambda: _enter('sign_in', {'sign_in': WINDOWS}))) \
            .props('color=primary no-caps').mark('login-windows-submit')
        return
    ui.label('Primera vez con este usuario: completa tus datos.').classes('text-sm text-gray-600')
    person = _Person('login-windows')
    ui.button('Crear cuenta y entrar', icon='person_add',
              on_click=guard(lambda: _enter('register', {**person.payload(), 'sign_in': WINDOWS}))) \
        .props('color=primary no-caps').mark('login-windows-submit')


def _register() -> None:
    person = _Person('login-register')
    password = _NewPassword('login-register')

    async def create() -> None:
        await _enter('register', {**person.payload(), 'password': password.value()})
    ui.button('Crear cuenta', icon='person_add', on_click=guard(create)).props('outline no-caps').mark('login-register-submit')


def _entry(windows: str, account: str | None) -> None:
    ui.label('Local Test Workspace').classes('text-xl font-semibold')
    with ui.tabs().classes('w-full').props('no-caps') as tabs:
        password_tab = ui.tab('Correo y contraseña').mark('login-tab-password')
        windows_tab = ui.tab('Usuario de Windows').mark('login-tab-windows')
    with ui.tab_panels(tabs, value=password_tab).classes('w-full'):
        with ui.tab_panel(password_tab).classes('gap-2'):
            _with_password()
        with ui.tab_panel(windows_tab).classes('gap-2'):
            _with_windows(windows, account)
    with ui.expansion('Crear cuenta nueva', icon='person_add').classes('w-full').mark('login-register-expansion'):
        _register()


def login() -> None:
    ui.page_title('Entrar · Local Test Workspace')
    apply_theme(remembered('theme', 'auto')[0])      # the theme this browser chose last (WB-24)
    if session.current_user():
        ui.navigate.to(HOME)
        return
    session.sign_out()      # what is left of an account that no longer exists
    state = session.invoke('governance.accounts.entry')
    with ui.column().classes('w-full min-h-screen items-center justify-center bg-gray-50'), \
            ui.card().classes('w-[440px] max-w-full gap-3 m-4'):
        if state['any_account']:
            _entry(state['windows_username'], state['windows_account'])
        else:
            _first_account(state['windows_username'])


def register() -> None:
    ui.page(ROUTE)(login)
