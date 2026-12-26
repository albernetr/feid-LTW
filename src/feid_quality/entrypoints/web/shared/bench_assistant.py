"""The AI model working on the bench with tools (AI-7): a conversation next to the open request. The model reads what it
needs (the response, the contracts) and says what it would change; it never changes anything itself. What it proposes
comes back as a list the person ticks and applies; sending the request, importing a contract (it downloads from an
address and writes the component's catalog) and keeping the request in a collection (it writes there) ask again, every
time, showing what they will do. The request is never saved as a test of the project (the person does that); the
conversation is kept only for a saved test (AI-8), and lost on closing otherwise."""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from nicegui import context, run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import confirm, guard, notify_on, source_text
from feid_quality.entrypoints.web.shared import assistant_memory

ASKS = ('send', 'import_contract', 'save_to_collection')      # confirmed one by one, every time; never part of «Aplicar las marcadas»


def assistant_dialog(get_state: Callable[[], dict], apply_change: Callable[[dict], str],
                     send_now: Callable[[], Awaitable[str]], import_now: Callable[[dict], Awaitable[str]],
                     keep_now: Callable[[dict], Awaitable[str]], project_id: str | None, memory=None) -> None:
    """`get_state()`: the fields `materialization.bench_agent.step` takes about the open request (component_id,
    request, answer, documentation). `apply_change(change)` applies one validated change to the request and answers what
    it did in words. `send_now()` sends the request and answers what came back in words. `import_now(change)` downloads
    and imports the contract the change names and `keep_now(change)` keeps the open request in the collection the change
    names (a new one if it does not exist); both answer what they did in words. `memory`: where the talk is
    kept when the request is a saved test (it is there when opened again); without it, it is lost on closing."""
    saved = assistant_memory.readable(memory)
    memory = memory if saved is not None else None
    state = {'turns': saved or [], 'busy': False, 'message': '', 'changes': [], 'dropped': [], 'picked': set()}
    client = context.client           # the confirmation dialogs that run send and import are closed when they fail

    def keep(*turns: dict):
        if memory is not None:
            assistant_memory.keeping(memory, *({'who': t['who'], 'text': t['text']} for t in turns))

    def note(text: str):
        state['turns'].append({'who': 'note', 'text': text})
        keep(state['turns'][-1])

    async def step(message: str = ''):
        state['busy'] = True
        view.refresh()
        try:
            found = await run.io_bound(session.in_background(
                'materialization.bench_agent.step',
                {**get_state(), 'turns': state['turns'], 'message': message, 'send': True}, project_id=project_id))
            said = ([{'who': 'user', 'text': message}] if message else []) + [
                {'who': 'assistant', 'text': found['say'] or '(sin texto)', 'looked': found['looked_at']}]
            state['turns'] += said
            keep(*said)
            state.update(changes=found['changes'], dropped=found['dropped'], message='',
                         picked={c['id'] for c in found['changes'] if c['tool'] not in ASKS})
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)       # what was typed stays to try again
        finally:
            state['busy'] = False
            view.refresh()

    async def say():
        message = state['message'].strip()
        if message:
            await step(message)

    def apply():
        chosen = [c for c in state['changes'] if c['id'] in state['picked'] and c['tool'] not in ASKS]
        if not chosen:
            ui.notify('Marca al menos un cambio', type='warning')
            return
        done = [apply_change(c['change']) for c in chosen]
        note('Apliqué: ' + '; '.join(done))
        state['changes'] = [c for c in state['changes'] if c['tool'] in ASKS]
        view.refresh()

    async def send():
        state['busy'] = True
        view.refresh()
        try:
            summary = await send_now()
        except ValueError as exc:
            notify_on(client, str(exc), type='negative', multi_line=True)
            return
        finally:
            state['busy'] = False
            view.refresh()
        note(f'Envié la petición. {summary}')
        state['changes'] = [c for c in state['changes'] if c['tool'] != 'send']
        await step('')                                  # the model sees what came back and can go on

    async def run_change(change: dict, action, said: str):
        """A confirmed change that writes somewhere (`action(change)` does it): what it did goes back to the model."""
        state['busy'] = True
        view.refresh()
        try:
            summary = await action(change['change'])
        except ValueError as exc:
            notify_on(client, str(exc), type='negative', multi_line=True)
            return
        finally:
            state['busy'] = False
            view.refresh()
        note(f'{said} {summary}')
        state['changes'] = [c for c in state['changes'] if c['id'] != change['id']]
        await step('')                                  # the model sees what changed and can go on

    def toggle(change_id: str, on: bool):
        state['picked'].add(change_id) if on else state['picked'].discard(change_id)

    @ui.refreshable
    def view():
        model = session.invoke('governance.models.status')
        if not model['ready']:
            ui.label(model['problem'] + ' Sin un modelo que conteste no hay asistente.') \
                .classes('text-xs text-gray-500').mark('agent-no-model')
            ui.button('Ir a Modelos de IA', icon='smart_toy', on_click=lambda: ui.navigate.to('/models', new_tab=True)) \
                .props('outline dense size=sm no-caps')
            return
        preview = session.invoke('materialization.bench_agent.step',
                                 {**get_state(), 'turns': state['turns'], 'message': state['message'], 'send': False},
                                 project_id=project_id)
        with ui.expansion('Ver exactamente lo que se enviará', icon='visibility').classes('w-full border rounded') \
                .props('dense'):
            source_text(preview['user'], '200px')
            ui.label('Sale hacia ' + ('un modelo de esta máquina.' if model['local']
                                      else 'un modelo fuera de esta máquina (la instalación lo permite).')
                     + ' Los secretos y las cookies ya están quitados. Cada mensaje reenvía la petición, la respuesta '
                     'y lo hablado hasta ahora.').classes('text-xs text-gray-500')
        if not state['turns']:
            ui.label('Dile qué necesitas: por ejemplo «apunta esta petición a la operación de datasets del contrato» o '
                     '«agrega las reglas que faltan». Puede mirar la respuesta y los contratos; para cambiar la '
                     'petición, agregar reglas o enviarla te lo propone y tú decides.').classes('text-sm text-gray-600')
        for turn in state['turns']:
            if turn['who'] == 'user':
                ui.label(turn['text']).classes('w-full text-sm font-medium whitespace-pre-wrap rounded px-2 py-1') \
                    .style('background:var(--ltw-surface-soft)').mark('agent-user')
            elif turn['who'] == 'note':
                ui.label(turn['text']).classes('w-full text-xs text-gray-600 italic whitespace-pre-wrap') \
                    .mark('agent-note')
            else:
                for looked in turn.get('looked') or []:
                    ui.label(f'🔎 {looked}').classes('text-xs text-gray-500').mark('agent-looked')
                ui.markdown(turn['text']).classes('w-full text-sm').mark('agent-say')
        if state['busy']:
            ui.label('Consultando al modelo… los modelos locales pueden tardar.').classes('text-xs text-gray-500')
        for change in state['changes']:
            with ui.row().classes('w-full items-start no-wrap gap-2 border-b py-1').mark('agent-change'):
                if change['tool'] == 'send':
                    ui.icon('send', size='xs').classes('mt-1 text-amber-700')
                    ui.label(change['description']).classes('text-sm grow')
                    ui.button('Enviar…', on_click=lambda: confirm(
                        'Se enviará la petición abierta tal como está ahora. ¿Enviarla?', send, confirm_label='Enviar')) \
                        .props('dense size=sm no-caps').mark('agent-send').set_enabled(not state['busy'])
                elif change['tool'] == 'import_contract':
                    ui.icon('cloud_download', size='xs').classes('mt-1 text-amber-700')
                    ui.label(change['description']).classes('text-sm grow')
                    wanted = change['change']
                    scope = f'solo las etiquetas {", ".join(wanted["tags"])}' if wanted.get('tags') \
                        else 'todas sus operaciones'
                    ui.button('Importar…', on_click=lambda c=change, w=wanted, sc=scope: confirm(
                        f'Se descargará el contrato de {w["url"]} y se importará en el componente «{w["component"]}» '
                        f'({sc}). Cambia el catálogo del componente y liga (o registra) el ambiente del servidor que '
                        'declara. ¿Importarlo?',
                        lambda: run_change(c, import_now, 'Importé el contrato.'), confirm_label='Importar')) \
                        .props('dense size=sm no-caps').mark('agent-import').set_enabled(not state['busy'])
                elif change['tool'] == 'save_to_collection':
                    ui.icon('bookmark_add', size='xs').classes('mt-1 text-amber-700')
                    ui.label(change['description']).classes('text-sm grow')
                    wanted = change['change']
                    ui.button('Guardar…', on_click=lambda c=change, w=wanted: confirm(
                        'Se guardará la petición abierta ' + (
                            f'en la colección «{w["collection"]}»' if w.get('collection_id')
                            else f'en una colección nueva, personal, «{w["collection"]}»')
                        + ' tal como está ahora, con su respuesta fijada si ya se envió. Es algo que tienes a mano: '
                        'no es una prueba del proyecto y nunca cuenta. ¿Guardarla?',
                        lambda: run_change(c, keep_now, 'Guardé la petición en una colección.'),
                        confirm_label='Guardar')) \
                        .props('dense size=sm no-caps').mark('agent-keep').set_enabled(not state['busy'])
                else:
                    ui.checkbox(value=change['id'] in state['picked'],
                                on_change=lambda e, i=change['id']: toggle(i, e.value)).props('dense')
                    ui.label(change['description']).classes('text-sm grow')
        if any(c['tool'] not in ASKS for c in state['changes']):
            ui.button('Aplicar las marcadas', icon='done', on_click=guard(apply)).props('dense size=sm no-caps') \
                .mark('agent-apply')
        if state['dropped']:
            with ui.expansion(f'{len(state["dropped"])} propuesta(s) descartada(s)', icon='block').classes('w-full') \
                    .props('dense'):
                for problem in state['dropped']:
                    ui.label(problem).classes('text-xs text-gray-500')
        with ui.row().classes('w-full items-center no-wrap gap-2'):
            ui.input(placeholder='Escribe lo que necesitas', value=state['message'],
                     on_change=lambda e: state.__setitem__('message', e.value or '')) \
                .props('outlined dense').classes('grow').mark('agent-input').on('keydown.enter', guard(say))
            ui.button('Pedir', icon='send', on_click=guard(say)).props('dense size=sm no-caps') \
                .mark('agent-ask').set_enabled(not state['busy'])
        ui.label('Sugerencias del modelo: revisa cada cambio antes de aplicarlo. No guarda la prueba' + (
            '.' if memory is not None else ' y la conversación se pierde al cerrar.')).classes('text-xs text-gray-500')
        if memory is not None:
            assistant_memory.controls(memory, lambda: state['turns'], lambda: (state.update(turns=[], changes=[]),
                                                                                 view.refresh()))

    with client.content:      # not in the toolbar: keeping the request in a collection redraws the editor, and the dialog with it
        with ui.dialog() as dialog, ui.card().classes('w-[820px] max-w-full gap-2'):
            ui.label('Asistente del banco').classes('text-lg font-semibold')
            view()
            with ui.row().classes('justify-end w-full'):
                ui.button('Cerrar', on_click=dialog.close).props('flat')
    dialog.open()
