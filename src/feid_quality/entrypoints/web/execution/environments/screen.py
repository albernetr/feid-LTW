"""Ambientes (CR-7): where the project's tests run — the list with the secrets of the installation, and the page of one
environment (its authentication, its variables and how its UI tests start signed in). It talks only to capabilities,
through the web session."""
import json
from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard, local_time
from feid_quality.entrypoints.web.design_system.components import dict_editor as kv_editor
from feid_quality.entrypoints.web.shared.auth_editor import basic_fields, oauth2_fields
from feid_quality.entrypoints.web.shell.frame import frame, protected_page, require_project

LIST_ROUTE, EDIT_ROUTE = '/environments', '/environments/edit'

AUTH_LABELS = {'none': 'Sin autenticación', 'bearer': 'Bearer', 'api_key': 'API Key', 'basic': 'Basic',
               'oauth2': 'OAuth 2.0'}


def _delete_environment(pid, env_id, env_name, on_done):
    def remove():
        session.invoke('execution.environments.delete', {'environment_id': env_id}, project_id=pid)
        session.notify_next('Ambiente eliminado', type='positive')
        on_done()
    confirm(f'¿Eliminar el ambiente «{env_name}»?', remove)


def _auth_fields(kind, secret, env_var, header, key_in, details) -> dict:
    """What the configuration takes of the authentication chosen: Bearer and API Key keep their own fields here;
    Basic and OAuth 2.0 come from the shared editor."""
    if kind in ('basic', 'oauth2'):
        return {'secret': details.get('secret') or '', 'env_var': '', 'header': '',
                'auth_details': {k: v for k, v in details.items() if k != 'secret'}}
    return {'secret': secret or '', 'env_var': env_var or '', 'header': header or '',
            'auth_details': {'in': key_in} if kind == 'api_key' else {}}


def _connection_fields(connection: dict, names: list) -> None:
    """How its requests reach the service (WB-16): a client certificate (mTLS) and a proxy, by NAMES of secrets."""
    def secret(key: str, label: str, mark: str):
        current = connection.get(key) or None
        options = names if current in names or current is None else [*names, current]
        ui.select(options, value=current, label=label, clearable=True, with_input=True, new_value_mode='add-unique',
                  on_change=lambda e: connection.__setitem__(key, e.value or ''))             .props('outlined dense').classes('w-72').mark(mark)

    def text(key: str, label: str, placeholder: str, mark: str, classes: str = 'w-72'):
        ui.input(label, value=connection.get(key) or '', placeholder=placeholder,
                 on_change=lambda e: connection.__setitem__(key, (e.value or '').strip()))             .props('outlined dense').classes(classes).mark(mark)
    with ui.expansion('Conexión: certificado de cliente (mTLS) y proxy',
                      value=bool(connection)).classes('w-full').mark('env-connection'):
        ui.label('Para las peticiones API de este ambiente (banco, ejecuciones, flujos y suites); no para las pruebas '
                 'UI con navegador.').classes('text-xs text-gray-500')
        ui.label('Certificado de cliente').classes('text-sm font-medium mt-1')
        with ui.row().classes('gap-3 w-full'):
            secret('client_cert', 'Secreto del certificado', 'env-client-cert')
            secret('client_key', 'Secreto de la clave (si va aparte)', 'env-client-key')
            secret('client_cert_password', 'Secreto con su contraseña (opcional)', 'env-client-cert-password')
        ui.label('El valor del secreto es la ruta del archivo en esta máquina (.pem, .pfx o .p12) o el PEM mismo (desde '
                 'una variable de entorno: el almacén de Windows no admite valores tan largos).')             .classes('text-xs text-gray-500')
        ui.label('Proxy').classes('text-sm font-medium mt-2')
        with ui.row().classes('gap-3 w-full'):
            text('proxy_url', 'URL del proxy', 'http://proxy.empresa.com:8080', 'env-proxy-url', 'w-80')
            text('proxy_username', 'Usuario (opcional)', '', 'env-proxy-user', 'w-48')
            secret('proxy_password', 'Secreto con su contraseña', 'env-proxy-password')


def _secret_names():
    return session.invoke('governance.secrets.list')['names']


