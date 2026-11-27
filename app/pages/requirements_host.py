"""The v1 hosts the requirements screen, which lives in `feid_quality.entrypoints.web.requirements` (E5.5): this
module supplies what the screen asks of its host (`RequirementsHost`) with the v1's data — functionalities,
people, test cases and their coverage, the AI assistant, import and export — and mounts its routes. Moved here
from the retired `user_stories.py`; everything here disappears with `app/`."""
import base64
import re
from contextlib import contextmanager
from pathlib import Path

from nicegui import run, ui

from feid_quality.entrypoints.web.design_system.components.assistant import AssistantIntent, AssistantProfile, assistant_panel
from feid_quality.entrypoints.web.requirements import screen
from feid_quality.entrypoints.web.requirements.host import Extension, ListAction, set_host

from .. import assistant_memory, core, llm, spec_report, v2_bridge
from .common import (fmt_time, frame, guard, open_evidence_in_new_tab, protected_page, read_upload, render_spec_download,
                     require_project, status_badge)
from .test_case_specs import STATUS_LABELS as SPEC_STATUS_LABELS, TYPE_LABELS as SPEC_TYPE_LABELS

IMPORT_TEXT_EXTENSIONS = ('.md', '.txt', '.csv', '.json')


def _stem(text):
    return re.sub(r'[\\/:*?"<>|]+', '_', text).replace(' ', '_')


def _output_templates(pid):
    return core.visible_templates('output', 'report', pid)


# --------------------------------------------------------------------------- list actions: import and export

def _open_export_matrix_dialog(pid):
    templates = _output_templates(pid)
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label('Exportar matriz de trazabilidad').classes('text-lg font-semibold')
        ui.label('Toda la Especificación del proyecto: Requisitos, Criterios y Casos de prueba, con su estado.').classes('text-sm text-gray-500')
        default_tpl = next((t['id'] for t in templates if 'trazabilidad' in t['name'].lower()), templates[0]['id'] if templates else None)
        template_select = ui.select({t['id']: t['name'] for t in templates}, value=default_tpl, label='Plantilla de salida').props('outlined dense').classes('w-full').mark('matrix-export-template')
        kind_select = ui.select({'html': 'HTML', 'pdf': 'PDF', 'docx': 'Word', 'md': 'Markdown'}, value='html', label='Formato').props('outlined dense').classes('w-full')

        async def do_export():
            data = spec_report.build_test_matrix_report_data(pid, core.get_output_template(template_select.value, pid))
            content = await render_spec_download(data, kind_select.value)
            ui.download(content, f'matriz_trazabilidad.{kind_select.value}')
            dialog.close()
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Exportar', icon='download', on_click=guard(do_export)).props('color=primary').mark('matrix-export-confirm')
    dialog.open()


