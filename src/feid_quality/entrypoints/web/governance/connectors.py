"""Integraciones (CR-20): the issue trackers of the installation (Azure DevOps, Jira) — how to reach them, the *name* of
their secret and what may leave towards them — and the connections of the active project: which one receives its
defects, which tickets may receive its evidence, and changing a ticket by hand. It talks only to capabilities, through
the web session."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, confirm, empty_state, guard
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

ROUTE = '/integrations'
PROVIDERS = {'azure_devops': 'Azure DevOps', 'jira': 'Jira (Cloud)'}
FIELDS = {'azure_devops': (('organization', 'Organización', 'feid-lwt'),),
          'jira': (('site_url', 'Sitio', 'https://empresa.atlassian.net'), ('email', 'Email de la cuenta', ''))}
TARGET_LABELS = {'azure_devops': 'Proyecto de Azure DevOps', 'jira': 'Clave del proyecto de Jira'}
TICKET_LABELS = {'azure_devops': 'Número del work item', 'jira': 'Ticket (p. ej. PROJ-123)'}


def _connector(name: str, payload: dict | None = None) -> dict:
    return session.invoke(f'governance.connectors.{name}', payload)


async def _outside(capability: str, payload: dict, project_id: str | None = None) -> dict:
    """What talks to a tracker runs out of the event loop, as the person on this browser."""
    return await run.io_bound(session.in_background(capability, payload, project_id=project_id))


def _tell(out: dict) -> None:
    ui.notify(out['message'], type='positive' if out['ok'] else 'negative', multi_line=True)


class _Integrations:
    def __init__(self, project_id: str | None) -> None:
        self.project_id = project_id
        ui.label('Los gestores (Azure DevOps, Jira) son de la instalación: cómo llegar a ellos y el nombre de su secreto, '
                 'nunca su valor. Cada proyecto elige a cuáles se conecta y cuál recibe sus defectos.') \
            .classes('text-sm text-gray-500')
        self.stage = ui.element('div')   # what opens before the lists are redrawn lives here
        self.view = ui.refreshable(self._draw)
        self.view()

    def _draw(self) -> None:
        self.connectors = _connector('list', {})['connectors']
        self._installation()
        ui.separator().classes('my-4')
        self._project()

    # ------------------------------------------------------------------ the installation's

    def _installation(self) -> None:
        with ui.row().classes('w-full items-center'):
            ui.label('Gestores de la instalación').classes('text-lg font-semibold grow')
            ui.button('Nuevo gestor', icon='add', on_click=lambda: self._connector_dialog(None)) \
                .props('color=primary no-caps').mark('connectors-new')
        if not self.connectors:
            empty_state('No hay gestores. Agrega tu Azure DevOps o tu Jira para entregarles defectos y evidencia.')
        for connector in self.connectors:
            self._connector_card(connector)

    def _connector_card(self, c: dict) -> None:
        with ui.card().classes('w-full').props('flat bordered').mark('connector-card'):
            with ui.row().classes('w-full items-center gap-2 sm:flex-nowrap'):
                ui.icon('hub', color='primary')
                with ui.column().classes('gap-0 grow min-w-0'):
                    ui.label(c['name']).classes('font-medium break-all')
                    where = c['settings'].get('organization') or c['settings'].get('site_url') or ''
                    ui.label(f'{c["provider_label"]} · {where}' + (f' · {c["endpoint"]}' if c['endpoint'] else '')
                             + f' · secreto «{c["secret_ref"]}»').classes('text-xs text-gray-500 break-all')
                    if c['used_by']:
                        ui.label('Lo usan: ' + ', '.join(u['project'] + (f' ({u["target"]})' if u['target'] else '')
                                                         for u in c['used_by'])) \
                            .classes('text-xs text-gray-500 break-words')
                if not c['allowed']:
                    badge('Sin autorizar', 'negative', classes='text-xs')
                badge('Secreto disponible' if c['secret_present'] else 'Falta el secreto',
                      'positive' if c['secret_present'] else 'warning', classes='text-xs')
                badge('Deja salir la evidencia' if c['allow_evidence'] else 'Sin evidencia', 'neutral', classes='text-xs')

                async def test():
                    _tell(await _outside('governance.connectors.test', {'connector_id': c['id']}))
                ui.button('Probar', icon='bolt', on_click=guard(test)).props('flat dense no-caps').mark('connector-test')
                ui.button(icon='edit', on_click=lambda: self._connector_dialog(c)).props('flat round dense') \
                    .tooltip('Editar').mark('connector-edit')
                ui.button(icon='delete', on_click=lambda: self._delete_connector(c)) \
                    .props('flat round dense color=negative').tooltip('Eliminar')

    def _delete_connector(self, c: dict) -> None:
        def accept():
            _connector('delete', {'connector_id': c['id']})
            ui.notify(f'«{c["name"]}» eliminado', type='positive')
            self.view.refresh()
        used = ', '.join(sorted({u['project'] for u in c['used_by']}))
        with self.stage:
            confirm(f'Se elimina «{c["name"]}».' + (f' Se desconectan de él: {used}.' if used else ''), accept)

    def _connector_dialog(self, current: dict | None) -> None:
        known = current or {}
        settings = dict(known.get('settings') or {})
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[520px] max-w-full'):
            ui.label('Editar gestor' if current else 'Nuevo gestor').classes('text-lg font-semibold')
            provider = ui.select(PROVIDERS, value=known.get('provider', 'azure_devops'), label='Gestor') \
                .props('outlined dense').classes('w-full').mark('connector-provider')
            provider.set_enabled(current is None)
            name = ui.input('Nombre', value=known.get('name', '')).props('outlined dense maxlength=250').classes('w-full') \
                .mark('connector-name')

            @ui.refreshable
            def provider_fields():
                for key, label, placeholder in FIELDS[provider.value]:
                    ui.input(label, value=settings.get(key, ''), placeholder=placeholder).props('outlined dense') \
                        .classes('w-full').mark(f'connector-{key}') \
                        .on_value_change(lambda e, k=key: settings.__setitem__(k, e.value))
            provider.on_value_change(lambda _: provider_fields.refresh())
            provider_fields()
            endpoint = ui.input('URL base (opcional)', value=known.get('endpoint') or '',
                                placeholder='Solo para Azure DevOps Server u otra URL') \
                .props('outlined dense maxlength=500').classes('w-full')
            ui.label('Secreto (token API de Jira o PAT de Azure DevOps)').classes('text-sm font-medium mt-2')
            ui.label('Se guarda en el almacén de credenciales del sistema; aquí solo queda su nombre.') \
                .classes('text-xs text-gray-500')
            names = session.invoke('governance.secrets.list')['names']
            if known.get('secret_ref') and known['secret_ref'] not in names:   # it may come from an environment variable
                names = [known['secret_ref'], *names]
            with ui.row().classes('w-full gap-2 items-start sm:flex-nowrap'):
                secret = ui.select(names, value=known.get('secret_ref'), label='Nombre del secreto', with_input=True,
                                   new_value_mode='add-unique').props('outlined dense').classes('grow min-w-0') \
                    .mark('connector-secret')
                value = ui.input('Valor (para guardarlo ahora)', password=True, password_toggle_button=True) \
                    .props('outlined dense autocomplete=new-password').classes('grow').mark('connector-secret-value')
            allowed = ui.checkbox('La instalación autoriza este gestor', value=known.get('allowed', True)) \
                .mark('connector-allowed')
            evidence = ui.checkbox('La instalación deja salir la evidencia hacia él (cuerpos de petición y respuesta)',
                                   value=known.get('allow_evidence', False)).mark('connector-evidence')

            def save():
                if not secret.value:
                    raise ValueError('Indica el nombre del secreto')
                payload = {'name': name.value or '', 'secret_ref': secret.value, 'endpoint': endpoint.value or None,
                           'settings': {k: settings.get(k) or '' for k, _, _ in FIELDS[provider.value]},
                           'allowed': bool(allowed.value), 'allow_evidence': bool(evidence.value),
                           'secret_value': value.value or None}
                if current:
                    _connector('update', {'connector_id': current['id'], **payload})
                else:
                    _connector('create', {'provider': provider.value, **payload})
                dialog.close()
                ui.notify('Gestor guardado', type='positive')
                self.view.refresh()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary').mark('connector-save')
        dialog.on('hide', dialog.delete)
        dialog.open()

    # ------------------------------------------------------------------ the project's

    def _project(self) -> None:
        with ui.row().classes('w-full items-center'):
            ui.label('Conexiones de este proyecto').classes('text-lg font-semibold grow')
            if self.project_id and self.connectors:
                ui.button('Conectar', icon='add_link', on_click=lambda: self._connection_dialog(None)) \
                    .props('color=primary no-caps').mark('connections-new')
        if not self.project_id:
            ui.label('Elige un proyecto activo para decir a qué gestores se conecta.').classes('text-sm text-gray-500')
            return
        self.connections = session.invoke('governance.connections.list', project_id=self.project_id)['connections']
        if not any(c['receives_defects'] for c in self.connections):
            ui.label('Hoy no entrega sus defectos a ningún gestor.').classes('text-sm text-gray-500')
        for connection in self.connections:
            self._connection_card(connection)

    def _connection_card(self, c: dict) -> None:
        with ui.card().classes('w-full').props('flat bordered').mark('connection-card'):
            with ui.row().classes('w-full items-center gap-2 sm:flex-nowrap'):
                ui.icon('link', color='primary')
                with ui.column().classes('gap-0 grow min-w-0'):
                    ui.label(c['connector_name'] + (f' · {c["target"]}' if c['target'] else '')) \
                        .classes('font-medium break-all')
                    ui.label(f'{c["provider_label"]} · {c["work_item_type"]} · {"con" if c["evidence"] else "sin"} evidencia '
                             f'· {c["reason"]}').classes('text-xs text-gray-500 break-words')
                if c['receives_defects']:
                    badge('Recibe los defectos', 'positive', classes='text-xs')

                async def test():
                    _tell(await _outside('governance.connections.test', {'connection_id': c['id']}, self.project_id))
                ui.button('Probar', icon='bolt', on_click=guard(test)).props('flat dense no-caps').mark('connection-test')
                ui.button('Asignar/Estado', icon='assignment_ind', on_click=lambda: self._ticket_dialog(c)) \
                    .props('flat dense no-caps').mark('connection-ticket')
                ui.button(icon='edit', on_click=lambda: self._connection_dialog(c)).props('flat round dense') \
                    .tooltip('Editar').mark('connection-edit')
                ui.button(icon='delete', on_click=lambda: self._delete_connection(c)) \
                    .props('flat round dense color=negative').tooltip('Desconectar')

    def _delete_connection(self, c: dict) -> None:
        def accept():
            session.invoke('governance.connections.delete', {'connection_id': c['id']}, project_id=self.project_id)
            ui.notify('El proyecto ya no está conectado', type='positive')
            self.view.refresh()
        with self.stage:
            confirm(f'¿Desconectar este proyecto de «{c["connector_name"]}»?'
                    + (' Sus defectos se quedan sin destino.' if c['receives_defects'] else ''), accept, 'Desconectar')

    def _connection_dialog(self, current: dict | None) -> None:
        by_id = {c['id']: c for c in self.connectors}
        known = current or {}
        state = {'target': known.get('target', ''), 'work_item_type': known.get('work_item_type', 'Bug'),
                 'receives_defects': known.get('receives_defects', not any(c['receives_defects'] for c in self.connections)),
                 'allow_evidence': known.get('allow_evidence', True)}
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-[520px] max-w-full'):
            ui.label('Editar conexión' if current else 'Conectar este proyecto').classes('text-lg font-semibold')
            connector = ui.select({i: c['name'] for i, c in by_id.items()},
                                  value=known.get('connector_id') or self.connectors[0]['id'], label='Gestor') \
                .props('outlined dense').classes('w-full').mark('connection-connector')
            connector.set_enabled(current is None)

            @ui.refreshable
            def fields():
                chosen = by_id[connector.value]
                ui.input(TARGET_LABELS.get(chosen['provider'], 'Proyecto'), value=state['target']) \
                    .props('outlined dense maxlength=250').classes('w-full').mark('connection-target') \
                    .on_value_change(lambda e: state.__setitem__('target', e.value))
                ui.checkbox('Los defectos de este proyecto van aquí', value=state['receives_defects']) \
                    .on_value_change(lambda e: state.__setitem__('receives_defects', e.value)).mark('connection-defects')
                ui.input('Tipo de work item de los defectos', value=state['work_item_type']) \
                    .props('outlined dense maxlength=64').classes('w-60 max-w-full') \
                    .on_value_change(lambda e: state.__setitem__('work_item_type', e.value))
                box = ui.checkbox('Este proyecto deja salir la evidencia', value=state['allow_evidence']) \
                    .on_value_change(lambda e: state.__setitem__('allow_evidence', e.value)).mark('connection-evidence')
                if not chosen['allow_evidence']:
                    box.set_enabled(False)
                    ui.label('La instalación no deja salir la evidencia hacia este gestor; el proyecto solo puede '
                             'restringir.').classes('text-xs text-amber-700')
            connector.on_value_change(lambda _: fields.refresh())
            fields()

            def save():
                session.invoke('governance.connections.save', {
                    'connection_id': known.get('id'), 'connector_id': connector.value, 'target': state['target'] or '',
                    'work_item_type': state['work_item_type'] or 'Bug', 'receives_defects': bool(state['receives_defects']),
                    'allow_evidence': bool(state['allow_evidence'])}, project_id=self.project_id)
                dialog.close()
                ui.notify('Conexión guardada', type='positive')
                self.view.refresh()
            with ui.row().classes('w-full justify-end gap-2'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary').mark('connection-save')
        dialog.on('hide', dialog.delete)
        dialog.open()

    # ------------------------------------------------------------------ a ticket, by hand

    def _ticket_dialog(self, c: dict) -> None:
        with self.stage, ui.dialog() as dialog, ui.card().classes('w-96 max-w-full gap-3'):
            ui.label('Asignar / cambiar estado').classes('text-lg font-semibold')
            ui.label(c['connector_name'] + (f' · {c["target"]}' if c['target'] else '')).classes('text-sm text-gray-500')
            with ui.row().classes('w-full items-center gap-2 no-wrap'):
                ticket = ui.input(TICKET_LABELS.get(c['provider'], 'Ticket')).props('outlined dense maxlength=64') \
                    .classes('grow').mark('ticket-id')
                ui.button('Leer', on_click=guard(lambda: read())).props('outline dense no-caps').mark('ticket-read')
            now = ui.label('').classes('text-sm text-gray-600 break-words')
            assign_to = ui.input('Asignar a (email)').props('outlined dense maxlength=255').classes('w-full') \
                .mark('ticket-assign')
            state = ui.select([], label='Nuevo estado', with_input=True, new_value_mode='add-unique', clearable=True) \
                .props('outlined dense').classes('w-full').mark('ticket-state')

            def ref() -> dict:
                if not (ticket.value or '').strip():
                    raise ValueError('Indica el ticket o work item')
                return {'connection_id': c['id'], 'ticket': ticket.value.strip()}

            async def read():
                found = await _outside('governance.tickets.get', ref(), self.project_id)
                now.set_text(f'{found["title"]} · {found["state"]} · '
                             + (f'asignado a {found["assigned_to"]}' if found['assigned_to'] else 'sin asignar'))
                state.set_options(found['states'], value=None)

            async def save():
                out = await _outside('governance.tickets.update', {
                    **ref(), 'assign_to': assign_to.value or None, 'state': state.value or None}, self.project_id)
                dialog.close()
                done = ([f'asignado a {out["assigned_to"]}'] if out['assigned_to'] else []) + \
                    ([f'en «{out["state"]}»'] if out['state'] else [])
                ui.notify('Ticket ' + ' y '.join(done), type='positive')
            with ui.row().classes('gap-2 justify-end w-full'):
                ui.button('Cancelar', on_click=dialog.close).props('flat')
                ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary').mark('ticket-save')
        dialog.on('hide', dialog.delete)
        dialog.open()


def integrations() -> None:
    with frame('Integraciones', ROUTE, doc_style=True):
        _Integrations(session.active_project_id())


def register() -> None:
    protected_page(ROUTE)(integrations)