def environments_list():
    with frame('Ambientes y secretos', LIST_ROUTE):
        pid = require_project()
        if not pid:
            return
        items = session.invoke('execution.environments.list', project_id=pid)['environments']

        ui.button('Nuevo ambiente', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary')

        if not items:
            empty_state('No hay ambientes en este proyecto.')
        else:
            columns = [
                {'name': 'name', 'label': 'Nombre', 'field': 'name', 'align': 'left', 'sortable': True},
                {'name': 'base_url', 'label': 'URL base', 'field': 'base_url', 'align': 'left'},
                {'name': 'kind', 'label': 'Tipo', 'field': 'kind', 'align': 'center'},
                {'name': 'auth', 'label': 'Autenticación', 'field': 'auth', 'align': 'left'},
                {'name': 'variables', 'label': 'Variables', 'field': 'variables', 'align': 'center'},
                {'name': 'actions', 'label': '', 'field': 'id', 'align': 'right'},
            ]

            def rows():
                return [{'id': e['id'], 'name': e['name'], 'base_url': e['base_url'], 'kind': e['kind_label'],
                        'auth': AUTH_LABELS.get(e['auth'].get('type', 'none'), e['auth'].get('type')),
                        'variables': len(e.get('variables') or {})} for e in items]

            table = ui.table(columns=columns, rows=rows(), row_key='id', pagination=15).classes('w-full').mark('environments-table')
            table.props('flat bordered')
            table.add_slot('body-cell-base_url', '''<q-td :props="props"><span class="font-mono text-sm text-gray-700">{{ props.value }}</span></q-td>''')
            table.add_slot('body-cell-kind', r'''
                <q-td :props="props">
                    <q-badge :color="props.value === 'Frontend' ? 'purple' : (props.value === 'Backend' ? 'blue-grey' : 'teal')">{{ props.value }}</q-badge>
                </q-td>
            ''')
            table.add_slot('body-cell-auth', '''<q-td :props="props"><q-badge color="grey-6">{{ props.value }}</q-badge></q-td>''')
            table.add_slot('body-cell-variables', r'''
                <q-td :props="props">
                    <q-chip v-if="props.value" dense size="sm" color="blue-1" text-color="dark">{{ props.value }}</q-chip>
                    <span v-else class="text-grey-5">—</span>
                </q-td>
            ''')
            table.add_slot('body-cell-actions', r'''
                <q-td :props="props" class="text-right" @click.stop>
                    <q-btn flat dense round icon="edit" color="grey-8" @click="$parent.$emit('editEnv', props.row)">
                        <q-tooltip>Editar</q-tooltip>
                    </q-btn>
                    <q-btn flat dense round icon="delete" color="negative" @click="$parent.$emit('deleteEnv', props.row)">
                        <q-tooltip>Eliminar</q-tooltip>
                    </q-btn>
                </q-td>
            ''')
            table.on('rowClick', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args[1]["id"]}'))
            table.on('editEnv', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args["id"]}'))
            table.on('deleteEnv', lambda e: _delete_environment(pid, e.args['id'], e.args['name'], ui.navigate.reload))
            ui.label('Haz clic en una fila (o en editar) para ver el detalle; elimina directamente con el icono.').classes('text-sm text-gray-500')

        with ui.card().classes('w-full mt-2'):
            ui.label('Secretos (almacén seguro del sistema operativo)').classes('text-lg font-semibold')
            ui.label('Se guardan en Windows Credential Manager / Keychain / Secret Service. Úsalos como {{secret:nombre}} o en la autenticación del ambiente.').classes('text-gray-500 text-sm')
            with ui.row().classes('items-end gap-3'):
                secret_name = ui.input('Nombre').props('outlined dense').classes('w-52')
                secret_value = ui.input('Valor', password=True, password_toggle_button=True).props('outlined dense').classes('w-72')

                def store():
                    session.invoke('governance.secrets.store', {'name': (secret_name.value or '').strip(), 'value': secret_value.value or ''})
                    session.notify_next('Secreto guardado', type='positive')
                    ui.navigate.reload()
                ui.button('Guardar secreto', icon='lock', on_click=guard(store)).props('outline')
            names = _secret_names()
            if names:
                with ui.row().classes('w-full gap-2 flex-wrap mt-2'):
                    for secret_item in names:
                        def drop(n=secret_item):
                            session.invoke('governance.secrets.forget', {'name': n})
                            ui.navigate.reload()
                        with ui.row().classes('items-center gap-1 border rounded px-2 py-1'):
                            ui.icon('key', color='grey').classes('text-sm')
                            ui.label(secret_item).classes('font-mono text-sm')
                            ui.button(icon='close', on_click=lambda _, n=secret_item, r=drop: confirm(f'¿Eliminar el secreto «{n}»?', r)).props('flat round dense size=sm color=negative')


def environment_edit(id: str = ''):
    with frame('Ambiente' if id else 'Nuevo ambiente', LIST_ROUTE):
        pid = require_project()
        if not pid:
            return
        ui.link('← Volver a Ambientes', LIST_ROUTE).classes('text-sm')
        try:
            form = session.invoke('execution.environments.form', {'environment_id': id or None}, project_id=pid)
        except ValueError:
            ui.label('Este ambiente no existe en el proyecto activo.').classes('text-amber-700')
            return
        current, saved_at = form['configuration'], form['session_saved_at']
        variables = current['variables']

        with ui.card().classes('w-full'):
            ui.label(current['name'] if id else 'Nuevo ambiente').classes('text-xl font-semibold')
            ui.separator().classes('my-2')
            with ui.row().classes('w-full gap-3'):
                name = ui.input('Nombre', value=current['name']).props('outlined dense').classes('w-60').mark('env-name')
                base = ui.input('URL base (API)', value=current['base_url'], placeholder='https://qa.ejemplo.com').props('outlined dense').classes('grow').mark('env-base-url')
            ui_base = ui.input('URL base de la interfaz (si es distinta; opcional)', value=current['ui_base_url']).props('outlined dense').classes('w-full').mark('env-ui-base-url')
            trusted_hosts = ui.input('Hosts adicionales de confianza para Casos UI (separados por coma)',
                                     value=', '.join(current['trusted_hosts']),
                                     placeholder='auth.miempresa.com, miempresa.pingone.com') \
                .props('outlined dense').classes('w-full').mark('env-trusted-hosts')
            ui.label('Un Caso UI solo navega dentro del host de arriba; si el login pasa por otro dominio (SSO/MFA — PingID, Okta, Azure AD…), '
                     'agrégalo aquí o la redirección se bloquea.').classes('text-xs text-gray-500')
            with ui.row().classes('items-center gap-4'):
                env_backend = ui.checkbox('Sirve backend (API)', value=current['is_backend']).mark('env-is-backend')
                env_frontend = ui.checkbox('Sirve frontend (UI)', value=current['is_frontend']).mark('env-is-frontend')
            ui.label('P. ej. un servidor de desarrollo de frontend (localhost:4200) normalmente no sirve API: desmarca «backend» para que no se ofrezca '
                     'en la exploración automática de un contrato.').classes('text-xs text-gray-500')
            auth = ui.select({'none': 'Sin autenticación', 'bearer': 'Bearer token', 'api_key': 'API Key', 'basic': 'Basic',
                              'oauth2': 'OAuth 2.0'}, value=current['auth_type'], label='Autenticación')                 .props('outlined dense').classes('w-60').mark('env-auth-type')
            names = _secret_names()
            # Basic and OAuth 2.0: the same editor a request of the bench has (one AuthSpec for both)
            details = {**current['auth_details'], 'secret': current['secret']}
            with ui.column().classes('w-full gap-2').bind_visibility_from(auth, 'value', lambda v: v == 'basic'):
                basic_fields(details, names)
            with ui.column().classes('w-full gap-2').bind_visibility_from(auth, 'value', lambda v: v == 'oauth2'):
                oauth2_fields(details, names)
            with ui.column().classes('w-full gap-2').bind_visibility_from(auth, 'value', lambda v: v in ('bearer', 'api_key')):
                with ui.row().classes('gap-3 w-full'):
                    secret = ui.select(names, value=current['secret'] if current['secret'] in names else None, label='Secreto guardado en el sistema', clearable=True).props('outlined dense').classes('w-72')
                    envvar = ui.input('…o variable de entorno', value=current['env_var'], placeholder='QA_TOKEN').props('outlined dense').classes('w-60')
                    header_name = ui.input('Header o parámetro (solo API Key)', value=current['header']).props('outlined dense').classes('w-48')
                    key_in = ui.toggle({'header': 'En un header', 'query': 'En la query'},
                                       value=current['auth_details'].get('in') or 'header')                         .props('dense no-caps size=sm').mark('env-key-in')                         .bind_visibility_from(auth, 'value', lambda v: v == 'api_key')
                ui.label('El valor nunca se guarda en la base ni en exportaciones. Créalo en «Secretos» desde la lista de ambientes.').classes('text-gray-500 text-sm')

                ui.separator().classes('my-2')
                refresh0 = current['token']

                def words(v=None):
                    """'clave' (fem.) para API Key, 'token' (masc.) para Bearer — ambos son técnicamente lo
                    mismo (un valor guardado que se inyecta en un header), pero llamarlo «token» en los dos
                    confunde: una API Key casi siempre es estática (se pega desde un panel), un Bearer casi
                    siempre se obtiene por login. El mecanismo de abajo sigue siendo el mismo para ambos a
                    propósito; solo cambia cómo se nombra, con la concordancia de género correcta."""
                    is_key = (v or auth.value) == 'api_key'
                    noun = 'clave' if is_key else 'token'
                    return {'noun': noun, 'el': 'la' if is_key else 'el', 'al': 'a la' if is_key else 'al',
                            'del': 'de la' if is_key else 'del', 'ado': 'a' if is_key else 'o'}

                with ui.row().classes('items-center gap-2'):
                    ui.icon('autorenew', color='primary')
                    ui.label(f'Obtención de {words()["noun"]} (opcional)').classes('font-medium') \
                        .bind_text_from(auth, 'value', lambda v: f'Obtención de {words(v)["noun"]} (opcional)')
                ui.label(f'Describe cómo conseguir {words()["el"]} {words()["noun"]} aunque no quieras que corra solo: déjalo en blanco '
                         'si no aplica, o complétalo para poder pedirlo con el botón de abajo cuando lo necesites.').classes('text-xs text-gray-500') \
                    .bind_text_from(auth, 'value', lambda v: f'Describe cómo conseguir {words(v)["el"]} {words(v)["noun"]} aunque no quieras que corra solo: '
                                     'déjalo en blanco si no aplica, o complétalo para poder pedirlo con el botón de abajo cuando lo necesites.')
                refresh_auto = ui.checkbox(f'Además, actualizar {words()["el"]} {words()["noun"]} automáticamente si falta, expira, o el servicio responde 401',
                                           value=refresh0['enabled']).mark('env-refresh-auto') \
                    .bind_text_from(auth, 'value', lambda v: f'Además, actualizar {words(v)["el"]} {words(v)["noun"]} automáticamente '
                                     'si falta, expira, o el servicio responde 401')
                refresh_mode = ui.select({'http': 'Petición HTTP', 'command': 'Comando del sistema'},
                                         value=refresh0['mode'], label='Mecanismo').props('outlined dense').classes('w-60').mark('env-refresh-mode')
                with ui.column().classes('w-full gap-2').bind_visibility_from(refresh_mode, 'value', lambda v: v == 'http'):
                    with ui.row().classes('w-full gap-3'):
                        refresh_method = ui.select(['GET', 'POST', 'PUT'], value=refresh0['method'], label='Método').props('outlined dense').classes('w-32')
                        refresh_url = ui.input(f'URL del endpoint de {words()["noun"]}', value=refresh0['url'], placeholder='https://auth.ejemplo.com/oauth/token') \
                            .props('outlined dense').classes('grow').mark('env-refresh-url')
                        auth.on_value_change(lambda e: refresh_url.props(f'label="URL del endpoint de {words(e.value)["noun"]}"'))
                    ui.label('Headers y body admiten {{variables}} y {{secret:NOMBRE}} (p. ej. client_id/client_secret guardados aparte).').classes('text-xs text-gray-500')
                    refresh_headers = dict(refresh0['headers'])
                    kv_editor(refresh_headers, 'Header', 'Valor')
                    refresh_body = ui.textarea('Body (JSON, opcional)',
                                               value=json.dumps(refresh0['body'], ensure_ascii=False) if refresh0['body'] is not None else '') \
                        .props('outlined dense autogrow').classes('w-full font-mono').mark('env-refresh-body')
                    with ui.row().classes('w-full gap-3'):
                        refresh_token_path = ui.input(f'Ruta JSONPath {words()["al"]} {words()["noun"]}', value=refresh0['token_path']) \
                            .props('outlined dense').classes('grow').mark('env-refresh-token-path')
                        auth.on_value_change(lambda e: refresh_token_path.props(f'label="Ruta JSONPath {words(e.value)["al"]} {words(e.value)["noun"]}"'))
                        refresh_expires_path = ui.input('Ruta JSONPath a la duración en segundos (opcional)', value=refresh0['expires_path']) \
                            .props('outlined dense').classes('grow').mark('env-refresh-expires-path')
                with ui.column().classes('w-full gap-2').bind_visibility_from(refresh_mode, 'value', lambda v: v == 'command'):
                    with ui.row().classes('items-center gap-2 bg-amber-50 rounded px-3 py-2 w-full'):
                        ui.icon('warning', color='warning')
                        ui.label('El scheduler ejecuta este comando sin supervisión, en esta máquina. Úsalo solo con scripts de confianza.').classes('text-sm text-amber-800')
                    refresh_command = ui.input('Comando', value=refresh0['command'], placeholder='mi-cli login --print-token') \
                        .props('outlined dense').classes('w-full font-mono').mark('env-refresh-command')
                refresh_target = ui.input(f'Guardar {words()["el"]} {words()["noun"]} en este secreto (vacío = el mismo de arriba)', value=refresh0['target_secret']) \
                    .props('outlined dense').classes('w-full').mark('env-refresh-target')
                auth.on_value_change(lambda e: refresh_target.props(
                    f'label="Guardar {words(e.value)["el"]} {words(e.value)["noun"]} en este secreto (vacío = el mismo de arriba)"'))

                def token_source():
                    body_text = (refresh_body.value or '').strip()
                    try:
                        body = json.loads(body_text) if body_text and refresh_mode.value == 'http' else None
                    except ValueError:
                        raise ValueError(f'El body de actualización de {words()["noun"]} no es JSON válido.')
                    return {'mode': refresh_mode.value, 'method': refresh_method.value, 'url': refresh_url.value or '',
                            'headers': refresh_headers, 'body': body, 'token_path': refresh_token_path.value or '',
                            'expires_path': refresh_expires_path.value or '', 'command': refresh_command.value or '',
                            'timeout': refresh0['timeout'], 'target_secret': refresh_target.value or '',
                            'enabled': refresh_auto.value}

                async def test_refresh():
                    w = words()
                    if not id:
                        raise ValueError(f'Guarda el ambiente primero para poder obtener {w["el"]} {w["noun"]}.')
                    ends_with = (await in_background('execution.environments.obtain_token',
                                                     {'environment_id': id, 'token': token_source()}))['ends_with']
                    noun_cap = w['noun'].capitalize()
                    ui.notify(f'{noun_cap} actualizad{w["ado"]}' + (f': termina en «…{ends_with}».' if ends_with else '.'),
                              type='positive')
                refresh_test_btn = ui.button(f'Obtener {words()["noun"]} ahora', icon='play_arrow', on_click=guard(test_refresh)).props('outline dense').mark('env-refresh-test')
                auth.on_value_change(lambda e: refresh_test_btn.props(f'label="Obtener {words(e.value)["noun"]} ahora"'))

            ui.separator().classes('my-2')
            connection = dict(current.get('connection') or {})
            _connection_fields(connection, names)

            ui.separator().classes('my-2')
            ui.label('Variables ({{nombre}} en rutas, headers, body y pasos UI)').classes('font-medium')
            kv_editor(variables, 'Variable', 'Valor')

            def save():
                session.invoke('execution.environments.configure', {'environment_id': id or None, 'configuration': {
                    'name': name.value or '', 'base_url': base.value or '', 'ui_base_url': ui_base.value or '',
                    'trusted_hosts': (trusted_hosts.value or '').split(','),
                    'is_backend': env_backend.value, 'is_frontend': env_frontend.value,
                    'auth_type': auth.value, **_auth_fields(auth.value, secret.value, envvar.value, header_name.value,
                                                            key_in.value, details),
                    'token': token_source() if auth.value in ('bearer', 'api_key') else None,
                    'variables': variables, 'session_mode': session_mode.value, 'connection': connection,
                    **({'live_port': int(live_port.value)} if live_port.value else {}),
                    **({'bridge_port': int(mcp_port.value)} if mcp_port.value else {}),
                    'bridge_profile': mcp_profile.value or ''}}, project_id=pid)
                session.notify_next('Ambiente guardado', type='positive')
                ui.navigate.to(LIST_ROUTE)

            async def in_background(capability, payload):
                """As the person here now, outside the event loop: these open windows or wait for an answer."""
                return await run.io_bound(session.in_background(capability, payload, project_id=pid))

            def sign_in_address():
                return (ui_base.value or base.value or '').strip()

            def live_payload():
                return {'port': int(live_port.value)} if live_port.value else {}

            def mcp_payload():
                return {'port': int(mcp_port.value)} if mcp_port.value else {}

            def show(label, status, open_text, closed_text):
                label.set_text((open_text if status['running'] else closed_text).format(port=status['port']))
                label.classes(replace='text-sm ' + ('text-positive' if status['running'] else 'text-gray-600'))

            ui.separator().classes('my-2')
            ui.label('Sesión para Casos UI (SSO/MFA)').classes('font-medium')
            ui.label('Si el login pasa por SSO/MFA (PingID y similares), ningún Caso UI lo puede completar solo — la aprobación por push al teléfono '
                     'no la puede automatizar ninguna herramienta. Elige una de las tres formas de dejarla ya iniciada:').classes('text-xs text-gray-500')
            session_mode = ui.radio({'captured': 'Sesión guardada', 'live': 'Navegador en vivo', 'mcp': 'Extensión de Chrome (MCP)'},
                                     value=current['session_mode']).props('inline dense').mark('env-session-mode')

            with ui.column().classes('w-full gap-1 pt-1').bind_visibility_from(session_mode, 'value', backward=lambda v: v == 'captured'):
                ui.label(f'Sesión guardada el {local_time(saved_at)}.' if saved_at else
                         'Sin sesión guardada: los Casos UI contra este ambiente arrancan sin iniciar sesión.').classes('text-sm text-gray-600').mark('env-session-status')
                ui.label('Inicia sesión una vez a mano en una ventana aparte (incluida la verificación en dos pasos); los Casos UI arrancan después con '
                         'esas cookies cargadas en un navegador nuevo cada vez. Si el proveedor de identidad ata la sesión al navegador/dispositivo '
                         'concreto (no solo a la cookie), ese navegador nuevo puede quedar rechazado — ahí conviene «Navegador en vivo».').classes('text-xs text-gray-500')

                async def capture():
                    if not id:
                        raise ValueError('Guarda el ambiente primero para poder capturar una sesión.')
                    ui.notify('Se abrirá una ventana de navegador aparte en tu escritorio: inicia sesión ahí (incluida la verificación en dos pasos si la pide) y ciérrala al terminar.', type='info', multi_line=True)
                    await in_background('execution.environments.session.capture',
                                        {'environment_id': id, 'url': sign_in_address()})
                    session.notify_next('Sesión guardada', type='positive')
                    ui.navigate.reload()

                def clear():
                    session.invoke('execution.environments.session.clear', {'environment_id': id}, project_id=pid)
                    session.notify_next('Sesión borrada', type='positive')
                    ui.navigate.reload()
                with ui.row().classes('gap-2'):
                    ui.button('Capturar sesión ahora', icon='fingerprint', on_click=guard(capture)).props('outline dense no-caps').mark('env-session-capture')
                    if saved_at:
                        ui.button('Borrar sesión', icon='delete', on_click=lambda: confirm('¿Borrar la sesión guardada de este ambiente?', clear)).props('outline dense no-caps color=negative').mark('env-session-clear')

            with ui.column().classes('w-full gap-1 pt-1').bind_visibility_from(session_mode, 'value', backward=lambda v: v == 'live'):
                live_port = ui.number('Puerto', value=current['live_port'], min=1024, max=65535) \
                    .props('outlined dense').classes('w-32').mark('env-live-port')
                ui.label('Deja un Chromium propio de este ambiente abierto y iniciado (perfil separado del tuyo, persiste en disco entre sesiones) — '
                         'los Casos UI se conectan a él en vivo y comparten su sesión, sin tocar tus otras pestañas.').classes('text-xs text-gray-500')

                live_label = ui.label().classes('text-sm').mark('env-live-status')

                async def check_live():
                    show(live_label, await in_background('execution.live_browser.status', live_payload()),
                         'Conectado en el puerto {port}.', 'No hay navegador en vivo abierto en el puerto {port}.')

                async def open_live():
                    if not id:
                        raise ValueError('Guarda el ambiente primero para poder abrir un navegador en vivo.')
                    ui.notify('Se abrirá un Chromium aparte: inicia sesión ahí (incluida la verificación en dos pasos si la pide) y déjalo abierto.', type='info', multi_line=True)
                    await in_background('execution.live_browser.open',
                                        {'environment_id': id, 'url': sign_in_address(), **live_payload()})
                    ui.notify('Navegador en vivo listo', type='positive')
                    await check_live()

                async def close_live():
                    await in_background('execution.live_browser.close', live_payload())
                    ui.notify('Navegador en vivo cerrado', type='positive')
                    await check_live()
                with ui.row().classes('gap-2'):
                    ui.button('Abrir navegador para esta sesión', icon='open_in_browser', on_click=guard(open_live)).props('outline dense no-caps').mark('env-live-open')
                    ui.button('Cerrar navegador', icon='close', on_click=guard(close_live)).props('outline dense no-caps color=negative').mark('env-live-close')

            with ui.column().classes('w-full gap-1 pt-1').bind_visibility_from(session_mode, 'value', backward=lambda v: v == 'mcp'):
                mcp_port = ui.number('Puerto', value=current['bridge_port'], min=1024, max=65535) \
                    .props('outlined dense').classes('w-32').mark('env-mcp-port')
                mcp_profile = ui.input('Perfil de Chrome (opcional)', value=current['bridge_profile']) \
                    .props('outlined dense').classes('w-56').mark('env-mcp-profile') \
                    .tooltip('Solo si tienes más de un perfil con la extensión instalada — p. ej. "Profile 1". Vacío usa el último perfil que la usó.')
                ui.label('Se conecta a una pestaña ya abierta en tu Chrome/Edge de siempre (con tu sesión ya puesta), en vez de que Playwright abra su '
                         'propio navegador — así un sitio con detección de bots (Google y otros) no lo marca como automatizado. Hace falta: Node.js '
                         'instalado en esta máquina y, una vez, instalar la extensión «Playwright Extension» en Chrome/Edge desde su tienda de '
                         'extensiones.').classes('text-xs text-gray-500')

                mcp_label = ui.label().classes('text-sm').mark('env-mcp-status')

                async def check_mcp():
                    show(mcp_label, await in_background('execution.chrome_bridge.status', mcp_payload()),
                         'Puente MCP abierto en el puerto {port}.', 'No hay un puente MCP abierto en el puerto {port}.')

                async def open_mcp():
                    ui.notify('Se abrirá un puente aparte (Node.js) — después, aprueba la conexión desde la extensión «Playwright Extension» en tu '
                              'navegador si te lo pide.', type='info', multi_line=True)
                    await in_background('execution.chrome_bridge.open', {**mcp_payload(), 'profile': mcp_profile.value or ''})
                    ui.notify('Puente MCP listo', type='positive')
                    await check_mcp()

                async def close_mcp():
                    await in_background('execution.chrome_bridge.close', mcp_payload())
                    ui.notify('Puente MCP cerrado', type='positive')
                    await check_mcp()
                with ui.row().classes('gap-2'):
                    ui.button('Abrir puente', icon='extension', on_click=guard(open_mcp)).props('outline dense no-caps').mark('env-mcp-open')
                    ui.button('Cerrar puente', icon='close', on_click=guard(close_mcp)).props('outline dense no-caps color=negative').mark('env-mcp-close')

            async def check_chosen():
                """Asks this machine only for the way that is chosen (each answer may take a second)."""
                if session_mode.value == 'live':
                    await check_live()
                elif session_mode.value == 'mcp':
                    await check_mcp()
            for field in (session_mode, live_port, mcp_port):
                field.on_value_change(guard(check_chosen))
            ui.timer(0, guard(check_chosen), once=True)

            ui.separator().classes('my-2')
            with ui.row().classes('gap-2'):
                ui.button('Guardar ambiente', icon='save', on_click=guard(save)).props('color=primary').mark('env-save')
                ui.button('Cancelar', on_click=lambda: ui.navigate.to(LIST_ROUTE)).props('flat')


def register() -> None:
    protected_page(LIST_ROUTE)(environments_list)
    protected_page(EDIT_ROUTE)(environment_edit)
