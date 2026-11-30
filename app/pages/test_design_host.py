"""The v1 hosts the test case screen, which lives in `feid_quality.entrypoints.web.test_design` (E6.1): this module
supplies what the screen asks of its host (`TestDesignHost`) — the editors of how each step is carried out (type,
technical part, a trial run with the v1 engines) and of the linked automated case, materializing a flow, export
and the AI assistant — and mounts its routes. Since E6.2a what those editors produce is the specification's
implementation, saved through `materialization`. Everything here disappears with `app/`."""
import copy
import json
from contextlib import contextmanager

from nicegui import run, ui

from feid_quality.entrypoints.web.design_system.components.assistant import AssistantIntent, AssistantProfile, assistant_panel
from feid_quality.entrypoints.web.test_design import screen
from feid_quality.entrypoints.web.test_design.host import Extension, set_host

from feid_quality.entrypoints.web.shared import assistant_memory as shared_assistant_memory
from feid_quality.entrypoints.web.shared import people, spec_assistant, spec_export

from .. import automation, core, v2_bridge
from .common import frame, guard, kv_editor, protected_page, require_project, show_run
from feid_quality.entrypoints.web.materialization.widgets import assertion_rows

TYPE_LABELS = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
STEP_TYPE_LABELS = {'manual': 'Manual', 'api': 'API', 'ui': 'UI (navegador)'}
_STEP_LOCATOR_LABELS = {'label': 'Etiqueta (label)', 'text': 'Texto', 'role': 'Rol ARIA', 'testid': 'data-testid', 'placeholder': 'Placeholder'}
_STEP_ROLES = ['button', 'link', 'heading', 'textbox', 'checkbox', 'combobox', 'listitem', 'row', 'cell', 'tab', 'dialog', 'img']
_STEP_FIELD_LABELS = {'url': 'URL o ruta', 'value': 'Valor', 'expected': 'Esperado'}


# --------------------------------------------------------------------------- the how of a step

def _technical_editor(step_type, technical):
    """The technical part of a step: the same schema and widgets as the executable cases (cases.py for API,
    ui_cases.py for UI)."""
    if step_type == 'manual':
        ui.label('Un paso manual no tiene parte técnica.').classes('text-sm text-gray-400')
        return
    if step_type == 'api':
        technical.setdefault('method', 'GET'); technical.setdefault('path', '')
        technical.setdefault('headers', {}); technical.setdefault('query', {}); technical.setdefault('variables', {})
        technical.setdefault('extract', []); technical.setdefault('assertions', [])
        with ui.row().classes('gap-2 w-full items-start'):
            ui.select(list(core.HTTP_METHODS), value=technical.get('method', 'GET'), label='Método').props('outlined dense').classes('w-32') \
                .mark('spec-step-method').on_value_change(lambda e: technical.__setitem__('method', e.value))
            ui.input('Ruta', value=technical.get('path', '')).props('outlined dense').classes('grow').mark('spec-step-path') \
                .on_value_change(lambda e: technical.__setitem__('path', e.value))
        ui.label('Headers').classes('text-sm font-semibold mt-2'); kv_editor(technical['headers'], 'Header', 'Valor')
        ui.label('Query').classes('text-sm font-semibold mt-2'); kv_editor(technical['query'], 'Parámetro', 'Valor')
        ui.label('Variables').classes('text-sm font-semibold mt-2'); kv_editor(technical['variables'], 'Nombre', 'Valor')
        body_box = ui.textarea('Body JSON (opcional)', value=json.dumps(technical['body'], indent=2, ensure_ascii=False)
                               if technical.get('body') is not None else '').props('outlined autogrow').classes('w-full font-mono mt-2') \
            .mark('spec-step-body')
        body_box.on('blur', lambda: technical.__setitem__('body', json.loads(body_box.value) if (body_box.value or '').strip() else None))
        ui.label('Aserciones').classes('text-sm font-semibold mt-2')
        assertion_rows(lambda: technical['assertions'])
    elif step_type == 'ui':
        technical.setdefault('action', 'click')

        @ui.refreshable
        def action_fields():
            needs = automation.STEP_ACTIONS[technical['action']]['needs']
            if 'locator' in needs:
                spec = technical.setdefault('locator', {'by': 'label', 'value': ''})
                ui.select(_STEP_LOCATOR_LABELS, value=spec.get('by', 'label'), label='Ubicar por') \
                    .props('outlined dense').classes('w-44').on_value_change(
                        lambda e, sp=spec: (sp.clear(), sp.__setitem__('by', e.value), action_fields.refresh()))
                if spec.get('by') == 'role':
                    ui.select(_STEP_ROLES, value=spec.get('role'), label='Rol', with_input=True, new_value_mode='add-unique') \
                        .props('outlined dense').classes('w-36').on_value_change(lambda e, sp=spec: sp.__setitem__('role', e.value))
                    ui.input('Nombre accesible', value=spec.get('value', '')).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, sp=spec: sp.__setitem__('value', e.value))
                else:
                    ui.input('Valor del locator', value=spec.get('value', '')).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, sp=spec: sp.__setitem__('value', e.value))
            for field in ('url', 'value', 'expected'):
                if field in needs:
                    ui.input(_STEP_FIELD_LABELS[field], value=str(technical.get(field, ''))).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, f=field: technical.__setitem__(f, e.value))
        with ui.row().classes('gap-2 w-full items-start'):
            ui.select({k: v['label'] for k, v in automation.STEP_ACTIONS.items()}, value=technical['action'], label='Acción') \
                .props('outlined dense').classes('w-52').mark('spec-step-ui-action').on_value_change(
                    lambda e: (technical.__setitem__('action', e.value), action_fields.refresh()))
            action_fields()