def _open_import_dialog(pid):
    """Pasted text, a file (.md/.txt/.csv/.json) or an image, and/or a URL, combined into one source for
    generate_from_source(); the result (a story and candidate test cases) is reviewed here before anything is
    saved."""
    source = {'image_b64': None, 'image_media_type': None, 'image_name': None}
    bundle = {'result': None}

    with ui.dialog() as dialog, ui.card().classes('w-full').style('max-width:640px'):
        ui.label('Importar desde texto, archivo, imagen o URL').classes('text-lg font-semibold')
        ui.label('Arma un borrador de requisito y sus casos de prueba; lo revisas acá antes de que se guarde algo.').classes('text-sm text-gray-500')

        text_area = ui.textarea('Texto fuente (pégalo, o cárgalo con el archivo o la URL de abajo)').props('outlined autogrow').classes('w-full').mark('story-import-text')

        async def on_text_file(event):
            # never guard(): on_upload needs the event and guard() never forwards it
            try:
                ext = Path(event.file.name).suffix.lower()
                if ext not in IMPORT_TEXT_EXTENSIONS:
                    raise ValueError(f'Extensión no soportada «{ext or event.file.name}»: usa .md, .txt, .csv o .json')
                raw = await read_upload(event)
                try:
                    text_area.set_value(raw.decode('utf-8'))
                except UnicodeDecodeError as exc:
                    raise ValueError(f'No se pudo leer «{event.file.name}» como texto (¿no es UTF-8?)') from exc
            except Exception as exc:
                ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
        ui.upload(label='Archivo de texto (.md/.txt/.csv/.json)', on_upload=on_text_file, auto_upload=True) \
            .props('flat bordered accept=".md,.txt,.csv,.json"').classes('w-full')

        image_label = ui.label('').classes('text-xs text-gray-500')

        async def on_image(event):
            try:
                raw = await read_upload(event)
                source['image_b64'] = base64.b64encode(raw).decode('ascii')
                source['image_media_type'] = event.file.content_type or 'image/png'
                source['image_name'] = event.file.name
                image_label.set_text(f'Imagen cargada: {event.file.name}')
            except Exception as exc:
                ui.notify(str(exc) or type(exc).__name__, type='negative', multi_line=True)
        ui.upload(label='O una imagen (captura, diagrama, historia escrita a mano)', on_upload=on_image, auto_upload=True) \
            .props('flat bordered accept="image/*"').classes('w-full').mark('story-import-image')

        with ui.row().classes('w-full gap-2 items-center'):
            url_input = ui.input('O una URL').props('outlined dense').classes('grow').mark('story-import-url')

            async def fetch_url():
                text = await run.io_bound(core.fetch_url_text, url_input.value)
                text_area.set_value(text)
                ui.notify('Texto traído de la URL', type='positive')
            ui.button('Traer texto', on_click=guard(fetch_url)).props('outline dense').mark('story-import-fetch-url')

        @ui.refreshable
        def preview_view():
            if not bundle['result']:
                return
            story, cases = bundle['result']['story'], bundle['result']['test_cases']
            with ui.card().classes('w-full bg-blue-50').props('flat'):
                ui.label('Vista previa').classes('font-semibold')
                ui.label(f'Requisito: {story["title"]}').classes('text-sm font-medium')
                for c in story['criteria']:
                    ui.label(f'• {c["text"]}').classes('text-xs text-gray-600 ml-3')
                if cases:
                    ui.label(f'{len(cases)} caso(s) de prueba:').classes('text-sm font-medium mt-2')
                    for tc in cases:
                        ui.label(f'• {tc["title"]}').classes('text-xs text-gray-600 ml-3')

                def confirm_import():
                    saved_story = core.create_user_story(story['title'], pid, story['as_a'], story['i_want'], story['so_that'],
                                                          None, 'medium', story['criteria'], source='import')
                    for tc in cases:
                        core.create_test_case_spec(tc['title'], pid, story_id=saved_story['id'], preconditions=tc['preconditions'],
                                                   steps=tc['steps'], priority=tc['priority'], type=tc['type'], source='import')
                    dialog.close()
                    ui.notify(f'Importado: 1 requisito y {len(cases)} caso(s) de prueba', type='positive')
                    ui.navigate.to(f'{screen.ROUTE}/edit?id={saved_story["id"]}')
                ui.button('Confirmar importación', icon='check', on_click=guard(confirm_import)).props('color=primary').mark('story-import-confirm')
        preview_view()

        async def generate():
            result = await run.io_bound(llm.generate_from_source, text_area.value, source['image_b64'], source['image_media_type'] or 'image/png')
            if not result['valid']:
                raise ValueError('; '.join(result['errors']) or 'El modelo no devolvió una propuesta válida')
            bundle['result'] = result
            preview_view.refresh()
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Generar propuesta', icon='auto_awesome', on_click=guard(generate)).props('color=primary').mark('story-import-generate')
    dialog.open()


# --------------------------------------------------------------------------- extensions of one requirement

def _render_test_cases(context):
    requirement = context.requirement
    if not requirement:
        ui.label('Guarda el requisito primero para ligarle casos de prueba.').classes('text-sm text-gray-400')
        return
    coverage = core.story_coverage(requirement['id'])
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
                ui.badge(SPEC_STATUS_LABELS.get(spec.get('status'), spec.get('status', 'draft')),
                         color='positive' if spec.get('status') == 'automated' else 'grey')
            ui.label(spec['title']).classes('text-sm text-gray-700 grow truncate')
            if last_run:
                ui.label(fmt_time(last_run.get('started_at'))).classes('text-xs text-gray-400')


