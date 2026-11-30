"""Modelos de IA (CR-25): the models the installation can talk to, local or in the cloud, and which one is in use. It talks
only to capabilities, through the web session; a key is written here and never shown."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, empty_state, guard
from feid_quality.entrypoints.web.shared import team_config
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

LIST_ROUTE, EDIT_ROUTE = '/models', '/models/edit'
DEFAULT_PROVIDER = 'ollama'
COLUMNS = [{'name': 'name', 'label': 'Nombre', 'field': 'name', 'align': 'left', 'sortable': True},
           {'name': 'provider', 'label': 'Proveedor', 'field': 'provider', 'align': 'left', 'sortable': True},
           {'name': 'model', 'label': 'Modelo', 'field': 'model', 'align': 'left', 'sortable': True},
           {'name': 'scope', 'label': 'Alcance', 'field': 'scope', 'align': 'center'},
           {'name': 'state', 'label': 'Estado', 'field': 'state', 'align': 'left'},
           {'name': 'actions', 'label': '', 'field': 'id', 'align': 'right'}]
SCOPE_CELL = r'''
    <q-td :props="props"><q-badge :color="props.value === 'Local' ? 'teal' : 'orange'">{{ props.value }}</q-badge></q-td>'''
STATE_CELL = r'''
    <q-td :props="props" style="white-space:normal">
        <q-badge v-if="props.row.active" color="positive">En uso</q-badge>
        <span v-if="props.row.problem" class="text-orange-9 text-caption q-ml-sm">{{ props.row.problem }}</span>
    </q-td>'''
ACTIONS_CELL = r'''
    <q-td :props="props" class="text-right" @click.stop>
        <q-btn v-if="!props.row.active" flat dense round icon="bolt" color="primary" @click="$parent.$emit('use', props.row.id)">
            <q-tooltip>Usar este modelo</q-tooltip></q-btn>
        <q-btn flat dense round icon="edit" color="grey-8" @click="$parent.$emit('edit', props.row.id)"><q-tooltip>Editar</q-tooltip></q-btn>
        <q-btn flat dense round icon="delete" color="negative" @click="$parent.$emit('remove', props.row.id)">
            <q-tooltip>Eliminar</q-tooltip></q-btn>
    </q-td>'''


def _invoke(name: str, payload: dict | None = None) -> dict:
    return session.invoke(f'governance.models.{name}', payload)


class _Models:
    def __init__(self) -> None:
        self.stage = ui.element('div')   # what opens before the list is redrawn lives here
        self.view = ui.refreshable(self._draw)
        self.view()

    def _draw(self) -> None:
        self.models = {m['id']: m for m in _invoke('list')['models']}
        if not self.models:
            empty_state('No hay modelos registrados todavía.')
            return
        table = ui.table(columns=COLUMNS, row_key='id', pagination=15, rows=[
            {'id': m['id'], 'name': m['name'], 'provider': m['provider_label'], 'model': m['model'],
             'scope': 'Local' if m['is_local'] else 'Nube', 'active': m['active'], 'problem': m['problem']}
            for m in self.models.values()]).classes('w-full').props('flat bordered').mark('models-table')
        for cell, template in (('scope', SCOPE_CELL), ('state', STATE_CELL), ('actions', ACTIONS_CELL)):
            table.add_slot(f'body-cell-{cell}', template)
        table.on('use', lambda e: guard(lambda: self._use(e.args))())
        table.on('edit', lambda e: ui.navigate.to(f'{EDIT_ROUTE}?id={e.args}'))
        table.on('remove', lambda e: self._remove(e.args))
        ui.label('El modelo «en uso» es el que consultan los asistentes de la aplicación.').classes('text-xs text-gray-500')

    def _use(self, model_id: str) -> None:
        state = _invoke('activate', {'model_id': model_id})
        name = self.models[model_id]['name']
        with self.stage:
            if state['ready']:
                ui.notify(f'«{name}» es ahora el modelo en uso', type='positive')
            else:
                ui.notify(f'«{name}» es ahora el modelo en uso, pero todavía no puede contestar. {state["problem"]}', type='warning',
                          multi_line=True)
        self.view.refresh()

    def _remove(self, model_id: str) -> None:
        name = self.models[model_id]['name']

        def accept() -> None:
            _invoke('delete', {'model_id': model_id})
            with self.stage:
                ui.notify(f'«{name}» eliminado', type='positive')
            self.view.refresh()
        with self.stage:
            confirm(f'¿Eliminar el modelo «{name}» y su clave guardada?', accept)


class _Editor:
    def __init__(self, current: dict | None) -> None:
        self.current = current
        options = _invoke('options')
        self.providers = options['providers']
        values = current or {'provider': DEFAULT_PROVIDER, 'name': '', 'timeout': 120, 'allow_cloud': False, 'secret_ref': '',
                             'endpoint': self.providers[DEFAULT_PROVIDER]['base_url'],
                             **{k: self.providers[DEFAULT_PROVIDER][k] for k in ('protocol', 'model', 'auth')}}
        provider = values['provider'] if values['provider'] in self.providers else 'custom'

        def text(label: str, value: str, **more) -> ui.input:
            return ui.input(label, value=value, **more).props('outlined dense').classes('w-full')

        def choice(label: str, choices: dict, value: str) -> ui.select:
            return ui.select(choices, value=value, label=label).props('outlined dense').classes('w-full')
        with ui.card().classes('w-full'):
            ui.label(current['name'] if current else 'Nuevo modelo').classes('text-xl font-semibold')
            ui.label('Las suscripciones de chat (Claude Max, ChatGPT Plus) no incluyen clave de API; hace falta una clave de API '
                     'o un modelo local.').classes('text-xs text-gray-500')
            ui.separator().classes('my-2')
            self.name = text('Nombre', values['name'], placeholder='P. ej. «Foundry — GPT-6-Astra»')
            self.provider = choice('Proveedor', {k: v['label'] for k, v in self.providers.items()}, provider)
            self.protocol = choice('Protocolo', options['protocols'], values['protocol'])
            self.endpoint = text('URL base', values['endpoint'])
            self.model = text('Modelo (o nombre del despliegue)', values['model'])
            self.auth = choice('Autenticación', options['auth_styles'], values['auth'])
            with ui.column().classes('w-full gap-2').bind_visibility_from(self.auth, 'value', lambda v: v != 'none'):
                kept = bool(current and current['secret_present'])
                self.key = text('Clave de API', '', password=True, password_toggle_button=True,
                                placeholder='(vacía = conservar la guardada)' if kept else '')
                self.secret_ref = text('Nombre de su secreto o variable de entorno (opcional)', values['secret_ref'],
                                       placeholder='Vacío: uno propio de este modelo')
            self.cloud = ui.switch('Permitir enviar datos fuera de esta máquina', value=values['allow_cloud'])
            self.timeout = ui.number('Tiempo de espera (s)', value=values['timeout'], min=5, max=600, step=10) \
                .props('outlined dense').classes('w-40')
            self.provider.on_value_change(lambda e: self._preset(e.value))
            ui.separator().classes('my-2')
            with ui.row().classes('gap-2'):
                ui.button('Guardar modelo', icon='save', on_click=guard(self._save)).props('color=primary no-caps').mark('model-save')
                ui.button('Probar conexión', icon='bolt', on_click=guard(self._probe)).props('outline no-caps').mark('model-test')
                ui.button('Cancelar', on_click=lambda: ui.navigate.to(LIST_ROUTE)).props('flat no-caps')

    def _preset(self, provider: str) -> None:
        chosen = self.providers[provider]
        self.protocol.set_value(chosen['protocol'])
        self.auth.set_value(chosen['auth'])
        if chosen['base_url']:
            self.endpoint.set_value(chosen['base_url'])
        self.model.set_value(chosen['model'])

    def _payload(self) -> dict:
        if self.timeout.value is None:
            raise ValueError('Indica el tiempo de espera')
        return {'model_id': self.current['id'] if self.current else None, 'name': (self.name.value or '').strip(),
                'provider': self.provider.value, 'endpoint': (self.endpoint.value or '').strip(), 'protocol': self.protocol.value,
                'model': (self.model.value or '').strip(), 'auth': self.auth.value, 'allow_cloud': self.cloud.value,
                'timeout': self.timeout.value, 'secret_ref': (self.secret_ref.value or '').strip() or None,
                'secret_value': (self.key.value or '').strip() or None}

    def _save(self) -> None:
        _invoke('save', self._payload())
        session.notify_next('Modelo guardado', type='positive')
        ui.navigate.to(LIST_ROUTE)

    async def _probe(self) -> None:
        payload = self._payload()
        out = await run.io_bound(session.in_background('governance.models.test', {**payload, 'name': payload['name'] or 'Prueba'}))
        ui.notify(f'Conexión correcta · {out["summary"]}', type='positive')


def models_list() -> None:
    with frame('Modelos de IA', LIST_ROUTE):
        ui.label('Registra aquí cada modelo al que te puedas conectar (local o en la nube) y elige cuál usar, aquí o desde el '
                 'asistente del Banco de trabajo, sin volver a escribir URL ni clave.').classes('text-sm text-gray-500')
        ui.button('Nuevo modelo', icon='add', on_click=lambda: ui.navigate.to(EDIT_ROUTE)).props('color=primary no-caps')
        _Models()
        team_config.card()


def model_edit(id: str = '') -> None:
    with frame('Modelo' if id else 'Nuevo modelo', LIST_ROUTE):
        ui.link('← Volver a Modelos', LIST_ROUTE).classes('text-sm')
        try:
            current = _invoke('get', {'model_id': id})['model'] if id else None
        except ValueError:
            ui.label('Este modelo ya no existe.').classes('text-amber-700')
            return
        _Editor(current)


def register() -> None:
    protected_page(LIST_ROUTE)(models_list)
    protected_page(EDIT_ROUTE)(model_edit)