def _render_step_how(context, step):
    how = context.automation.setdefault('steps', {}).setdefault(step['id'], {'type': 'manual', 'technical': {}})
    technical = how.setdefault('technical', {})
    pid = context.project_id
    ui.label('Cómo se ejecuta').classes('text-sm font-semibold')
    type_select = ui.select(STEP_TYPE_LABELS, value=how.get('type') or 'manual', label='Tipo').props('outlined dense') \
        .classes('w-48').mark('spec-step-type')

    @ui.refreshable
    def technical_section():
        _technical_editor(type_select.value, technical)

    def on_type(e):
        how['type'] = e.value
        if e.value == 'manual':
            technical.clear()
        technical_section.refresh()
    type_select.on_value_change(on_type)
    technical_section()

    async def run_step():
        env = core.get('environments', env_select.value) if env_select.value else None
        if env is None:
            raise ValueError('Elige un ambiente para ejecutar')
        if type_select.value == 'api':
            case = {'method': technical.get('method', 'GET'), 'path': technical.get('path', ''),
                    'headers': technical.get('headers', {}), 'query': technical.get('query', {}),
                    'variables': technical.get('variables', {}), 'body': technical.get('body'),
                    'extract': technical.get('extract', []), 'assertions': technical.get('assertions', [])}
        elif type_select.value == 'ui':
            title = context.form.values()['title'] if context.form else ''
            case = {'id': None, 'project_id': pid, 'name': title or 'Paso', 'steps': [technical]}
        else:
            raise ValueError('Un paso manual no se puede ejecutar')
        with ui.dialog() as busy, ui.card():
            ui.spinner(size='lg')
            ui.label('Ejecutando…')
        busy.open()
        try:
            if type_select.value == 'api':
                result = await run.io_bound(core.execute_api, case, env, None, False)
            else:
                result = await run.io_bound(automation.execute_ui, case, env)
        finally:
            busy.close()
        if type_select.value == 'api':
            # the proof materialize_spec_steps_as_flow looks for: the technical part exactly as it passed
            if result.get('status') == 'passed':
                technical['last_run_status'] = 'passed'
                technical['last_run_environment_id'] = env['id']
                technical['last_run_snapshot'] = copy.deepcopy({k: technical.get(k) for k in core.STEP_TECHNICAL_API_KEYS})
            else:
                technical.pop('last_run_status', None)
        show_run(result)

    envs = core.list_project_items('environments', pid)
    if envs:
        with ui.row().classes('gap-2 items-center mt-2'):
            env_select = ui.select({e['id']: e['name'] for e in envs}, label='Ambiente').props('outlined dense').classes('w-48') \
                .mark('spec-step-env')
            ui.button('Ejecutar este paso', icon='play_arrow', on_click=guard(run_step)).props('outline color=positive') \
                .bind_visibility_from(type_select, 'value', lambda v: v in ('api', 'ui')).mark('spec-step-run')


# --------------------------------------------------------------------------- extensions

def _v1_spec(context):
    return core.get_test_case_spec(context.specification['id']) if context.specification else None


def _render_export(context):
    spec_export.panel(context.project_id, 'test_case', context.specification, 'spec-export',
                      'Guarda el caso de prueba primero para exportarlo.')


def _render_automation(context):
    """Whether the specification is automated (derived), and the last run of what automates it."""
    spec = _v1_spec(context)
    if not spec:
        ui.label('Guarda el caso de prueba primero.').classes('text-sm text-gray-400')
        return
    found = core.get_spec_implementation(spec['id'], context.project_id)
    implementation = found['implementation']
    if implementation:
        ui.label(f'Implementación v{implementation["version"]} · implementa la v{implementation["specification_version"]} '
                 f'del caso').classes('text-xs text-gray-500').mark('spec-implementation-version')
        if found['outdated']:
            ui.label(f'El caso ya va en la v{found["specification_version"]}: revisa que sus pasos se sigan ejecutando '
                     'así y guarda para ponerla al día.').classes('text-xs text-amber-700').mark('spec-implementation-outdated')
    row = v2_bridge.invoke('test_design.specifications.coverage', {'specification_id': spec['id']},
                           project_id=context.project_id)['rows'][0]
    last_run, automated = row['last_run'], row['automated']
    if not automated:
        ui.label('Todavía no está automatizado: liga un caso API/UI, o prueba sus pasos API con éxito para que se '
                 'materialice un flujo al guardar.').classes('text-sm text-gray-500')
        return
    ui.label('Automatizado').classes('text-sm font-medium text-positive')
    if last_run:
        ui.label(f'Última corrida: {last_run["status"]} · {str(last_run.get("started_at"))[:16].replace("T", " ")}') \
            .classes('text-xs text-gray-500')
    else:
        ui.label('Sin corridas todavía.').classes('text-xs text-gray-400')