def _render_export(context):
    requirement = context.requirement
    if not requirement:
        ui.label('Guarda el requisito primero para exportarlo.').classes('text-sm text-gray-400')
        return
    templates = _output_templates(context.project_id)
    if not templates:
        ui.label('No hay plantillas de salida disponibles.').classes('text-sm text-gray-400')
        return
    default_tpl = next((t['id'] for t in templates if 'detallada' in t['name'].lower()), templates[0]['id'])
    choice = ui.select({t['id']: t['name'] for t in templates}, value=default_tpl, label='Plantilla de salida') \
        .props('outlined dense').classes('w-full').mark('story-export-template')

    def data():
        return spec_report.build_story_report_data(core.get_story(requirement['id']), core.get_output_template(choice.value))

    async def preview():
        filename = f'{requirement["id"]}-spec-preview.html'
        (core.ARTIFACTS / filename).write_text(spec_report.render_spec_html(data()), encoding='utf-8')
        open_evidence_in_new_tab(requirement['id'], filename)

    async def download(kind):
        content = await render_spec_download(data(), kind)
        ui.download(content, f'{_stem(requirement["title"])}.{kind}')
        ui.notify('Reporte generado', type='positive')
    ui.button('Vista previa', icon='open_in_new', on_click=guard(preview)).props('flat dense no-caps').classes('w-full') \
        .mark('story-export-preview')
    with ui.row().classes('gap-1 w-full').style('flex-wrap:wrap'):
        for kind, label, icon in (('html', 'HTML', 'download'), ('pdf', 'PDF', 'picture_as_pdf'),
                                  ('docx', 'Word', 'description'), ('md', 'Markdown', 'code')):
            ui.button(label, icon=icon, on_click=guard(lambda kind=kind: download(kind))).props('flat dense no-caps') \
                .mark(f'story-export-{kind}')


