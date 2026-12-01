"""The panels of a requirement's page: the test cases that verify it and how they are doing, its export and the AI
assistant. What the assistant proposes goes into the form for review; nothing is saved on its own."""
from __future__ import annotations

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import guard, local_time
from feid_quality.entrypoints.web.design_system.components.assistant import (
    AssistantIntent, AssistantProfile, assistant_memory_button, assistant_panel)
from feid_quality.entrypoints.web.shared import assistant_memory, report_export, spec_assistant
from feid_quality.entrypoints.web.shared.execution_detail import status_badge

STATUS_LABELS = {'draft': 'Borrador', 'ready': 'Listo', 'automated': 'Automatizado'}
TYPE_LABELS = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
PRIORITY_LABELS = {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'Crítica'}


def test_cases_panel(context):
    requirement = context.requirement
    if not requirement:
        ui.label('Guarda el requisito primero para ligarle casos de prueba.').classes('text-sm text-gray-400')
        return
    coverage = session.invoke('test_design.specifications.coverage', {'requirement_id': requirement['id']},
                              project_id=context.project_id)
    with ui.row().classes('items-center gap-2 w-full'):
        ui.label(f'{coverage["total"]} caso(s) ligado(s)').classes('text-sm font-medium')
        if coverage['automated']:
            ui.badge(f'{coverage["passing"]}/{coverage["automated"]} automatizados pasan',
                     color='positive' if coverage['passing'] == coverage['automated'] else 'negative')
    ui.button('Nuevo caso de prueba desde este requisito', icon='add',
              on_click=lambda: ui.navigate.to(f'/test-specs/edit?story_id={requirement["id"]}')) \
        .props('outline dense color=primary no-caps').mark('requirement-new-test-case')
    for row in coverage['rows']:
        spec, last_run = row['spec'], row['last_run']
        with ui.row().classes('items-center gap-2 w-full no-wrap cursor-pointer hover:bg-gray-50') \
                .on('click', lambda _, sid=spec['id']: ui.navigate.to(f'/test-specs/edit?id={sid}')):
            if last_run:
                status_badge(last_run['status'])
            else:
                ui.badge(STATUS_LABELS.get(spec.get('status'), spec.get('status', 'draft')),
                         color='positive' if spec.get('status') == 'automated' else 'grey')
            ui.label(spec['title']).classes('text-sm text-gray-700 grow truncate')
            if last_run:
                ui.label(local_time(last_run['started_at'])).classes('text-xs text-gray-400')


def export_panel(context):
    report_export.panel(context.project_id, 'story', context.requirement, 'story-export',
                      'Guarda el requisito primero para exportarlo.', 'detallada', viewer='/stories/view')