def _render_assistant(context):
    """The v1 assistant: refine the specification, propose candidates (from the verified requirement or a
    description) or check its coherence with the verified criteria. Proposals go into the form; nothing saves."""
    pid, form = context.project_id, context.form
    memory = shared_assistant_memory.adapter()
    thread_key = f'test_case_spec:{context.specification["id"] if context.specification else "new"}'
    thread = memory.load(thread_key)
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
        return await run.io_bound(v2_bridge.background_invoke(capability, payload, project_id=pid))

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
                             f'{core.PRIORITY_LABELS.get(tc["priority"], tc["priority"])}').classes('text-sm grow')

                    def use(tc=tc):
                        apply_draft(tc)
                        candidates['items'] = None
                        candidates_view.refresh()
                    ui.button('Usar este', on_click=guard(use)).props('flat dense size=sm color=primary').mark('spec-use-candidate')
            ui.button('Descartar todos', on_click=lambda: (candidates.__setitem__('items', None), candidates_view.refresh())).props('flat dense')

    assistant_panel(profile, thread=thread, memory=memory, thread_key=thread_key, candidates=candidates_view)


# --------------------------------------------------------------------------- the host

class V1TestDesignHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        return core.get_active_project_id()

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def require_project(self):
        return require_project()

    def features(self, project_id):
        return [{'id': f['id'], 'name': f['name']} for f in core.list_project_items('features', project_id)]

    def actor_name(self, actor_id):
        return people.actor_name(actor_id)

    def load_automation(self, project_id, specification_id):
        if not specification_id:
            return {'linked_case_id': None, 'steps': {}}
        return copy.deepcopy(core._spec_how(core.get_spec_implementation(specification_id, project_id)['implementation']))

    def field_keys(self):
        return ('linked_case_id',)

    def render_field(self, key, context, attributes):
        if key == 'linked_case_id':
            cases = core.list_project_items('cases', context.project_id)
            options = {c['id']: c['name'] for c in cases}
            value = context.automation.get('linked_case_id')
            ui.select(options, value=value if value in options else None, clearable=True,
                      label=attributes.get('label') or 'Caso API/UI automatizado (opcional)') \
                .props('outlined dense').classes('w-full').mark('spec-linked-case') \
                .on_value_change(lambda e: context.automation.__setitem__('linked_case_id', e.value))

    def render_step_how(self, context, step):
        _render_step_how(context, step)

    def step_badge(self, context, step_id):
        how = (context.automation.get('steps') or {}).get(step_id) or {}
        kind = how.get('type') or 'manual'
        if kind == 'manual':
            return None
        proven = kind == 'api' and core._step_is_proven(how.get('technical') or {})
        return f'{STEP_TYPE_LABELS[kind]}{" ✓" if proven else ""}'

    def after_save(self, context, saved):
        state = context.automation
        step_ids = {s['id'] for s in saved['steps']}
        linked = state.get('linked_case_id') or None
        if linked and core.get('cases', linked) is None:
            linked = None
        core.save_spec_implementation(saved['id'], saved['project_id'],
                                      {k: v for k, v in (state.get('steps') or {}).items() if k in step_ids}, linked)
        # a separate, explicit effect (see core.materialize_spec_steps_as_flow): it never breaks the save itself
        try:
            flow = core.materialize_spec_steps_as_flow(core.get_test_case_spec(saved['id']))
        except ValueError as exc:
            ui.notify(f'No se pudo actualizar el flujo generado: {exc}', type='warning')
            return ''
        return f' · flujo «{flow["name"]}» al día' if flow else ''

    def after_delete(self, project_id, specification_id):
        pass   # the specification's implementation is deleted with it (test_design.specifications.delete)

    def automated(self, project_id):
        rows = v2_bridge.invoke('test_design.specifications.coverage', project_id=project_id)['rows']
        return {r['spec']['id'] for r in rows if r['automated']}

    def extensions(self, project_id):
        return [Extension('automation', 'Automatización', 'smart_toy', _render_automation),
                Extension('export', 'Exportar', 'download', _render_export),
                Extension('assistant', 'Asistente de IA', 'auto_awesome', _render_assistant, placement='bottom')]


set_host(V1TestDesignHost())


@protected_page(screen.ROUTE)
def test_specs_list():
    screen.specifications_list()


@protected_page(f'{screen.ROUTE}/edit')
def test_spec_detail(id: str = '', story_id: str = ''):
    screen.specification_edit(id, story_id)
