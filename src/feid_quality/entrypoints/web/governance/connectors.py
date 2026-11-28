"""Integrations (E6.4b): the issue trackers of the installation (Azure DevOps, Jira) as connectors — how to reach
them and the *name* of their secret, whether they may receive a defect's evidence — and where the active project's
defects go. Talks only to capabilities (R4); storing a secret's value is the host's (the system credential store)."""
from __future__ import annotations

import dataclasses
from typing import Callable, ContextManager, Protocol

from nicegui import run, ui

from feid_quality.entrypoints.web.design_system.components import badge, confirm, empty_state, guard

ROUTE = '/integrations'
PROVIDERS = {'azure_devops': 'Azure DevOps', 'jira': 'Jira (Cloud)'}
FIELDS = {'azure_devops': (('organization', 'Organización', 'feid-lwt'),),
          'jira': (('site_url', 'Sitio', 'https://empresa.atlassian.net'), ('email', 'Email de la cuenta', ''))}
TARGET_LABELS = {'azure_devops': 'Proyecto de Azure DevOps', 'jira': 'Clave del proyecto de Jira'}


class ConnectorsHost(Protocol):
    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict: ...

    def active_project_id(self) -> str | None: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def secret_names(self) -> list[str]: ...

    def set_secret(self, name: str, value: str) -> None:
        """Stores a secret's value in the system credential store (never in the database)."""

    def run_blocking(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> Callable:
        """A capability that talks to an external service, to run outside the event loop (as the current person)."""


@dataclasses.dataclass
class _Holder:
    host: ConnectorsHost | None = None


_holder = _Holder()


def set_host(value: ConnectorsHost) -> None:
    _holder.host = value


def host() -> ConnectorsHost:
    if _holder.host is None:
        raise RuntimeError('La pantalla de integraciones no tiene anfitrión')
    return _holder.host


def _invoke(capability, payload=None, project_id=None):
    return host().invoke(capability, payload, project_id=project_id)


def integrations_page():
    with host().frame('Integraciones', ROUTE, doc_style=True):
        ui.label('Los gestores de defectos (Azure DevOps, Jira) son de la instalación: cómo llegar a ellos y el nombre '
                 'de su secreto, nunca su valor. Cada proyecto elige a cuál entrega sus defectos.') \
            .classes('text-sm text-gray-500')

        @ui.refreshable
        def view():
            connectors = _invoke('governance.connectors.list', {})['connectors']
            with ui.row().classes('w-full items-center'):
                ui.label('Gestores de defectos').classes('text-lg font-semibold grow')
                ui.button('Nuevo gestor', icon='add', on_click=lambda: _connector_dialog(None, view.refresh)) \
                    .props('color=primary no-caps').mark('connectors-new')
            if not connectors:
                empty_state('No hay gestores. Agrega tu Azure DevOps o tu Jira para entregarles defectos.')
            for c in connectors:
                with ui.card().classes('w-full').props('flat bordered').mark('connector-card'):
                    with ui.row().classes('w-full items-center gap-2 no-wrap'):
                        ui.icon('hub', color='primary')
                        with ui.column().classes('gap-0 grow'):
                            ui.label(c['name']).classes('font-medium')
                            where = c['settings'].get('organization') or c['settings'].get('site_url') or ''
                            ui.label(f'{c["provider_label"]} · {where}' + (f' · {c["endpoint"]}' if c['endpoint'] else '')
                                     + f' · secreto «{c["secret_ref"]}»').classes('text-xs text-gray-500')
                        badge('Secreto disponible' if c['secret_present'] else 'Falta el secreto',
                              'positive' if c['secret_present'] else 'warning', classes='text-xs')
                        badge('Deja salir la evidencia' if c['allow_evidence'] else 'Sin evidencia',
                              'neutral', classes='text-xs')

                        async def test(c=c):
                            out = await run.io_bound(host().run_blocking('governance.connectors.test',
                                                                         {'connector_id': c['id']}))
                            ui.notify(out['message'], type='positive' if out['ok'] else 'negative', multi_line=True)
                        ui.button('Probar', icon='bolt', on_click=guard(test)).props('flat dense no-caps') \
                            .mark('connector-test')
                        ui.button(icon='edit', on_click=lambda _, c=c: _connector_dialog(c, view.refresh)) \
                            .props('flat round dense').mark('connector-edit')

                        def remove(c=c):
                            _invoke('governance.connectors.delete', {'connector_id': c['id']})
                            ui.notify(f'«{c["name"]}» eliminado', type='positive')
                            view.refresh()
                        ui.button(icon='delete', on_click=lambda _, c=c, r=remove: confirm(
                            f'Se elimina «{c["name"]}». Los proyectos que le entregaban defectos se quedan sin destino.',
                            guard(r))).props('flat round dense color=negative')
            ui.separator().classes('my-4')
            _destination(connectors)
        view()


def _connector_dialog(current, on_saved):
    provider_value = (current or {}).get('provider', 'azure_devops')
    with ui.dialog() as dialog, ui.card().classes('w-[520px] max-w-full'):
        ui.label('Editar gestor' if current else 'Nuevo gestor de defectos').classes('text-lg font-semibold')
        provider = ui.select(PROVIDERS, value=provider_value, label='Gestor').props('outlined dense').classes('w-full') \
            .mark('connector-provider')
        if current:
            provider.set_enabled(False)
        name = ui.input('Nombre', value=(current or {}).get('name', '')).props('outlined dense').classes('w-full') \
            .mark('connector-name')
        settings = dict((current or {}).get('settings') or {})

        @ui.refreshable
        def provider_fields():
            for key, label, placeholder in FIELDS[provider.value]:
                ui.input(label, value=settings.get(key, ''), placeholder=placeholder).props('outlined dense') \
                    .classes('w-full').mark(f'connector-{key}') \
                    .on_value_change(lambda e, k=key: settings.__setitem__(k, e.value))
        provider.on_value_change(lambda _: provider_fields.refresh())
        provider_fields()
        endpoint = ui.input('URL base (opcional)', value=(current or {}).get('endpoint') or '',
                            placeholder='Solo para Azure DevOps Server u otra URL').props('outlined dense').classes('w-full')
        ui.label('Secreto (token API de Jira o PAT de Azure DevOps)').classes('text-sm font-medium mt-2')
        ui.label('Se guarda en el almacén de credenciales del sistema; aquí solo queda su nombre.') \
            .classes('text-xs text-gray-500')
        with ui.row().classes('w-full gap-2 no-wrap items-start'):
            secret = ui.select(host().secret_names(), value=(current or {}).get('secret_ref'), label='Nombre del secreto',
                               with_input=True, new_value_mode='add-unique').props('outlined dense').classes('grow') \
                .mark('connector-secret')
            value = ui.input('Valor (opcional: para guardarlo ahora)', password=True, password_toggle_button=True) \
                .props('outlined dense').classes('grow').mark('connector-secret-value')
        evidence = ui.checkbox('La instalación deja salir la evidencia hacia este gestor (cuerpos de petición y respuesta)',
                               value=(current or {}).get('allow_evidence', False)).mark('connector-evidence')

        def save():
            if not secret.value:
                raise ValueError('Indica el nombre del secreto')
            if value.value:
                host().set_secret(secret.value, value.value)
            payload = {'name': name.value or '', 'secret_ref': secret.value, 'endpoint': endpoint.value or None,
                       'settings': {k: settings.get(k, '') for k, _, _ in FIELDS[provider.value]},
                       'allow_evidence': bool(evidence.value)}
            if current:
                _invoke('governance.connectors.update', {'connector_id': current['id'], **payload})
            else:
                _invoke('governance.connectors.create', {'provider': provider.value, **payload})
            dialog.close()
            ui.notify('Gestor guardado', type='positive')
            on_saved()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Guardar', icon='save', on_click=guard(save)).props('color=primary').mark('connector-save')
    dialog.open()


def _destination(connectors):
    pid = host().active_project_id()
    ui.label('Destino de defectos de este proyecto').classes('text-lg font-semibold')
    if not pid:
        ui.label('Elige un proyecto activo para decir a dónde entrega sus defectos.').classes('text-sm text-gray-500')
        return
    current = _invoke('governance.defect_destination.get', {}, pid)['destination']
    state = {'connector_id': (current.get('connector') or {}).get('id'), 'target': current.get('target') or '',
             'work_item_type': current.get('work_item_type') or 'Bug',
             'allow_evidence': current['connector'] is None or current.get('allow_evidence', True)}
    by_id = {c['id']: c for c in connectors}
    with ui.card().classes('w-full').props('flat bordered'):
        if current['connector']:
            ui.label(f'Hoy: {current["connector"]["name"]} · {current["target"]} · {current["work_item_type"]} · '
                     f'{"con" if current["allow_evidence"] else "sin"} evidencia').classes('text-sm').mark('destination-now')
            ui.label(current['reason']).classes('text-xs text-gray-500')
        else:
            ui.label('Hoy no entrega sus defectos a ningún gestor.').classes('text-sm text-gray-500')
        connector = ui.select({None: 'Ninguno', **{c['id']: c['name'] for c in connectors}}, value=state['connector_id'],
                              label='Gestor').props('outlined dense').classes('w-full').mark('destination-connector')

        @ui.refreshable
        def target_fields():
            chosen = by_id.get(connector.value)
            if not chosen:
                return
            ui.input(TARGET_LABELS.get(chosen['provider'], 'Proyecto'), value=state['target']).props('outlined dense') \
                .classes('w-full').mark('destination-target').on_value_change(lambda e: state.__setitem__('target', e.value))
            ui.input('Tipo de work item', value=state['work_item_type']).props('outlined dense').classes('w-60') \
                .on_value_change(lambda e: state.__setitem__('work_item_type', e.value))
            box = ui.checkbox('Este proyecto deja salir la evidencia', value=state['allow_evidence']) \
                .on_value_change(lambda e: state.__setitem__('allow_evidence', e.value)).mark('destination-evidence')
            if not chosen['allow_evidence']:
                box.set_enabled(False)
                ui.label('La instalación no deja salir la evidencia hacia este gestor; el proyecto solo puede '
                         'restringir.').classes('text-xs text-amber-700')
        connector.on_value_change(lambda _: target_fields.refresh())
        target_fields()

        def save():
            out = _invoke('governance.defect_destination.set', {
                'connector_id': connector.value, 'target': state['target'] or '',
                'work_item_type': state['work_item_type'] or 'Bug', 'allow_evidence': bool(state['allow_evidence'])},
                pid)['destination']
            ui.notify(f'Los defectos van a {out["connector"]["name"]} · {out["target"]}' if out['connector']
                      else 'El proyecto ya no entrega sus defectos', type='positive')
            ui.navigate.reload()
        ui.button('Guardar destino', icon='save', on_click=guard(save)).props('color=primary no-caps') \
            .mark('destination-save')
