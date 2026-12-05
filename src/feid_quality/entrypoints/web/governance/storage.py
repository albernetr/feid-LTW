"""Base de datos (CR-26): where the installation keeps its data, bringing one database to the other, the team's folder
for evidence, the assistant's memory and the team's configuration. It talks only to capabilities, through the web session."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, guard, local_time
from feid_quality.entrypoints.web.shared import package_outcome, team_config
from feid_quality.entrypoints.web.shell.frame import frame, protected_page

ROUTE = '/storage'
PHRASE = 'CONFIRMAR'
SQLITE, AZURE_SQL = 'sqlite', 'azure_sql'
LABELS = {SQLITE: 'SQLite (local)', AZURE_SQL: 'Azure SQL'}
SOURCES = {SQLITE: 'SQLite → Azure SQL', AZURE_SQL: 'Azure SQL → SQLite'}
STRATEGIES = {'merge': 'Fusionar (deja como está lo que ya existe)', 'replace': 'Reemplazar lo que ya existe'}
RESTART = 'Cierra la aplicación y vuelve a abrirla (scripts\\run.bat o python run.py) para que tome efecto.'


async def _call(capability: str, payload: dict | None = None) -> dict:
    """Away from the page: it waits for a server."""
    return await run.io_bound(session.in_background(capability, payload or {}))


def _title(text: str, hint: str = '') -> None:
    ui.label(text).classes('text-lg font-semibold')
    if hint:
        ui.label(hint).classes('text-sm text-gray-500')


class _Database:
    """Which one is in use, the connection to Azure SQL and bringing data from one to the other."""

    def __init__(self) -> None:
        self.stage = ui.element('div')   # what opens before the page is drawn again lives here
        self.view = ui.refreshable(self._draw)
        self.view()

    def _draw(self) -> None:
        self.state = session.invoke('governance.storage.get')
        for card in (self._active, self._connection, self._sync):
            with ui.card().classes('w-full'):
                card()

    def _told(self, text: str, **options) -> None:
        with self.stage:
            ui.notify(text, multi_line=True, **options)

    def _ask(self, text: str, then, label: str) -> None:
        with self.stage:
            confirm(text, then, label, phrase=PHRASE)

    # ---- which one

    def _active(self) -> None:
        state, azure = self.state, self.state['azure_sql']
        _title('Base en uso')
        place = f' — servidor «{azure["server"]}», base «{azure["database"]}», usuario «{azure["user"]}»' \
            if state['running'] == AZURE_SQL and azure else ' — un archivo de la carpeta de datos de la aplicación'
        ui.label(LABELS[state['running']] + place).classes('text-sm')
        if state['backend'] != state['running']:
            ui.label(f'Elegida para el próximo arranque: {LABELS[state["backend"]]}. {RESTART}').classes('text-sm text-amber-700')
        if state['fixed_by_environment']:
            ui.label('La fija la variable de entorno LTW_BACKEND: para cambiarla, cambia esa variable y reinicia.') \
                .classes('text-xs text-amber-700')
            return
        ui.label('Cambia al reiniciar la aplicación, nunca mientras corre.').classes('text-xs text-gray-500')
        other = SQLITE if state['backend'] == AZURE_SQL else AZURE_SQL
        if other == SQLITE:
            ui.button('Volver a SQLite', icon='undo', on_click=lambda: self._ask(
                'Desde el próximo arranque se usa la base local (SQLite). La conexión a Azure SQL queda guardada.',
                lambda: self._activate(SQLITE), 'Cambiar')).props('outline color=warning no-caps').mark('storage-deactivate')
        elif azure and not azure['problem']:
            ui.button('Usar Azure SQL', icon='power_settings_new', on_click=lambda: self._ask(
                f'Desde el próximo arranque se usa «{azure["database"]}» en «{azure["server"]}». Los datos de aquí no se '
                'mueven solos: llévalos con «Llevar datos de una base a la otra».',
                lambda: self._activate(AZURE_SQL), 'Cambiar')).props('outline color=positive no-caps').mark('storage-activate')

    async def _activate(self, backend: str) -> None:
        await _call('governance.storage.activate', {'backend': backend})
        self._told(f'{LABELS[backend]} queda elegida. {RESTART}', type='positive')
        self.view.refresh()

    # ---- the connection to Azure SQL

    def _connection(self) -> None:
        azure = self.state['azure_sql'] or {}
        _title('Conexión a Azure SQL', 'Se prueba antes de guardarse; la contraseña va al almacén de credenciales de este equipo.')
        if azure.get('problem'):
            ui.label(azure['problem'] + '.').classes('text-sm text-amber-700')
        if azure.get('from_environment'):
            ui.label('La dan las variables de entorno LTW_AZURE_SQL_*: se cambia ahí.').classes('text-sm text-amber-700')

        def text(label: str, value: str = '', mark: str = '', **more) -> ui.input:
            return ui.input(label, value=value, **more).props('outlined dense').classes('w-full').mark(mark)
        self.server = text('Servidor', azure.get('server', ''), 'storage-server', placeholder='tu-servidor.database.windows.net')
        self.database = text('Base de datos', azure.get('database', ''), 'storage-database')
        with ui.row().classes('w-full gap-3 no-wrap'):
            self.user = text('Usuario', azure.get('user', ''), 'storage-user')
            self.port = ui.number('Puerto', value=azure.get('port', 1433), min=1, max=65535, precision=0) \
                .props('outlined dense').classes('w-32').mark('storage-port')
        kept = azure and not azure.get('problem')
        self.password = text('Contraseña', '', 'storage-password', password=True, password_toggle_button=True,
                             placeholder='(vacía = la guardada)' if kept else '')
        with ui.row().classes('gap-2'):
            ui.button('Probar conexión', icon='bolt', on_click=guard(self._test)).props('color=primary no-caps') \
                .mark('storage-test')
            if not azure.get('from_environment'):
                ui.button('Guardar', icon='save', on_click=guard(lambda: self._save(False))).props('outline no-caps') \
                    .mark('storage-save')
                if not self.state['fixed_by_environment']:
                    ui.button('Guardar y usar', icon='power_settings_new', on_click=guard(lambda: self._save(True))) \
                        .props('outline color=positive no-caps').mark('storage-save-activate')
            if kept:
                ui.button('Preparar la base', icon='construction', on_click=lambda: self._ask(
                    f'Crea o actualiza las tablas de «{azure["database"]}» para esta versión. Si ya la usa un equipo, los demás '
                    'tendrán que actualizar la aplicación.', self._prepare, 'Preparar')) \
                    .props('flat no-caps').mark('storage-prepare')

    def _form(self) -> dict:
        if self.port.value is None:
            raise ValueError('Indica el puerto')
        return {'server': self.server.value or '', 'database': self.database.value or '', 'user': self.user.value or '',
                'port': int(self.port.value), 'secret_value': self.password.value or None}

    async def _test(self) -> None:
        await _call('governance.storage.test', {'connection': self._form()})
        ui.notify('Conexión correcta', type='positive')

    def _save(self, activate: bool) -> None:
        form = {**self._form(), 'activate': activate}
        self._ask('Guarda esta conexión de Azure SQL' + (
            ' y la usa desde el próximo arranque. Los datos de aquí no se mueven solos.' if activate else
            '. No cambia la base en uso.'), lambda: self._saved(form), 'Guardar')

    async def _saved(self, form: dict) -> None:
        await _call('governance.storage.save', form)
        self._told('Conexión guardada. ' + (RESTART if form['activate'] else 'La base en uso no cambia.'), type='positive')
        self.view.refresh()

    async def _prepare(self) -> None:
        out = await _call('governance.storage.prepare')
        self._told('Base de datos preparada.' if out['changed'] else 'La base de datos ya estaba lista.', type='positive')

    # ---- from one to the other

    def _sync(self) -> None:
        _title('Llevar datos de una base a la otra', 'Lo mismo que exportar de una e importar en la otra: proyectos con todo lo '
               'suyo, sin secretos, usuarios, modelos de IA, defectos ni evidencias. No cambia cuál se usa. Es todo o nada.')
        azure = self.state['azure_sql']
        if not azure or azure['problem']:
            ui.label('Primero guarda la conexión a Azure SQL.').classes('text-sm text-amber-700')
            return
        with ui.row().classes('w-full gap-3 items-center'):
            self.source = ui.select(SOURCES, value=SQLITE, label='Sentido').props('outlined dense').classes('w-64') \
                .mark('storage-sync-direction')
            self.strategy = ui.select(STRATEGIES, value='merge', label='Estrategia').props('outlined dense').classes('w-80') \
                .mark('storage-sync-strategy')
            self.history = ui.checkbox('Con el historial').mark('storage-sync-history')
        for field in (self.source, self.strategy, self.history):
            field.on_value_change(lambda: self.box.clear())
        with ui.row().classes('gap-2'):
            self.look = ui.button('Vista previa', icon='visibility', on_click=guard(self._preview)) \
                .props('outline no-caps').mark('storage-sync-preview')
        self.box = ui.column().classes('w-full gap-2')

    def _move(self) -> dict:
        return {'source': self.source.value, 'strategy': self.strategy.value, 'history': bool(self.history.value)}

    async def _preview(self) -> None:
        """Nothing is brought without having seen what it does."""
        move, box, look = self._move(), self.box, self.look
        box.clear()
        look.props('loading')
        try:
            found = await _call('governance.storage.sync_preview', move)
        finally:
            look.props(remove='loading')
        if move != self._move():      # something else was chosen meanwhile
            return
        with box:
            package_outcome.show(found)
            if not package_outcome.changes(found):
                ui.label('No hay nada que llevar: todo lo de una ya está en la otra.').classes('text-sm text-gray-500')
                return
            ui.button('Llevar los datos', icon='sync', on_click=lambda: self._confirm_sync(move)) \
                .props('color=primary no-caps').mark('storage-sync-submit')

    def _confirm_sync(self, move: dict) -> None:
        if move['strategy'] == 'replace':
            self._ask(f'Reemplaza en el destino ({SOURCES[move["source"]]}) lo que ya existe por lo del origen.',
                      lambda: self._bring(move), 'Llevar')
            return
        with self.stage:
            confirm(f'¿Llevar los datos {SOURCES[move["source"]]}? Lo que ya existe en el destino queda como está.',
                    lambda: self._bring(move), 'Llevar')

    async def _bring(self, move: dict) -> None:
        box = self.box
        found = await _call('governance.storage.sync', move)
        self._told('Datos llevados: ' + package_outcome.totals(found), type='positive')
        box.clear()


# --------------------------------------------------------------------------- the team's folder for evidence

def _evidence() -> None:
    with ui.card().classes('w-full'):
        _title('Carpeta de evidencia', 'Donde «Guardar en mi carpeta» deja la evidencia de una ejecución o de una conversación; '
               'también la usa el asistente cuando se lo pides. Nunca se usa sola.')
        path = ui.input('Ruta de la carpeta', value=session.invoke('governance.evidence_folder.get')['path'] or '') \
            .props('outlined dense').classes('w-full').mark('evidence-folder-path')

        def save() -> None:
            path.set_value(session.invoke('governance.evidence_folder.set', {'path': path.value or ''})['path'])
            ui.notify('Carpeta de evidencia guardada', type='positive')
        ui.button('Guardar', icon='save', on_click=guard(save)).props('outline no-caps').mark('evidence-folder-save')


# --------------------------------------------------------------------------- how big the files a request sends may be

def _limits() -> None:
    with ui.card().classes('w-full'):
        _title('Límites', 'Lo que pueden pesar los archivos que envía una petición multipart del banco. Un archivo se '
               'guarda en la base, dentro de su proyecto, y viaja con él al exportarlo.')
        found = session.invoke('governance.limits.get')
        with ui.row().classes('items-center gap-3'):
            file = ui.number('Por archivo (MB)', value=found['attachment_mb'], min=0.1, max=1024, step=1)                 .props('outlined dense').classes('w-44').mark('limits-attachment')
            request = ui.number('Por petición (MB)', value=found['request_mb'], min=0.1, max=1024, step=1)                 .props('outlined dense').classes('w-44').mark('limits-request')

        def save() -> None:
            done = session.invoke('governance.limits.set', {'attachment_mb': file.value or 0,
                                                            'request_mb': request.value or 0})
            file.set_value(done['attachment_mb'])
            request.set_value(done['request_mb'])
            ui.notify('Límites guardados', type='positive')

        def defaults() -> None:
            file.set_value(5)
            request.set_value(20)
            save()
        with ui.row().classes('gap-2'):
            ui.button('Guardar', icon='save', on_click=guard(save)).props('outline no-caps').mark('limits-save')
            ui.button('Valores por omisión (5 MB y 20 MB)', on_click=guard(defaults)).props('flat no-caps')


# --------------------------------------------------------------------------- what is talked about with the assistant

class _Threads:
    def __init__(self) -> None:
        self.stage = ui.element('div')
        with ui.card().classes('w-full'):
            _title('Memoria del asistente', 'Lo que has hablado con el asistente en historias, casos de prueba y conversaciones. Solo '
                   'lo ves tú, y se borra con cada uno de ellos.')
            self.view = ui.refreshable(self._draw)
            self.view()

    def _draw(self) -> None:
        threads = session.invoke('governance.assistant_threads.list')['threads']
        if not threads:
            ui.label('No hay conversaciones guardadas todavía.').classes('text-sm text-gray-400')
            return
        for thread in threads:
            self._row(thread)
        ui.button('Borrar todas', icon='delete_forever', on_click=self._ask_all).props('outline color=negative no-caps') \
            .mark('assistant-memory-clear-all')

    def _row(self, thread: dict) -> None:
        with ui.row().classes('items-center gap-2 w-full no-wrap'):
            with ui.column().classes('gap-0 grow min-w-0'):
                ui.label(thread['subject'] or '(sin título)').classes('text-sm break-words')
                ui.label(f'{thread["kind"]} · {thread["project"]}').classes('text-xs text-gray-500')
            ui.label(local_time(thread['updated_at'])).classes('text-xs text-gray-500 whitespace-nowrap')
            ui.label(f'{thread["turn_count"]} turno(s)').classes('text-xs text-gray-500 whitespace-nowrap')
            ui.badge('recuerda' if thread['remembers'] else 'apagado', color='primary' if thread['remembers'] else 'grey')
            ui.button(icon='delete', on_click=lambda: self._ask_one(thread)).props('flat dense round color=negative') \
                .mark(f'assistant-memory-row-clear-{thread["subject_id"]}').tooltip('Borrar esta conversación')

    def _done(self, text: str) -> None:
        with self.stage:
            ui.notify(text, type='positive')
        self.view.refresh()

    def _ask_one(self, thread: dict) -> None:
        def accept() -> None:
            session.invoke('governance.assistant_threads.forget', {'thread_id': thread['id']})
            self._done('Conversación borrada')
        with self.stage:
            confirm(f'¿Borrar lo hablado sobre «{thread["subject"]}»? No se puede deshacer.', accept, 'Borrar')

    def _ask_all(self) -> None:
        def accept() -> None:
            session.invoke('governance.assistant_threads.forget_all')
            self._done('Memoria del asistente borrada')
        with self.stage:
            confirm('Borra todo lo que has hablado con el asistente, en todos los proyectos. No se puede deshacer.', accept,
                    'Borrar todo', phrase=PHRASE)


def storage_settings() -> None:
    with frame('Base de datos', ROUTE):
        _Database()
        _evidence()
        _limits()
        _Threads()
        team_config.card()


def register() -> None:
    protected_page(ROUTE)(storage_settings)
