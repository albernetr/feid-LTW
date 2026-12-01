"""The panels of a test case's page: whether something automates it and how that did last time, its export and the AI
assistant."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard, local_time
from feid_quality.entrypoints.web.design_system.components.assistant import (
    AssistantIntent, AssistantProfile, assistant_memory_button, assistant_panel)
from feid_quality.entrypoints.web.shared import assistant_memory, report_export, spec_assistant
from feid_quality.entrypoints.web.shared.execution_detail import status_badge

TYPE_LABELS = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
PRIORITY_LABELS = {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'Crítica'}


def automation_panel(context):
    """Whether the specification is automated (derived), and the last run of what automates it."""
    if not context.specification:
        ui.label('Guarda el caso de prueba primero.').classes('text-sm text-gray-400')
        return
    found = session.invoke('materialization.implementations.for_specification',
                           {'specification_id': context.specification['id']}, project_id=context.project_id)
    implementation = found['implementation']
    if implementation:
        ui.label(f'Implementación v{implementation["version"]} · implementa la v{implementation["specification_version"]} '
                 'del caso').classes('text-xs text-gray-500').mark('spec-implementation-version')
        if found['outdated']:
            ui.label(f'El caso ya va en la v{found["specification_version"]}: revisa que sus pasos se sigan ejecutando '
                     'así y guarda para ponerla al día.').classes('text-xs text-amber-700').mark('spec-implementation-outdated')
    if not context.coverage['automated']:
        ui.label('Todavía no está automatizado: liga un caso API/UI, o prueba sus pasos API con éxito para que se '
                 'materialice un flujo al guardar.').classes('text-sm text-gray-500')
        return
    ui.label('Automatizado').classes('text-sm font-medium text-positive')
    last_run = context.coverage['last_run']
    if not last_run:
        ui.label('Sin corridas todavía.').classes('text-xs text-gray-400')
        return
    with ui.row().classes('items-center gap-2'):
        ui.label('Última corrida:').classes('text-xs text-gray-500')
        status_badge(last_run['status'])
        ui.label(local_time(last_run['started_at'])).classes('text-xs text-gray-500')


def export_panel(context):
    report_export.panel(context.project_id, 'test_case', context.specification, 'spec-export',
                      'Guarda el caso de prueba primero para exportarlo.', viewer='/test-specs/view')


def assistant_panel_of(context):
    """The assistant: refine the specification, propose candidates (from the verified requirement or a
    description) or check its coherence with the verified criteria. Proposals go into the form; nothing saves."""
    pid, form = context.project_id, context.form
    memory = assistant_memory.memory_of(assistant_memory.TEST_SPECIFICATION, context.specification['id'] if context.specification else None, pid)
    thread = memory.load()
    context.assistant = (memory, thread)
    candidates = {'items': None}

    def current_item():
        v = form.values()
        return {'title': v['title'], 'preconditions': v['preconditions'], 'priority': v['priority'].lower(),
                'type': v['test_type'].lower(), 'steps': [{'action': s.get('action', ''), 'expected': s.get('expected', '')}
                                                           for s in v['steps']]}

    def apply_draft(tc):
        form.apply({'title': tc['title'], 'preconditions': tc.get('preconditions', ''),
                    'priority': (tc.get('priority') or 'medium').upper(), 'test_type': (tc.get('type') or 'functional').upper(),
                    'steps': [{'action': s.get('action', ''), 'expected': s.get('expected', '')} for s in tc.get('steps') or []]})

    async def ask(capability, payload):
        return await run.io_bound(session.in_background(capability, payload, project_id=pid))

    async def refine(text):
        apply_draft((await ask('test_design.drafts.refine', {'kind': 'test_case', 'item': current_item(),
                                                             'instruction': text}))['draft'])
        return 'Refiné el caso de prueba: revisa los cambios en el formulario y guarda si te sirven.'

    async def generate_candidates(text):
        result = await ask('test_design.drafts.generate', {
            'requirement_id': form.values()['verifies']['requirement_id'] or None, 'description': text})
        candidates['items'] = result['test_cases']
        candidates_view.refresh()
        return f'Generé {len(result["test_cases"])} candidato(s): elige uno abajo para cargarlo en el formulario.'

    async def chat(text, history):
        item = current_item()
        return (await ask('test_design.drafts.reply', {'kind': 'test_case', 'history': list(history), 'text': text, 'current': {
            'title': item['title'], 'preconditions': item['preconditions'], 'steps': item['steps']}}))['text']

    async def check_coherence(text):
        verifies = form.values()['verifies']
        item = current_item()
        return (await ask('test_design.drafts.coherence', {
            'requirement_id': verifies['requirement_id'] or None, 'criterion_ids': list(verifies['criterion_ids']),
            'preconditions': item['preconditions'], 'steps': item['steps'], 'instruction': text}))['text']

    profile = AssistantProfile(
        name='spec',
        placeholder='Genera candidatos, o pídele que refine el caso del formulario…',
        empty_hint='Pídele candidatos (desde el requisito que verifica, o desde una descripción), que refine el caso '
                   'del formulario, o que valide su coherencia con los criterios marcados.',
        tooltip=('Genera candidatos, refina el caso o valida su coherencia con los criterios que verifica. Lo que '
                 'proponga queda en el formulario para revisar antes de guardar.'),
        intents=[
            AssistantIntent(keywords=spec_assistant.REFINE, handler=refine),
            AssistantIntent(keywords=spec_assistant.COHERENCE, handler=check_coherence),
            AssistantIntent(keywords=spec_assistant.GENERATE_CASES, handler=generate_candidates,
                            also_match=lambda text: not form.values()['title'].strip()),
        ],
        fallback=chat,
        catch=(ValueError,),
    )

    @ui.refreshable
    def candidates_view():
        if not candidates['items']:
            return
        with ui.card().classes('w-full shrink-0 bg-blue-50').props('flat'):
            ui.label(f'{len(candidates["items"])} candidato(s): elige uno para cargarlo en el formulario').classes('font-semibold')
            for tc in candidates['items']:
                with ui.row().classes('items-center gap-2 w-full no-wrap'):
                    ui.label(f'{tc["title"]} · {len(tc["steps"])} paso(s) · {TYPE_LABELS.get(tc["type"], tc["type"])} · '
                             f'{PRIORITY_LABELS.get(tc["priority"], tc["priority"])}').classes('text-sm grow')

                    def use(tc=tc):
                        apply_draft(tc)
                        candidates['items'] = None
                        candidates_view.refresh()
                    ui.button('Usar este', on_click=guard(use)).props('flat dense size=sm color=primary').mark('spec-use-candidate')
            ui.button('Descartar todos', on_click=lambda: (candidates.__setitem__('items', None), candidates_view.refresh())).props('flat dense')

    @ui.refreshable
    def panel():
        assistant_panel(profile, thread=thread, memory=memory, candidates=candidates_view)
    with ui.row().classes('w-full justify-end'):
        assistant_memory_button(memory, thread, panel.refresh, mark='spec-assistant-menu')
    panel()
