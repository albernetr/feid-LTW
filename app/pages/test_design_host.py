"""The v1 hosts the test case screen, which lives in `feid_quality.entrypoints.web.test_design` (E6.1): this module
supplies what the screen asks of its host (`TestDesignHost`) — the editors of how each step is carried out (type,
technical part, a trial run with the v1 engines) and of the linked automated case, materializing a flow, export
and the AI assistant — and mounts its routes. Since E6.2a what those editors produce is the specification's
implementation, saved through `materialization`. Everything here disappears with `app/`."""
import copy
import json
import re
from contextlib import contextmanager

from nicegui import run, ui

from feid_quality.entrypoints.web.design_system.components.assistant import AssistantIntent, AssistantProfile, assistant_panel
from feid_quality.entrypoints.web.test_design import screen
from feid_quality.entrypoints.web.test_design.host import Extension, set_host

from feid_quality.entrypoints.web.shared import assistant_memory as shared_assistant_memory

from .. import automation, core, llm, spec_report, v2_bridge
from .common import (frame, guard, kv_editor, open_evidence_in_new_tab, protected_page, render_spec_download,
                     require_project, show_run)
from feid_quality.entrypoints.web.materialization.widgets import assertion_rows

# v1 vocabulary, still used by the requirements host for the cases it proposes
STATUS_LABELS = {'draft': 'Borrador', 'ready': 'Listo', 'automated': 'Automatizado'}
TYPE_LABELS = {'functional': 'Funcional', 'regression': 'Regresión', 'smoke': 'Smoke', 'exploratory': 'Exploratorio'}
STEP_TYPE_LABELS = {'manual': 'Manual', 'api': 'API', 'ui': 'UI (navegador)'}
_STEP_LOCATOR_LABELS = {'label': 'Etiqueta (label)', 'text': 'Texto', 'role': 'Rol ARIA', 'testid': 'data-testid', 'placeholder': 'Placeholder'}
_STEP_ROLES = ['button', 'link', 'heading', 'textbox', 'checkbox', 'combobox', 'listitem', 'row', 'cell', 'tab', 'dialog', 'img']
_STEP_FIELD_LABELS = {'url': 'URL o ruta', 'value': 'Valor', 'expected': 'Esperado'}


def _stem(text):
    return re.sub(r'[\\/:*?"<>|]+', '_', text).replace(' ', '_')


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
    if not context.specification:
        ui.label('Guarda el caso de prueba primero para exportarlo.').classes('text-sm text-gray-400')
        return
    templates = core.visible_templates('output', 'report', context.project_id)
    if not templates:
        ui.label('No hay plantillas de salida disponibles.').classes('text-sm text-gray-400')
        return
    choice = ui.select({t['id']: t['name'] for t in templates}, value=templates[0]['id'], label='Plantilla de salida') \
        .props('outlined dense').classes('w-full').mark('spec-export-template')

    def data():
        return spec_report.build_test_case_report_data(_v1_spec(context), core.get_output_template(choice.value))

    async def preview():
        spec = context.specification
        filename = f'{spec["id"]}-spec-preview.html'
        (core.ARTIFACTS / filename).write_text(spec_report.render_spec_html(data()), encoding='utf-8')
        open_evidence_in_new_tab(spec['id'], filename)

    async def download(kind):
        content = await render_spec_download(data(), kind)
        ui.download(content, f'{_stem(context.specification["title"])}.{kind}')
        ui.notify('Reporte generado', type='positive')
    ui.button('Vista previa', icon='open_in_new', on_click=guard(preview)).props('flat dense no-caps').classes('w-full') \
        .mark('spec-export-preview')
    with ui.row().classes('gap-1 w-full').style('flex-wrap:wrap'):
        for kind, label, icon in (('html', 'HTML', 'download'), ('pdf', 'PDF', 'picture_as_pdf'),
                                  ('docx', 'Word', 'description'), ('md', 'Markdown', 'code')):
            ui.button(label, icon=icon, on_click=guard(lambda kind=kind: download(kind))).props('flat dense no-caps') \
                .mark(f'spec-export-{kind}')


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
    last_run, automated = core._last_run_for_test_case_spec(spec)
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

    def apply_draft(tc, errors):
        if not tc:
            raise ValueError('; '.join(errors) or 'El modelo no devolvió un caso de prueba válido')
        form.apply({'title': tc['title'], 'preconditions': tc.get('preconditions', ''),
                    'priority': (tc.get('priority') or 'medium').upper(), 'test_type': (tc.get('type') or 'functional').upper(),
                    'steps': [{'action': s.get('action', ''), 'expected': s.get('expected', '')} for s in tc.get('steps') or []]})

    def linked_story():
        requirement_id = form.values()['verifies']['requirement_id']
        return core.get_story(requirement_id) if requirement_id else None

    async def refine(text):
        result = await run.io_bound(llm.refine_spec_item, 'test_case', current_item(), text)
        apply_draft(result['item'], result['errors'])
        return 'Refiné el caso de prueba: revisa los cambios en el formulario y guarda si te sirven.'

    async def generate_candidates(text):
        story = linked_story()
        envs = core.list_project_items('environments', pid)
        result = await run.io_bound(llm.generate_test_cases, story, None if story else [{'text': text}], envs[0] if envs else None)
        if not result['valid']:
            raise ValueError('; '.join(result['errors']))
        candidates['items'] = result['test_cases']
        candidates_view.refresh()
        return f'Generé {len(result["test_cases"])} candidato(s): elige uno abajo para cargarlo en el formulario.'

    async def chat(text, history):
        item = current_item()
        return await run.io_bound(llm.spec_chat_reply, history, text, {'kind': 'caso de prueba', 'current': {
            'title': item['title'], 'preconditions': item['preconditions'], 'steps': item['steps']}})

    async def check_coherence(text):
        verifies = form.values()['verifies']
        story = linked_story()
        if not story or not verifies['criterion_ids']:
            raise ValueError('Para validar coherencia primero elige el requisito que verifica y marca al menos un criterio.')
        criteria = [c for c in story['criteria'] if c['id'] in verifies['criterion_ids']]
        item = current_item()
        return await run.io_bound(llm.check_test_case_coherence, criteria,
                                  {'preconditions': item['preconditions'], 'steps': item['steps']}, text)

    profile = AssistantProfile(
        name='spec',
        placeholder='Genera candidatos, o pídele que refine el caso del formulario…',
        empty_hint='Pídele candidatos (desde el requisito que verifica, o desde una descripción), que refine el caso '
                   'del formulario, o que valide su coherencia con los criterios marcados.',
        tooltip=('Genera candidatos, refina el caso o valida su coherencia con los criterios que verifica. Lo que '
                 'proponga queda en el formulario para revisar antes de guardar.'),
        intents=[
            AssistantIntent(keywords=llm.SPEC_REFINE_KEYWORDS, handler=refine),
            AssistantIntent(keywords=llm.SPEC_COHERENCE_KEYWORDS, handler=check_coherence),
            AssistantIntent(keywords=llm.SPEC_GENERATE_CASES_KEYWORDS, handler=generate_candidates,
                            also_match=lambda text: not form.values()['title'].strip()),
        ],
        fallback=chat,
        catch=(llm.LLMError, ValueError),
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
                        apply_draft(tc, [])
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
        from .requirements_host import V1RequirementsHost
        return V1RequirementsHost().actor_name(actor_id)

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
        return {s['id'] for s in core.list_test_case_specs(project_id) if core._last_run_for_test_case_spec(s)[1]}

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