def assistant_panel_of(context):
    """The assistant: generate a requirement from a description, refine it, or (once saved) propose its test
    cases. What it proposes goes into the form for review; nothing is saved on its own."""
    pid, requirement, form = context.project_id, context.requirement, context.form
    memory = assistant_memory.memory_of(assistant_memory.REQUIREMENT, requirement['id'] if requirement else None, pid)
    thread = memory.load()
    context.assistant = (memory, thread)
    draft_cases = {'items': None}

    def current_item():
        v = form.values()
        a = v['attributes']
        return {'title': v['title'], 'as_a': a.get('as_a', ''), 'i_want': a.get('i_want', ''), 'so_that': a.get('so_that', ''),
                'criteria': v['criteria'],
                'definition_of_ready': [i.get('text', '') for i in a.get('definition_of_ready') or [] if isinstance(i, dict)],
                'definition_of_done': [i.get('text', '') for i in a.get('definition_of_done') or [] if isinstance(i, dict)],
                'business_rules': a.get('business_rules', ''), 'assumptions': a.get('assumptions', ''),
                'risks': a.get('risks', ''), 'out_of_scope': a.get('out_of_scope', '')}

    async def ask(capability, payload):
        return await run.io_bound(session.in_background(capability, payload, project_id=pid))

    def apply_draft(story):
        attributes = {k: story.get(k, '') for k in ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions',
                                                       'risks', 'out_of_scope')}
        for key in ('definition_of_ready', 'definition_of_done'):
            attributes[key] = [{'text': t, 'done': False} for t in (story.get(key) or [])]
        form.apply({'title': story['title'], 'attributes': attributes, 'criteria': story.get('criteria') or []})

    async def generate_cases(text):
        if not requirement:
            raise ValueError('Guarda el requisito primero para poder generar sus casos de prueba.')
        result = await ask('test_design.drafts.generate', {'requirement_id': requirement['id']})
        draft_cases['items'] = result['test_cases']
        draft_cases_view.refresh()
        return f'Generé {len(result["test_cases"])} caso(s) de prueba candidatos: elige cuáles crear, arriba.'

    async def refine(text):
        apply_draft((await ask('test_design.drafts.refine', {'kind': 'requirement', 'item': current_item(),
                                                             'instruction': text}))['draft'])
        return 'Refiné el requisito: revisa los cambios en el formulario y guarda si te sirven.'

    async def generate_story(text):
        apply_draft((await ask('requirements.drafts.generate', {
            'description': text, 'feature_id': form.values()['feature_id'] or None}))['draft'])
        return 'Generé una propuesta: revísala en el formulario y guarda si te sirve.'

    async def chat(text, history):
        item = current_item()
        current = {'title': item['title'], 'as_a': item['as_a'], 'i_want': item['i_want'], 'so_that': item['so_that'],
                   'criteria': [c.get('text', '') for c in item['criteria']]}
        return (await ask('test_design.drafts.reply', {'kind': 'requirement', 'current': current, 'history': list(history),
                                                       'text': text}))['text']

    profile = AssistantProfile(
        name='story',
        placeholder='Genera un requisito, pídele que lo refine o que genere sus casos de prueba…',
        empty_hint='Describe el requisito que quieres, o pídele que refine o enriquezca el del formulario.',
        tooltip=('Genera un requisito desde una descripción, lo refina o, si ya está guardado, propone sus casos de '
                 'prueba. Lo que proponga queda en el formulario para revisar; nunca se guarda solo.'),
        intents=[
            AssistantIntent(keywords=spec_assistant.GENERATE_CASES, handler=generate_cases),
            AssistantIntent(keywords=spec_assistant.REFINE, handler=refine),
            AssistantIntent(keywords=spec_assistant.GENERATE_STORY, handler=generate_story,
                            also_match=lambda text: not form.values()['title'].strip()),
        ],
        fallback=chat,
        catch=(ValueError,),
    )

    @ui.refreshable
    def draft_cases_view():
        if not draft_cases['items']:
            return
        with ui.card().classes('w-full shrink-0 bg-blue-50').props('flat'):
            ui.label(f'{len(draft_cases["items"])} caso(s) de prueba propuestos: revisa y ajusta antes de crear.').classes('font-semibold')
            checks = []
            for tc in draft_cases['items']:
                with ui.column().classes('w-full gap-1 p-2 border rounded bg-white').style('border-color:#e5e7eb'):
                    with ui.row().classes('items-center gap-2 w-full no-wrap'):
                        check = ui.checkbox(value=True).mark('story-draft-case')
                        checks.append((check, tc))
                        ui.input(value=tc['title']).props('outlined dense').classes('grow').mark('story-draft-case-title') \
                            .on_value_change(lambda e, tc=tc: tc.__setitem__('title', e.value))
                    with ui.row().classes('gap-2 w-full ml-8'):
                        ui.select(TYPE_LABELS, value=tc['type']).props('outlined dense').classes('w-40') \
                            .on_value_change(lambda e, tc=tc: tc.__setitem__('type', e.value))
                        ui.select(PRIORITY_LABELS, value=tc['priority']).props('outlined dense').classes('w-32') \
                            .on_value_change(lambda e, tc=tc: tc.__setitem__('priority', e.value))
                    ui.textarea('Precondición', value=tc.get('preconditions', '')).props('outlined dense autogrow').classes('w-full') \
                        .on_value_change(lambda e, tc=tc: tc.__setitem__('preconditions', e.value))
                    for step in tc['steps']:
                        with ui.row().classes('items-start gap-2 w-full no-wrap'):
                            ui.textarea('Paso', value=step.get('action', '')).props('outlined dense autogrow').classes('grow') \
                                .on_value_change(lambda e, step=step: step.__setitem__('action', e.value))
                            ui.textarea('Resultado esperado', value=step.get('expected', '')).props('outlined dense autogrow').classes('grow') \
                                .on_value_change(lambda e, step=step: step.__setitem__('expected', e.value))

            def create_selected():
                chosen = [tc for check, tc in checks if check.value]
                session.invoke('requirements.drafts.save', {'requirement_id': requirement['id'], 'test_cases': chosen,
                                                            'source': 'ai'}, project_id=pid)
                draft_cases['items'] = None
                session.notify_next(f'{len(chosen)} caso(s) de prueba creado(s)', type='positive')
                ui.navigate.to(f'/stories/edit?id={requirement["id"]}')
            with ui.row().classes('gap-2'):
                ui.button('Crear seleccionados', icon='add', on_click=guard(create_selected)).props('dense color=primary').mark('story-create-draft-cases')
                ui.button('Descartar', on_click=lambda: (draft_cases.__setitem__('items', None), draft_cases_view.refresh())).props('flat dense')

    @ui.refreshable
    def panel():
        assistant_panel(profile, thread=thread, memory=memory, candidates=draft_cases_view)
    with ui.row().classes('w-full justify-end'):
        assistant_memory_button(memory, thread, panel.refresh, mark='story-assistant-menu')
    panel()
