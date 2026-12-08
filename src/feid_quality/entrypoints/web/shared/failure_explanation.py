"""Asking the AI model why a run failed (AI-2): the same view wherever a failure is seen — the answer of the bench, the
detail of a run, the assistant panel. It shows first exactly what would leave this machine (secrets already out), and
only then asks; the answer is advice in Markdown and is never saved."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard, source_text


def failing(execution: dict | None) -> bool:
    """An execution failed: an error, a check that did not pass, or an answer the service gave as a failure (a 401 or a
    500 of a request that has no checks yet)."""
    return execution is not None and (execution['outcome'] in ('ERROR', 'FAILED')
                                      or any(not e['passed'] for e in execution.get('evaluations', [])))


def explanation_view(source: dict, project_id: str | None) -> None:
    """Inline: the model's state, what would be sent, the button and the answer. `source` is a record_id or an
    unsaved run, as `execution.failure.explain` takes it."""
    state = {'answer': None, 'busy': False}

    async def explain():
        state['busy'] = True
        view.refresh()
        try:
            asked = await run.io_bound(session.in_background('execution.failure.explain', {**source, 'send': True},
                                                             project_id=project_id))
            state['answer'] = asked['answer']
        except ValueError as exc:
            state['answer'] = None
            ui.notify(str(exc), type='negative', multi_line=True)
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
        if state['answer']:
            ui.markdown(state['answer']).classes('w-full text-sm').mark('explain-answer')
            ui.label('Sugerencia del modelo: contrástala con la evidencia antes de actuar.') \
                .classes('text-xs text-gray-500')
    view()


def explain_dialog(source: dict, project_id: str | None) -> None:
    """The view in a dialog, for a button next to where the failure is seen."""
    with ui.dialog() as dialog, ui.card().classes('w-[760px] max-w-full gap-2'):
        ui.label('Explicar el fallo con IA').classes('text-lg font-semibold')
        explanation_view(source, project_id)
        with ui.row().classes('justify-end w-full'):
            ui.button('Cerrar', on_click=dialog.close).props('flat')
    dialog.open()