def _render_assistant(context):
    """The v1 assistant: generate a requirement from a description, refine it, or (once saved) propose its test
    cases. What it proposes goes into the form for review; nothing is saved on its own."""
    pid, requirement, form = context.project_id, context.requirement, context.form
    memory = assistant_memory.get_adapter()
    thread_key = f'user_story:{requirement["id"] if requirement else "new"}'
    thread = memory.load(thread_key)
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

    def apply_draft(story, errors):
        if not story:
            raise ValueError('; '.join(errors) or 'El modelo no devolvió una historia válida')
        attributes = {k: story.get(k, '') for k in ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions',
                                                       'risks', 'out_of_scope')}
        for key in ('definition_of_ready', 'definition_of_done'):
            attributes[key] = [{'text': t, 'done': False} for t in (story.get(key) or [])]
        form.apply({'title': story['title'], 'attributes': attributes, 'criteria': story.get('criteria') or []})

    async def generate_cases(text):
        if not requirement:
            raise ValueError('Guarda el requisito primero para poder generar sus casos de prueba.')
        envs = core.list_project_items('environments', pid)
        result = await run.io_bound(llm.generate_test_cases, core.get_story(requirement['id']), None, envs[0] if envs else None)
        if not result['valid']:
            raise ValueError('; '.join(result['errors']))
        draft_cases['items'] = result['test_cases']
        draft_cases_view.refresh()
        return f'Generé {len(result["test_cases"])} caso(s) de prueba candidatos: elige cuáles crear, arriba.'

    async def refine(text):
        result = await run.io_bound(llm.refine_spec_item, 'user_story', current_item(), text)
        apply_draft(result['item'], result['errors'])
        return 'Refiné el requisito: revisa los cambios en el formulario y guarda si te sirven.'

    async def generate_story(text):
        feature_id = form.values()['feature_id']
        result = await run.io_bound(llm.generate_user_story, text, core.get('features', feature_id) if feature_id else None)
        apply_draft(result['story'], result['errors'])
        return 'Generé una propuesta: revísala en el formulario y guarda si te sirve.'

    async def chat(text, history):
        item = current_item()
        context_info = {'kind': 'historia de usuario', 'current': {
            'title': item['title'], 'as_a': item['as_a'], 'i_want': item['i_want'], 'so_that': item['so_that'],
            'criteria': [c.get('text', '') for c in item['criteria']]}}
        return await run.io_bound(llm.spec_chat_reply, history, text, context_info)

    profile = AssistantProfile(
        name='story',
        placeholder='Genera un requisito, pídele que lo refine o que genere sus casos de prueba…',
        empty_hint='Describe el requisito que quieres, o pídele que refine o enriquezca el del formulario.',
        tooltip=('Genera un requisito desde una descripción, lo refina o, si ya está guardado, propone sus casos de '
                 'prueba. Lo que proponga queda en el formulario para revisar; nunca se guarda solo.'),
        intents=[
            AssistantIntent(keywords=llm.SPEC_GENERATE_CASES_KEYWORDS, handler=generate_cases),
            AssistantIntent(keywords=llm.SPEC_REFINE_KEYWORDS, handler=refine),
            AssistantIntent(keywords=llm.SPEC_GENERATE_STORY_KEYWORDS, handler=generate_story,
                            also_match=lambda text: not form.values()['title'].strip()),
        ],
        fallback=chat,
        catch=(llm.LLMError, ValueError),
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
                        ui.select(SPEC_TYPE_LABELS, value=tc['type']).props('outlined dense').classes('w-40') \
                            .on_value_change(lambda e, tc=tc: tc.__setitem__('type', e.value))
                        ui.select(core.PRIORITY_LABELS, value=tc['priority']).props('outlined dense').classes('w-32') \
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
                made = 0
                for check, tc in checks:
                    if check.value:
                        core.create_test_case_spec(tc['title'], pid, story_id=requirement['id'], feature_id=requirement.get('feature_id'),
                                                   preconditions=tc['preconditions'], steps=tc['steps'],
                                                   priority=tc['priority'], type=tc['type'], source='ai')
                        made += 1
                draft_cases['items'] = None
                ui.notify(f'{made} caso(s) de prueba creado(s)', type='positive')
                ui.navigate.to(f'{screen.ROUTE}/edit?id={requirement["id"]}')
            with ui.row().classes('gap-2'):
                ui.button('Crear seleccionados', icon='add', on_click=guard(create_selected)).props('dense color=primary').mark('story-create-draft-cases')
                ui.button('Descartar', on_click=lambda: (draft_cases.__setitem__('items', None), draft_cases_view.refresh())).props('flat dense')

    assistant_panel(profile, thread=thread, memory=memory, thread_key=thread_key, candidates=draft_cases_view)


# --------------------------------------------------------------------------- the host

class V1RequirementsHost:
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

    def people(self):
        return [{'id': u['id'], 'name': f'{u.get("first_name", "")} {u.get("last_name", "")}'.strip() or u.get('email') or u['id']}
                for u in core.list_items('users')]

    def actor_name(self, actor_id):
        if actor_id == v2_bridge.LOCAL_ACTOR.id:
            return 'usuario local'
        if actor_id == 'feid-quality':
            return 'sistema'
        if actor_id == 'v1-migration':
            return 'migración de la v1'
        user = core.get('users', actor_id) if actor_id else None
        if not user:
            return actor_id or '—'
        return f'{user.get("first_name", "")} {user.get("last_name", "")}'.strip() or user.get('email') or actor_id

    def field_keys(self):
        return ('linked_test_cases', 'assigned_to')

    def render_field(self, key, context, attributes):
        if key == 'linked_test_cases':
            ui.label(attributes.get('label') or 'Casos de prueba').classes('text-sm text-gray-600')
            _render_test_cases(context)
        elif key == 'assigned_to':
            options = {None: '— Sin asignar —', **{p['id']: p['name'] for p in self.people()}}
            stored = context.form.values()['attributes'].get('assigned_to')
            ui.select(options, value=stored if stored in options else None, label=attributes.get('label') or 'Asignado a') \
                .props('outlined dense').classes('w-full') \
                .on_value_change(lambda e: context.form.set_attribute('assigned_to', e.value))

    def delete_blocker(self, requirement_id):
        linked = [t for t in core.list_items('test_case_specs') if t.get('story_id') == requirement_id]
        if linked:
            return f'No se puede eliminar: tiene {len(linked)} caso(s) de prueba ligado(s). Desvincúlalos primero.'
        return None

    def extensions(self, project_id):
        return [Extension('tests', 'Casos de prueba', 'science', _render_test_cases, unless_placed='linked_test_cases'),
                Extension('export', 'Exportar', 'download', _render_export),
                Extension('assistant', 'Asistente de IA', 'smart_toy', _render_assistant, placement='bottom')]

    def list_actions(self):
        return [ListAction('Importar', 'upload_file', _open_import_dialog, mark='stories-import'),
                ListAction('Exportar matriz', 'table_view', _open_export_matrix_dialog, mark='stories-export-matrix')]


set_host(V1RequirementsHost())


@protected_page(screen.ROUTE)
def requirements_list():
    screen.requirements_list()


@protected_page(f'{screen.ROUTE}/edit')
def requirement_edit(id: str = ''):
    screen.requirement_edit(id)
