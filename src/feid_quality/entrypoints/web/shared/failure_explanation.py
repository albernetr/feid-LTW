"""Asking the AI model why a run failed (AI-2): the same view wherever a failure is seen — the answer of the bench, the
detail of a run, the assistant panel. It shows first exactly what would leave this machine (secrets already out), and
only then asks; the answer is advice in Markdown and is never saved."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.shared import assistant_memory
from feid_quality.entrypoints.web.design_system.components import guard, source_text


def failing(execution: dict | None) -> bool:
    """An execution failed: an error, a check that did not pass, or an answer the service gave as a failure (a 401 or a
    500 of a request that has no checks yet)."""
    return execution is not None and (execution['outcome'] in ('ERROR', 'FAILED')
                                      or any(not e['passed'] for e in execution.get('evaluations', [])))


def explanation_view(source: dict, project_id: str | None, memory=None) -> None:
    """Inline: the model's state, what would be sent, the button and the answer. `source` is a record_id or an
    unsaved run, as `execution.failure.explain` takes it. `memory`: where the talk is kept when the failure is of a saved
    test (what was said before is there when it is opened again); without it the talk lives here and is lost on closing."""
    saved = assistant_memory.readable(memory)
    memory = memory if saved is not None else None
    state = {'turns': saved or [], 'busy': False, 'question': ''}

    async def explain():
        state['busy'] = True
        view.refresh()
        try:
            asked = await run.io_bound(session.in_background('execution.failure.explain', {**source, 'send': True},
                                                             project_id=project_id))
            if memory is None:
                state['turns'] = [{'who': 'assistant', 'text': asked['answer']}]
            else:       # it goes after what was said before, introduced so the talk reads on its own
                said = [{'who': 'user', 'text': 'Explica el fallo de la última ejecución.'},
                        {'who': 'assistant', 'text': asked['answer']}]
                state['turns'] += said
                assistant_memory.keeping(memory, *said)
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state['busy'] = False
            view.refresh()

    async def ask_more():
        question = state['question'].strip()
        if not question:
            return
        state['busy'] = True
        view.refresh()
        try:
            asked = await run.io_bound(session.in_background(
                'execution.failure.follow_up', {**source, 'send': True, 'turns': state['turns'], 'question': question},
                project_id=project_id))
            said = [{'who': 'user', 'text': question}, {'who': 'assistant', 'text': asked['answer']}]
            state['turns'] += said
            if memory is not None:
                assistant_memory.keeping(memory, *said)
            state['question'] = ''
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)     # the question stays to try again
        finally:
            state['busy'] = False
            view.refresh()

    @ui.refreshable
    def view():
        model = session.invoke('governance.models.status')
        if not project_id:
            ui.label('Elige el proyecto activo para pedir la explicación de este fallo.').classes('text-xs text-amber-700')
            return
        if not model['ready']:
            ui.label(model['problem'] + ' Sin un modelo que conteste no hay explicación.') \
                .classes('text-xs text-gray-500').mark('explain-no-model')
            ui.button('Ir a Modelos de IA', icon='smart_toy', on_click=lambda: ui.navigate.to('/models', new_tab=True)) \
                .props('outline dense size=sm no-caps')
            return
        preview = session.invoke('execution.failure.explain', {**source, 'send': False}, project_id=project_id)
        with ui.expansion('Ver exactamente lo que se enviará', icon='visibility').classes('w-full border rounded') \
                .props('dense'):
            source_text(preview['user'], '200px')
            ui.label('Sale hacia ' + ('un modelo de esta máquina.' if model['local']
                                      else 'un modelo fuera de esta máquina (la instalación lo permite).')
                     + ' Los secretos ya están quitados.').classes('text-xs text-gray-500')
        ui.button('Explicar con el modelo', icon='auto_awesome', on_click=guard(explain)) \
            .props('dense size=sm no-caps').mark('explain-ask').set_enabled(not state['busy'])
        if state['busy']:
            ui.label('Consultando al modelo… los modelos locales pueden tardar.').classes('text-xs text-gray-500')
        for turn in state['turns']:
            if turn['who'] == 'note':
                ui.label(turn['text']).classes('w-full text-xs text-gray-600 italic whitespace-pre-wrap')
            elif turn['who'] == 'user':
                ui.label(turn['text']).classes('w-full text-sm font-medium whitespace-pre-wrap rounded px-2 py-1') \
                    .style('background:var(--ltw-surface-soft)').mark('explain-question')
            else:
                ui.markdown(turn['text']).classes('w-full text-sm').mark('explain-answer')
        if state['turns']:
            ui.label('Sugerencia del modelo: contrástala con la evidencia antes de actuar.') \
                .classes('text-xs text-gray-500')
            with ui.row().classes('w-full items-center no-wrap gap-2'):
                ui.input(placeholder='Pregunta algo más sobre este fallo (por ejemplo: ¿y si es el token?)',
                         value=state['question'],
                         on_change=lambda e: state.__setitem__('question', e.value or '')) \
                    .props('outlined dense').classes('grow').mark('explain-question-input') \
                    .on('keydown.enter', guard(ask_more))
                ui.button('Preguntar', icon='send', on_click=guard(ask_more)) \
                    .props('dense size=sm no-caps').mark('explain-send').set_enabled(not state['busy'])
            if memory is None:
                ui.label('Cada pregunta reenvía el informe de arriba y lo hablado hasta ahora. La conversación no se guarda: '
                         'se pierde al cerrar.').classes('text-xs text-gray-500')
            else:
                ui.label('Cada pregunta reenvía el informe de arriba y las últimas intervenciones.').classes('text-xs text-gray-500')
        if memory is not None:
            assistant_memory.controls(memory, lambda: state['turns'], lambda: (state.update(turns=[]), view.refresh()))
    view()


def explain_dialog(source: dict, project_id: str | None, memory=None) -> None:
    """The view in a dialog, for a button next to where the failure is seen."""
    with ui.dialog() as dialog, ui.card().classes('w-[760px] max-w-full gap-2'):
        ui.label('Explicar el fallo con IA').classes('text-lg font-semibold')
        explanation_view(source, project_id, memory)
        with ui.row().classes('justify-end w-full'):
            ui.button('Cerrar', on_click=dialog.close).props('flat')
    dialog.open()
