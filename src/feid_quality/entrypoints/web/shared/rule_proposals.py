"""Asking the AI model which checks a request should have (AI-5): a dialog that shows first what would leave this
machine, then lists what the model proposes, each with its reason and whether it holds on the answer it came from. The
person ticks the ones they want; nothing is added to the request until they say so, and nothing is replaced."""
from __future__ import annotations

from collections.abc import Callable

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard, source_text


def propose_dialog(get_source: Callable[[], dict], on_add: Callable[[list[dict]], None], project_id: str | None) -> None:
    """`get_source()` gives the fields `materialization.assertions.propose` takes (it may raise ValueError with what
    the person must do first); `on_add(rules)` receives the rules they picked."""
    state = {'proposals': None, 'dropped': [], 'picked': set(), 'busy': False}

    async def ask():
        state['busy'] = True
        view.refresh()
        try:
            found = await run.io_bound(session.in_background('materialization.assertions.propose',
                                                             {**get_source(), 'send': True}, project_id=project_id))
            state.update(proposals=found['proposals'], dropped=found['dropped'],
                         picked={i for i, p in enumerate(found['proposals']) if p['holds']})
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state['busy'] = False
            view.refresh()

    def add():
        rules = [p['rule'] for i, p in enumerate(state['proposals'] or []) if i in state['picked']]
        if not rules:
            ui.notify('Marca al menos una regla', type='warning')
            return
        on_add(rules)
        dialog.close()

    def toggle(index: int, on: bool):
        state['picked'].add(index) if on else state['picked'].discard(index)

    @ui.refreshable
    def view():
        model = session.invoke('governance.models.status')
        if not model['ready']:
            ui.label(model['problem'] + ' Sin un modelo que conteste no hay propuestas.') \
                .classes('text-xs text-gray-500').mark('propose-no-model')
            ui.button('Ir a Modelos de IA', icon='smart_toy', on_click=lambda: ui.navigate.to('/models', new_tab=True)) \
                .props('outline dense size=sm no-caps')
            return
        try:
            preview = session.invoke('materialization.assertions.propose', {**get_source(), 'send': False},
                                     project_id=project_id)
        except ValueError as exc:
            ui.label(str(exc)).classes('text-xs text-amber-700').mark('propose-not-ready')
            return
        with ui.expansion('Ver exactamente lo que se enviará', icon='visibility').classes('w-full border rounded') \
                .props('dense'):
            source_text(preview['user'], '200px')
            ui.label('Sale hacia ' + ('un modelo de esta máquina.' if model['local']
                                      else 'un modelo fuera de esta máquina (la instalación lo permite).')
                     + ' Los secretos y las cookies ya están quitados.').classes('text-xs text-gray-500')
        ui.button('Proponer reglas', icon='auto_awesome', on_click=guard(ask)).props('dense size=sm no-caps') \
            .mark('propose-ask').set_enabled(not state['busy'])
        if state['busy']:
            ui.label('Consultando al modelo… los modelos locales pueden tardar.').classes('text-xs text-gray-500')
        if state['proposals'] is None:
            return
        if not state['proposals']:
            ui.label('El modelo no propuso reglas nuevas que sirvan.').classes('text-sm text-gray-600') \
                .mark('propose-none')
        for index, proposal in enumerate(state['proposals']):
            with ui.row().classes('w-full items-start no-wrap gap-2 border-b py-1').mark('propose-row'):
                ui.checkbox(value=index in state['picked'], on_change=lambda e, i=index: toggle(i, e.value)) \
                    .props('dense')
                with ui.column().classes('gap-0 grow'):
                    ui.label(proposal['description']).classes('text-sm font-medium')
                    if proposal['reason']:
                        ui.label(proposal['reason']).classes('text-xs text-gray-600')
                    if not proposal['holds']:
                        ui.label(f'No se cumple en la respuesta de la que se partió (se encontró: {proposal["actual"]}).') \
                            .classes('text-xs text-amber-700').mark('propose-not-holding')
        if state['dropped']:
            with ui.expansion(f'{len(state["dropped"])} propuesta(s) descartada(s)', icon='block').classes('w-full') \
                    .props('dense'):
                for problem in state['dropped']:
                    ui.label(problem).classes('text-xs text-gray-500')
        if state['proposals']:
            ui.label('Sugerencias del modelo: se agregan a las reglas que ya tiene la petición, sin quitar ninguna. '
                     'Contrástalas con el contrato antes de fiarte de ellas.').classes('text-xs text-gray-500')

    with ui.dialog() as dialog, ui.card().classes('w-[760px] max-w-full gap-2'):
        ui.label('Proponer reglas con IA').classes('text-lg font-semibold')
        view()
        with ui.row().classes('justify-end w-full gap-2'):
            ui.button('Cerrar', on_click=dialog.close).props('flat')
            ui.button('Agregar las marcadas', icon='add', on_click=guard(add)).props('dense no-caps') \
                .mark('propose-add')
    dialog.open()
