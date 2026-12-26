"""Asking the AI model for new test cases of a contract operation (AI-6): a dialog that shows first what would leave
this machine, then lists the cases the model proposes (negative, boundary, other valid ones), each with what it varies
and the status it expects. The person ticks the ones they want and they open as new tabs of the bench, unsent and
unsaved; nothing is created until they say so."""
from __future__ import annotations

import json
from collections.abc import Callable

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, guard, source_text


def propose_cases_dialog(get_source: Callable[[], dict], on_open: Callable[[list[dict]], None],
                         project_id: str | None) -> None:
    """`get_source()` gives the fields `materialization.cases.propose` takes (it may raise ValueError with what the
    person must do first); `on_open(cases)` receives the cases they picked."""
    state = {'cases': None, 'dropped': [], 'picked': set(), 'busy': False}

    async def ask():
        state['busy'] = True
        view.refresh()
        try:
            found = await run.io_bound(session.in_background('materialization.cases.propose',
                                                             {**get_source(), 'send': True}, project_id=project_id))
            state.update(cases=found['cases'], dropped=found['dropped'], picked=set(range(len(found['cases']))))
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state['busy'] = False
            view.refresh()

    def open_picked():
        cases = [c for i, c in enumerate(state['cases'] or []) if i in state['picked']]
        if not cases:
            ui.notify('Marca al menos un caso', type='warning')
            return
        on_open(cases)
        dialog.close()

    def toggle(index: int, on: bool):
        state['picked'].add(index) if on else state['picked'].discard(index)

    @ui.refreshable
    def view():
        model = session.invoke('governance.models.status')
        if not model['ready']:
            ui.label(model['problem'] + ' Sin un modelo que conteste no hay propuestas.') \
                .classes('text-xs text-gray-500').mark('cases-no-model')
            ui.button('Ir a Modelos de IA', icon='smart_toy', on_click=lambda: ui.navigate.to('/models', new_tab=True)) \
                .props('outline dense size=sm no-caps')
            return
        try:
            preview = session.invoke('materialization.cases.propose', {**get_source(), 'send': False},
                                     project_id=project_id)
        except ValueError as exc:
            ui.label(str(exc)).classes('text-xs text-amber-700').mark('cases-not-ready')
            return
        ui.label(f'Operación del contrato: {preview["operation"]} · «{preview["component"]}»').classes('text-sm')
        with ui.expansion('Ver exactamente lo que se enviará', icon='visibility').classes('w-full border rounded') \
                .props('dense'):
            source_text(preview['user'], '200px')
            ui.label('Sale hacia ' + ('un modelo de esta máquina.' if model['local']
                                      else 'un modelo fuera de esta máquina (la instalación lo permite).')
                     + ' Los secretos ya están quitados.').classes('text-xs text-gray-500')
        ui.button('Proponer casos', icon='auto_awesome', on_click=guard(ask)).props('dense size=sm no-caps') \
            .mark('cases-ask').set_enabled(not state['busy'])
        if state['busy']:
            ui.label('Consultando al modelo… los modelos locales pueden tardar.').classes('text-xs text-gray-500')
        if state['cases'] is None:
            return
        if not state['cases']:
            ui.label('El modelo no propuso casos nuevos que sirvan.').classes('text-sm text-gray-600') \
                .mark('cases-none')
        for index, case in enumerate(state['cases']):
            with ui.row().classes('w-full items-start no-wrap gap-2 border-b py-1').mark('cases-row'):
                ui.checkbox(value=index in state['picked'], on_change=lambda e, i=index: toggle(i, e.value)) \
                    .props('dense')
                with ui.column().classes('gap-0 grow'):
                    with ui.row().classes('items-center gap-2'):
                        ui.label(case['name']).classes('text-sm font-medium')
                        badge(str(case['expected_status']), 'positive' if case['expected_status'] < 400 else 'neutral',
                              classes='text-xs')
                    if case['reason']:
                        ui.label(case['reason']).classes('text-xs text-gray-600')
                    sent = {key: case[key] for key in ('path_params', 'query') if case[key]}
                    if case['body']:
                        sent['body'] = case['body']
                    ui.label(json.dumps(sent, ensure_ascii=False)[:300] if sent else 'Sin query ni cuerpo') \
                        .classes('text-xs text-gray-500 font-mono break-all')
                    if not case['declared']:
                        ui.label(f'El contrato no declara el código {case["expected_status"]} para esta operación.') \
                            .classes('text-xs text-amber-700').mark('cases-undeclared')
        if state['dropped']:
            with ui.expansion(f'{len(state["dropped"])} propuesta(s) descartada(s)', icon='block').classes('w-full') \
                    .props('dense'):
                for problem in state['dropped']:
                    ui.label(problem).classes('text-xs text-gray-500')
        if state['cases']:
            ui.label('Se abren como pestañas nuevas, sin enviar ni guardar: revisa cada una, envíala y guarda las que '
                     'sirvan. El código esperado es lo que el modelo cree que dice el contrato; contrástalo.') \
                .classes('text-xs text-gray-500')

    with ui.dialog() as dialog, ui.card().classes('w-[760px] max-w-full gap-2'):
        ui.label('Proponer casos con IA').classes('text-lg font-semibold')
        view()
        with ui.row().classes('justify-end w-full gap-2'):
            ui.button('Cerrar', on_click=dialog.close).props('flat')
            ui.button('Abrir las marcadas', icon='tab', on_click=guard(open_picked)).props('dense no-caps') \
                .mark('cases-open')
    dialog.open()
