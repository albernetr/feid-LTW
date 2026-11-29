"""The v1 hosts the workbench, which lives in `feid_quality.entrypoints.web.materialization.workbench` (E6.2b-2b):
this module supplies what the screen asks of its host (`WorkbenchHost`) — environments and secrets (so sending a
request or a browser test and turning it into a saved step; the browser recorder), the response tools, the batch,
the agent protocol and model assistant, the screen captures, the conversation tab (E6.2b-2d: the v1 conversation
drawn inside the tab, its panels in the inspector) and saving and running flows and suites (E6.2b-2e, with the v1
checks) — and mounts its routes. `/cases`, `/ui-cases` and `/chat` open it focused on one kind; the flow and suite
editors (`/suites/edit`, `/suite-groups/edit`) open their tab; `/workspace` and `/lab` redirect to it. Everything
here disappears with `app/`."""
import datetime as dt
import json
import os
from contextlib import contextmanager
from urllib.parse import urlencode

from nicegui import run, ui

from feid_quality.entrypoints.web.materialization.workbench import drafts, screen
from feid_quality.entrypoints.web.materialization.workbench.host import Extension, set_host

from .. import agent, automation, core, llm, v2_bridge, workspace as ws
from feid_quality.modules.execution.infrastructure import recorder
from feid_quality.entrypoints.web.exploration import chat as chat_page
from feid_quality.entrypoints.web.materialization import workflows_list as suites_page
from .common import (capture_screenshot, confirm, current_user_id, frame, guard, protected_page, show_run,
                     start_screen_recording, stop_screen_recording)
from feid_quality.entrypoints.web.materialization.widgets import assertion_rows, kv_rows, status_chip

BATCH_MODES = {'exact': 'Respuesta exacta (ignorando campos volátiles)', 'structure': 'Solo estructura (JSON Schema)',
               'status': 'Solo código HTTP'}


def _names(case):
    return [n for n in core.find_unresolved(case['path'], case['headers'], case['query'], case['body'])
            if not n.startswith(('secret:', '@'))]


def _persistent_env(project_id, draft, env):
    if draft.get('env_id'):
        return core.environment_for_project(core.get('environments', draft['env_id']), project_id)
    return core.ensure_environment_for_url(project_id, env['base_url'] + '/')[0]


# --------------------------------------------------------------------------- batch

def _render_batch(context):
    """The same request with several inputs; the batch can be saved as a flow of the active project."""
    state = {'rows': [{'name': 'fila 1', 'values': {}}], 'results': {}}
    ui.label('Misma petición con distintas entradas').classes('font-medium')
    ui.label('Escribe {{variables}} en la petición (p. ej. /api/users/{{id}}) y define un valor por fila.') \
        .classes('text-xs text-gray-500')

    @ui.refreshable
    def rows_view():
        try:
            case, _ = ws.build_case(context.draft())
        except ValueError as exc:
            ui.label(f'Define primero la petición: {exc}').classes('text-amber-700 text-sm')
            return
        names = _names(case)
        if not names:
            ui.label('La petición no tiene {{variables}} todavía.').classes('text-amber-700 text-sm')
            return
        for index, row_ in enumerate(state['rows']):
            with ui.row().classes('w-full items-center gap-1 no-wrap'):
                ui.input('Nombre', value=row_['name']).props('outlined dense').classes('w-28') \
                    .on_value_change(lambda e, r=row_: r.__setitem__('name', e.value))
                for name in names:
                    ui.input(name, value=str(row_['values'].get(name, ''))).props('outlined dense').classes('grow') \
                        .on_value_change(lambda e, r=row_, n=name: r['values'].__setitem__(n, e.value))
                res = state['results'].get(index)
                if res:
                    status_chip(res.get('http_status'), res['status'] == 'error')
                ui.button(icon='close', on_click=lambda _, i=index: (state['rows'].pop(i), state['results'].clear(),
                                                                     rows_view.refresh(), results_view.refresh())) \
                    .props('flat round dense size=sm color=grey')

    @ui.refreshable
    def results_view():
        for index, row_ in enumerate(state['rows']):
            res = state['results'].get(index)
            if not res:
                continue
            with ui.expansion().classes('w-full border rounded mb-1').props('dense') as ex:
                with ex.add_slot('header'):
                    with ui.row().classes('items-center gap-2 w-full no-wrap'):
                        status_chip(res.get('http_status'), res['status'] == 'error')
                        ui.label(row_['name']).classes('font-medium')
                        ui.label(f'{res.get("duration_ms", "—")} ms').classes('text-xs text-gray-500')
                body = (res.get('response') or {}).get('body') or res.get('error') or ''
                ui.code(screen._pretty(body)[:20000], language='json').classes('w-full')
    rows_view()
    with ui.row().classes('gap-1'):
        ui.button('Agregar fila', icon='add', on_click=lambda: (
            state['rows'].append({'name': f'fila {len(state["rows"]) + 1}', 'values': {}}), rows_view.refresh())) \
            .props('flat dense size=sm color=primary no-caps')
        ui.button('Actualizar columnas', icon='refresh', on_click=lambda: rows_view.refresh()).props('flat dense size=sm no-caps')
    paste = ui.textarea('Pegar filas: una por línea, valores separados por coma').props('outlined dense autogrow').classes('w-full')

    def load_pasted():
        case, _ = ws.build_case(context.draft())
        names = _names(case)
        rows = [{'name': f'fila {i}', 'values': dict(zip(names, [p.strip() for p in line.split(',')]))}
                for i, line in enumerate((paste.value or '').splitlines(), 1) if line.strip()]
        if not rows:
            raise ValueError('No hay líneas para importar')
        state['rows'][:] = rows
        state['results'].clear()
        rows_view.refresh()
        results_view.refresh()
    ui.button('Cargar filas', icon='content_paste', on_click=guard(load_pasted)).props('flat dense size=sm no-caps')

    async def run_batch():
        base, env = ws.build_case(context.draft())
        names = _names(base)
        if not names:
            raise ValueError('La petición no tiene {{variables}}')
        state['results'].clear()
        for index, row_ in enumerate(state['rows']):
            case = {**base, 'name': row_['name'],
                    'variables': {**base['variables'], **{n: row_['values'].get(n, '') for n in names}}}
            state['results'][index] = await run.io_bound(core.execute_api, case, env, None, False)
        rows_view.refresh()
        results_view.refresh()
    ui.button('Ejecutar lote', icon='play_arrow', on_click=guard(run_batch)).props('color=positive dense no-caps') \
        .mark('wb-batch-run')
    results_view()
    ui.separator()
    suite_name = ui.input('Nombre del flujo', value='Regresión (lote)').props('outlined dense').classes('w-full')
    batch_mode = ui.select(BATCH_MODES, value='exact').props('outlined dense options-dense').classes('w-full')
    batch_ignore = ui.input('Ignorar campos (JSONPath, coma)').props('outlined dense').classes('w-full')

    def save_batch():
        project_id = context.project_id
        if not project_id:
            raise ValueError('Elige un proyecto activo para guardar el lote')
        draft = context.draft()
        base, env = ws.build_case(draft)
        names = _names(base)
        if len(state['results']) != len(state['rows']) or any(r['status'] == 'error' for r in state['results'].values()):
            raise ValueError('Ejecuta el lote completo (sin errores de conexión) antes de guardarlo')
        paths = [p.strip() for p in (batch_ignore.value or '').split(',') if p.strip()]
        rows = [{'name': r['name'], 'variables': {n: r['values'].get(n, '') for n in names},
                 'status': state['results'][i]['http_status'], 'body': state['results'][i]['response']['body']}
                for i, r in enumerate(state['rows'])]
        env_doc = _persistent_env(project_id, draft, env)
        name = (suite_name.value or 'Lote').strip()
        cases = core.dataset_cases({**base, 'name': name}, rows, project_id, batch_mode.value, paths)
        for case in cases:
            core.save('cases', {**case, 'environment_id': env_doc['id']})
        suite = core.save_suite(name, env_doc['id'], [c['id'] for c in cases], project_id)
        context.refresh()
        ui.notify(f'{len(cases)} casos guardados en el flujo «{suite["name"]}»', type='positive')
    ui.button('Guardar lote como flujo', icon='playlist_add_check', on_click=guard(save_batch)) \
        .props('outline dense no-caps')
    ui.label('Se guarda en el proyecto activo.').classes('text-xs text-gray-500')


# --------------------------------------------------------------------------- agent protocol and model assistant

def _failing(run_doc):
    return run_doc is not None and (run_doc['status'] == 'error' or any(not a['passed'] for a in run_doc.get('assertions', [])))


def _import_spec(context, text, import_all, out):
    try:
        spec = json.loads(text)
    except ValueError as exc:
        raise ValueError(f'No es JSON válido: {exc}')
    result = agent.validate_spec(spec)
    out.clear()
    with out:
        for e in result['errors']:
            ui.label(f'✗ {e["path"]}: {e["message"]}').classes('text-sm text-red-700')
        for w in result['warnings']:
            ui.label(f'⚠ {w["path"]}: {w["message"]}').classes('text-sm text-amber-700')
        if result['valid']:
            ui.label('✓ Especificación válida').classes('text-sm text-green-800')
    if not result['valid']:
        return
    if import_all:
        if not context.project_id:
            raise ValueError('Elige un proyecto activo para importar')
        imported = agent.import_spec(spec, context.project_id)
        context.refresh()
        ui.notify(f'Importado: {len(imported["cases"])} caso(s), {len(imported["suites"])} suite(s), '
                  f'{len(imported["environments"])} ambiente(s)', type='positive')
        return
    environments = spec.get('environments') or []
    wanted = spec['cases'][0].get('environment') or spec.get('default_environment') or (environments[0]['name'] if environments else None)
    environment = next((e for e in environments if e['name'] == wanted), None)
    context.load(ws.draft_from_spec_case(spec['cases'][0], environment))
    ui.notify('Primer caso abierto en una pestaña nueva', type='positive')


def _render_agent(context):
    base = f'http://127.0.0.1:{os.environ.get("LTW_PORT", "8080")}'
    ui.label('Protocolo para agentes').classes('font-medium')
    ui.label('Otro agente puede entregar casos en formato ltw.spec/1 y recibir los fallos como ltw.failure/1, con todo '
             'lo necesario para ir directo al código.').classes('text-xs text-gray-500')
    run_doc = context.run()
    with ui.expansion('Brief del último fallo', icon='bug_report', value=_failing(run_doc)).classes('w-full border rounded'):
        if not _failing(run_doc):
            ui.label('Cuando una petición con pruebas falle, aquí aparece el brief listo para pasárselo a un agente.') \
                .classes('text-xs text-gray-500')
        else:
            brief = agent.failure_from_run(run_doc)
            ui.label(f'{brief["title"]} · {brief["diagnosis"]["category"]}').classes('text-sm font-medium')
            with ui.row().classes('gap-1'):
                ui.button('Copiar brief (Markdown)', icon='content_copy', on_click=lambda: (
                    ui.clipboard.write(brief['brief_markdown']), ui.notify('Brief copiado', type='positive'))) \
                    .props('dense size=sm no-caps')
                ui.button('Descargar failure.json', icon='download', on_click=lambda: ui.download(
                    json.dumps(brief, indent=2, ensure_ascii=False).encode('utf-8'), 'failure.ltw.json')) \
                    .props('flat dense size=sm no-caps')
            ui.code(brief['brief_markdown'], language='markdown').classes('w-full').style('max-height:260px;overflow:auto')
    with ui.expansion('Esta petición como especificación', icon='description').classes('w-full border rounded'):
        try:
            spec_text = json.dumps(ws.draft_to_spec(context.draft()), indent=2, ensure_ascii=False)
        except ValueError as exc:
            spec_text = None
            ui.label(f'Completa la petición para exportarla: {exc}').classes('text-xs text-amber-700')
        if spec_text:
            with ui.row().classes('gap-1'):
                ui.button('Copiar', icon='content_copy', on_click=lambda: (
                    ui.clipboard.write(spec_text), ui.notify('Especificación copiada', type='positive'))).props('dense size=sm no-caps')
                ui.button('Descargar', icon='download', on_click=lambda: ui.download(spec_text.encode('utf-8'), 'caso.ltw.json')) \
                    .props('flat dense size=sm no-caps')
            ui.code(spec_text, language='json').classes('w-full').style('max-height:260px;overflow:auto')
    with ui.expansion('Importar una especificación', icon='upload').classes('w-full border rounded'):
        spec_input = ui.textarea('Pega aquí un ltw.spec/1').props('outlined dense autogrow input-class=font-mono').classes('w-full')
        out = ui.column().classes('w-full gap-0')
        with ui.row().classes('gap-1'):
            ui.button('Validar y cargar el primer caso', icon='input',
                      on_click=guard(lambda: _import_spec(context, spec_input.value, False, out))).props('dense size=sm no-caps')
            ui.button('Importar todo al proyecto', icon='playlist_add',
                      on_click=guard(lambda: _import_spec(context, spec_input.value, True, out))).props('outline dense size=sm no-caps')
        ui.label('Se importa en el proyecto activo.').classes('text-xs text-gray-500')
    with ui.expansion('API local y línea de comandos', icon='terminal').classes('w-full border rounded'):
        token = agent.agent_token()
        ui.label('Token (cabecera Authorization: Bearer …)').classes('text-xs text-gray-500')
        with ui.row().classes('items-center gap-1 w-full no-wrap'):
            shown = ui.input(value=token, password=True, password_toggle_button=True).props('outlined dense readonly').classes('grow')
            ui.button(icon='content_copy', on_click=lambda: (ui.clipboard.write(shown.value), ui.notify('Token copiado', type='positive'))) \
                .props('flat round dense size=sm')

            def rotate():
                shown.set_value(agent.rotate_agent_token())
                ui.notify('Token regenerado: el anterior deja de valer', type='warning')
            ui.button(icon='autorenew', on_click=lambda: confirm('El token actual dejará de funcionar. ¿Regenerarlo?', rotate, 'Regenerar')) \
                .props('flat round dense size=sm').tooltip('Regenerar')
        ui.code(f'curl -s -X POST {base}/agent/v1/run \\\n  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \\\n'
                f'  --data @spec.json\n\npython run.py --run spec.json --report report.json --md fallos.md', language='bash').classes('w-full')
        ui.label('Detalle del formato en AGENTS.md. Esquema: GET /agent/v1/schema').classes('text-xs text-gray-500')
    _llm_section(context)


def _llm_section(context):
    """Optional model assistant: explain the last failure, generate cases. Off until a connection works."""
    state_ = {'answer': None, 'generated': None, 'busy': False}
    out = {}

    @ui.refreshable
    def view():
        state = llm.status()
        run_doc = context.run()
        failing = _failing(run_doc)
        with ui.row().classes('items-center gap-2 mt-2'):
            ui.icon('psychology', color='primary' if state['ready'] else 'grey')
            ui.label('Asistente con modelo de lenguaje').classes('font-medium')
            ui.badge(state['summary'], color='positive' if state['ready'] and state['local'] else ('warning' if state['ready'] else 'grey')).props('outline')
        if not state['ready']:
            ui.label(state['problem'] + ' Registra un modelo en «Modelos de IA»: sin conexión el asistente no hace nada.') \
                .classes('text-xs text-amber-700')
            ui.button('Ir a Modelos de IA', icon='smart_toy', on_click=lambda: ui.navigate.to('/models', new_tab=True)) \
                .props('outline dense size=sm no-caps')
            return
        profiles = llm.list_profiles()
        if profiles:
            def pick(event):
                try:
                    llm.activate_profile(event.value)
                except (llm.LLMError, ValueError) as exc:
                    ui.notify(str(exc), type='negative', multi_line=True)
                view.refresh()
            ui.select({p['id']: p['name'] for p in profiles}, value=llm.active_profile_id(), label='Modelo activo') \
                .props('outlined dense').classes('w-full').on_value_change(pick)
        with ui.expansion('Explicar el último fallo', icon='bug_report', value=failing).classes('w-full border rounded'):
            if not failing:
                ui.label('Cuando una petición con pruebas falle, aquí podrás pedirle una explicación al modelo.').classes('text-xs text-gray-500')
            else:
                brief = agent.failure_from_run(run_doc)
                _, user_text = llm.explain_messages(brief)
                with ui.expansion('Ver exactamente lo que se enviará', icon='visibility').classes('w-full border rounded').props('dense'):
                    ui.code(user_text, language='markdown').classes('w-full').style('max-height:200px;overflow:auto')
                ui.button('Explicar con el modelo', icon='auto_awesome', on_click=guard(lambda: explain(brief))) \
                    .props('dense size=sm no-caps').set_enabled(not state_['busy'])
                if state_['answer']:
                    ui.markdown(state_['answer']).classes('w-full text-sm')
                    ui.label('Sugerencia del modelo: contrástala con la evidencia antes de actuar.').classes('text-xs text-gray-500')
        with ui.expansion('Generar casos con el modelo', icon='playlist_add_check').classes('w-full border rounded'):
            description = ui.textarea('Qué quieres probar').props('outlined dense autogrow').classes('w-full')
            modules = {m['id']: m['name'] for m in core.list_items('modules')}
            module_select = ui.select({None: '(sin contrato)', **modules}, value=None, label='Contrato OpenAPI como contexto') \
                .props('outlined dense').classes('w-full')
            ui.button('Generar especificación', icon='auto_awesome', on_click=guard(lambda: generate(description.value, module_select.value))) \
                .props('dense size=sm no-caps').set_enabled(not state_['busy'])
            result = state_['generated']
            if result:
                for e in result['errors']:
                    ui.label(f'✗ {e["path"]}: {e["message"]}').classes('text-sm text-red-700')
                if result['valid']:
                    ui.label(f'✓ Especificación válida (intentos: {result["attempts"]}). Revísala: no se guarda nada hasta que la importes.') \
                        .classes('text-sm text-green-800')
                    text = json.dumps(result['spec'], indent=2, ensure_ascii=False)
                    out['col'] = ui.column().classes('w-full gap-0')
                    with ui.row().classes('gap-1'):
                        ui.button('Cargar el primer caso', icon='input', on_click=guard(lambda: _import_spec(context, text, False, out['col']))) \
                            .props('dense size=sm no-caps')
                        ui.button('Importar todo al proyecto', icon='playlist_add', on_click=guard(lambda: _import_spec(context, text, True, out['col']))) \
                            .props('outline dense size=sm no-caps')
                    ui.code(text, language='json').classes('w-full').style('max-height:260px;overflow:auto')
                else:
                    ui.label('El modelo no logró una especificación válida; esto es lo que devolvió:').classes('text-xs text-gray-500')
                    ui.code(result['raw'][:3000], language='json').classes('w-full').style('max-height:200px;overflow:auto')

    async def explain(brief):
        state_['busy'] = True
        ui.notify('Consultando al modelo…')
        try:
            state_['answer'] = await run.io_bound(llm.explain_failure, brief)
        except llm.LLMError as exc:
            state_['answer'] = None
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state_['busy'] = False
            view.refresh()

    async def generate(text, module_id):
        state_['busy'] = True
        ui.notify('Generando con el modelo… los modelos locales pueden tardar')
        try:
            module = core.get('modules', module_id) if module_id else None
            names = sorted({e['name'] for e in core.list_items('environments')
                            if not context.project_id or e.get('project_id') == context.project_id})
            state_['generated'] = await run.io_bound(llm.generate_spec, text, module, names)
        except llm.LLMError as exc:
            state_['generated'] = None
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state_['busy'] = False
            view.refresh()
    view()


# --------------------------------------------------------------------------- screen captures (toolbar)

def _render_capture(context):
    state = {'recording': False}

    def show(run_doc):
        try:
            show_run(run_doc)
        except RuntimeError:
            pass   # the capture is saved anyway; a refreshed slot cannot open the dialog

    async def screenshot():
        run_doc = await capture_screenshot('.ltw-capture-pane', drafts.title_of(context.draft()), context.project_id)
        ui.notify('Captura guardada', type='positive')
        show(run_doc)

    async def toggle():
        if state['recording']:
            run_doc = await stop_screen_recording(drafts.title_of(context.draft()), context.project_id)
            state['recording'] = False
            buttons.refresh()
            ui.notify('Video guardado', type='positive')
            show(run_doc)
        else:
            await start_screen_recording('.ltw-capture-pane')
            state['recording'] = True
            buttons.refresh()
            ui.notify('Grabando — toca de nuevo para detener', type='info')

    @ui.refreshable
    def buttons():
        ui.button(icon='photo_camera', on_click=guard(screenshot)).props('flat round dense').mark('wb-capture-screenshot') \
            .tooltip('Capturar la pantalla del banco (como evidencia)')
        ui.button(icon='stop_circle' if state['recording'] else 'videocam', on_click=guard(toggle)) \
            .props(f'flat round dense color={"negative" if state["recording"] else ""}').mark('wb-record-video') \
            .tooltip('Detener grabación' if state['recording'] else 'Capturar video (sucesión de fotos) del banco')
    buttons()


# --------------------------------------------------------------------------- conversations (E6.2b-2d)

def _chat_panel(name):
    """A panel of the conversation drawn in the tab (Parámetros, Asistente de IA, Hablale al Asistente)."""
    def render(context):
        panel = (context.state().get('panels') or {}).get(name)
        if panel is None:
            ui.label('Abre la conversación para ver este panel.').classes('text-sm text-gray-500')
            return
        panel()
    return render


# --------------------------------------------------------------------------- collections export (E6.2b-2f)

_ITEM_KIND_LABELS = {'HTTP': 'Petición API', 'UI': 'Prueba UI', 'CONVERSATION': 'Conversación'}


def _pretty(text):
    try:
        return json.dumps(json.loads(text), indent=2, ensure_ascii=False)
    except (TypeError, ValueError):
        return text or ''


def _request_view(kind, request):
    """What the item runs, readable: (kv rows, code text, code language)."""
    if kind == 'UI':
        actions = {k: v['label'] for k, v in automation.STEP_ACTIONS.items()}
        steps = []
        for i, step in enumerate(request.get('steps') or [], 1):
            locator = step.get('locator') or {}
            target = locator.get('name') or locator.get('value') or step.get('url') or ''
            value = step.get('value') or step.get('expected') or ''
            steps.append(f'{i}. {actions.get(step.get("action"), step.get("action"))} {target} {value}'.strip())
        return [('Pasos', str(len(steps)))], '\n'.join(steps), ''
    rows = [('Petición', f'{request.get("method", "GET")} {request.get("url", "")}')]
    if kind == 'CONVERSATION' and request.get('turn'):
        rows.append(('Mensaje', str(request['turn'].get('message', ''))))
    headers = drafts.rows_to_dict(request.get('headers') or [])
    query = drafts.rows_to_dict(request.get('query') or [])
    parts = []
    if headers:
        parts.append('Headers: ' + json.dumps(headers, indent=2, ensure_ascii=False))
    if query:
        parts.append('Query: ' + json.dumps(query, indent=2, ensure_ascii=False))
    if (request.get('body') or '').strip():
        parts.append(_pretty(request['body']))
    if request.get('assertions'):
        rows.append(('Pruebas', '; '.join(agent.describe_rule(r) for r in request['assertions'])))
    return rows, '\n\n'.join(parts), 'json'


def _collection_doc(collection):
    from feid_quality.modules.representation.domain import document_blocks as rd
    blocks = []
    if collection.get('description'):
        blocks.append(rd.text(collection['description']))
    for item in collection.get('items') or []:
        kind = item.get('kind') or 'HTTP'
        blocks.append(rd.heading(item['title'], 2))
        rows, code, language = _request_view(kind, item.get('request') or {})
        rows.insert(0, ('Tipo', _ITEM_KIND_LABELS.get(kind, kind)))
        if item.get('converted_to'):
            rows.append(('Prueba del proyecto', 'sí, se convirtió en una'))
        blocks.append(rd.kv(rows))
        if code:
            blocks.append(rd.code(code, language))
        if item.get('note'):
            blocks.append(rd.text(f'Nota: {item["note"]}'))
        response, summary = item.get('response') or {}, item.get('summary') or {}
        if item.get('pinned') or response:
            status = summary.get('http_status') or summary.get('status') or '—'
            blocks.append(rd.heading('Respuesta fijada', 3))
            blocks.append(rd.kv([('Resultado', str(status)), ('Duración', f'{summary.get("duration_ms", "—")} ms')]
                                + ([('Error', str(summary['error']))] if summary.get('error') else [])))
            if kind == 'UI':
                blocks.append(rd.bullet_list([f'Paso {s.get("index", 0) + 1}: {"pasó" if s.get("passed") else "falló"}'
                                              for s in response.get('steps') or []]))
            elif response.get('body'):
                blocks.append(rd.code(_pretty(response['body'])[:20000], 'json'))
            elif response.get('reply'):
                blocks.append(rd.text(f'Respuesta del bot: {response["reply"]}'))
    meta = f'{"Colección compartida" if collection.get("shared") else "Colección"} · {len(collection.get("items") or [])} elemento(s) · ' \
           f'generado {dt.datetime.now().strftime("%Y-%m-%d %H:%M")}'
    return rd.doc(collection['title'], blocks, meta=meta)


def _stem(title):
    return ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in title).strip('_') or 'coleccion'


def _render_report_defect(context):
    """«Reportar defecto» (E6.4a): with the evidence of the tab's last try, whether it counted or not."""
    from .defects_host import report_from_tab
    ui.button(icon='bug_report', on_click=guard(lambda: report_from_tab(context))) \
        .props('flat round dense color=negative').tooltip('Reportar un defecto con la evidencia de esta pestaña') \
        .mark('wb-report-defect')


# --------------------------------------------------------------------------- the host

def _executed_by(actor_id):
    """Who ran it, as the v1 run history records it (none for the local v1 user)."""
    return None if not actor_id or actor_id == v2_bridge.LOCAL_ACTOR.id else actor_id


class V1WorkbenchHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        project_id = core.get_active_project_id()
        return project_id if project_id and core.get_project(project_id) else None

    def actor_id(self):
        return v2_bridge.current_actor().id

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def projects(self):
        return {p['id']: p['name'] for p in core.list_projects()}

    def environments(self):
        return [{'id': e['id'], 'name': e['name'], 'project_id': e.get('project_id'), 'base_url': e.get('base_url')}
                for e in core.list_items('environments') if e.get('name')]

    def modules(self, project_id):
        return {m['id']: m['name'] for m in core.list_project_items('modules', project_id)}

    def placeholders(self, draft):
        return ws.placeholders(draft)

    def send(self, draft, implementation_id=None, actor_id=None):
        case, env = ws.build_case(draft)
        saved = core.get('cases', implementation_id) if implementation_id else None
        if saved is not None:      # an execution of the saved test: it enters the run history and counts
            env = core.get('environments', saved.get('environment_id') or '') or env
            run_doc = core.execute_api(saved, env, None, True, meta={'executed_by': _executed_by(actor_id)})
        else:
            run_doc = core.execute_api(case, env, None, False)
        return {'run': run_doc, 'result': ws._result_of(run_doc), 'key': ws.request_key(draft),
                'resolved_url': (run_doc.get('request') or {}).get('url'), 'project_id': ws._history_project(draft),
                'counted': saved is not None}

    def render_conversation(self, context):
        chat_page.build(tab={'draft': context.draft(), 'state': context.state()},
                        bench={'saved': context.mark_saved, 'explore': context.explore, 'refresh': context.refresh})

    def run_ui(self, draft, implementation_id=None, actor_id=None):
        env = core.get('environments', draft.get('env_id') or '')
        if env is None:
            raise ValueError('Elige el ambiente donde se ejecuta la prueba')
        saved = core.get('cases', implementation_id) if implementation_id else None
        meta = {'executed_by': _executed_by(actor_id)}
        if saved is not None:
            run_doc = automation.execute_ui(saved, env, meta=meta)
        else:
            case = {'id': None, 'project_id': env.get('project_id') or core.get_active_project_id(), 'type': 'ui',
                    'name': drafts.title_of(draft), 'steps': draft.get('steps') or [],
                    **{k: draft[k] for k in drafts.UI_SETTINGS if k in draft}}
            run_doc = automation.execute_ui(case, env, meta=meta, persist=False)
        try:
            duration = round((dt.datetime.fromisoformat(run_doc['finished_at'])
                              - dt.datetime.fromisoformat(run_doc['started_at'])).total_seconds() * 1000)
        except (KeyError, TypeError, ValueError):
            duration = None
        result = {'status': run_doc.get('status'), 'error': run_doc.get('error'), 'duration_ms': duration,
                  'steps': [{k: s.get(k) for k in ('index', 'action', 'passed')} for s in run_doc.get('steps') or []]}
        return {'run': run_doc, 'result': result, 'counted': saved is not None,
                'project_id': ws._history_project(draft)}

    # ------------------------------------------------------------------ flows and suites (E6.2b-2e)

    def save_composite(self, project_id, draft, saved_id, expected_updated_at):
        kind = drafts.kind_of(draft)
        capability, key = ('materialization.workflows.get', 'workflow') if kind == 'flow' \
            else ('test_design.suites.get', 'suite')
        if saved_id:     # someone else may have changed it while the tab was open
            current = v2_bridge.invoke(capability, {f'{key}_id': saved_id}, project_id=project_id)[key]
            if str(current['updated_at']) != expected_updated_at:
                raise ValueError(f'Otra persona cambió este {drafts.KINDS[kind].lower()} mientras lo editabas: ábrelo de '
                                 'nuevo desde el árbol y vuelve a aplicar tus cambios (o guárdalo como nuevo).')
        table = 'suites' if kind == 'flow' else 'suite_groups'
        created_by = (core.get(table, saved_id) or {}).get('created_by') if saved_id else None
        created_by = created_by or _executed_by(v2_bridge.current_actor().id)
        if kind == 'flow':
            saved = core.save_suite(draft.get('name') or '', draft.get('env_id'), [], project_id, id=saved_id,
                                    on_failure=draft.get('on_failure') or 'continue',
                                    retries=int(draft.get('retries') or 0),
                                    retry_delay_s=float(draft.get('retry_delay_s') or 0),
                                    variables={k: v for k, v in (draft.get('variables') or {}).items() if k.strip()},
                                    seq_start=draft.get('seq_start'), steps=draft.get('steps') or [],
                                    feature_id=draft.get('feature_id'), draws=draft.get('draws') or [],
                                    created_by=created_by)
        else:
            saved = core.save_suite_group(draft.get('name') or '', project_id, draft.get('members') or [],
                                          id=saved_id, on_failure=draft.get('on_failure') or 'continue',
                                          environment_id=draft.get('env_id') or None, created_by=created_by)
        return saved['id']

    def run_composite(self, kind, saved_id, cancel, actor_id=None):
        if kind == 'flow':
            flow = core.get('suites', saved_id)
            if flow is None:
                raise ValueError('El flujo ya no existe')
            return automation.execute_suite(flow, cancel, None, executed_by=_executed_by(actor_id))
        group = core.get('suite_groups', saved_id)
        if group is None:
            raise ValueError('La suite ya no existe')
        return automation.execute_suite_group(group, cancel, None, executed_by=_executed_by(actor_id))

    def cancel_token(self):
        return automation.new_cancel_token()

    def enrich_dialog(self, steps, index, on_close):
        suites_page.enrichment_dialog(steps, index, on_close)

    def export_collection(self, collection, fmt):
        import base64
        import tempfile
        from pathlib import Path
        from feid_quality.modules.representation.infrastructure.renderers import render as report_render
        doc = _collection_doc(collection)
        if fmt == 'md':
            content = report_render.render_markdown(doc).encode('utf-8')
        elif fmt == 'docx':
            content = report_render.render_docx(doc)
        elif fmt == 'pdf':
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / 'c.pdf'
                report_render.render_pdf_from_html(report_render.render_html(doc), target)
                content = target.read_bytes()
        else:
            fmt, content = 'html', report_render.render_html(doc).encode('utf-8')
        return {'filename': f'{_stem(collection["title"])}.{fmt}',
                'content_base64': base64.b64encode(content).decode('ascii')}

    def collection_brief(self, collection):
        from feid_quality.modules.representation.infrastructure.renderers import render as report_render
        return ('Contexto para otro agente: estas peticiones y pruebas se guardaron a mano desde el banco de trabajo '
                'de Local Test Workspace (no son pruebas del proyecto). Cada una trae lo que se envió y, si se fijó, '
                'lo que respondió.\n\n' + report_render.render_markdown(_collection_doc(collection)))

    def features(self, project_id):
        return {f['id']: f['name'] for f in core.list_project_items('features', project_id)}

    def datasets(self, project_id):
        return [{'name': d['name'], 'columns': d.get('columns') or [], 'rows': len(d.get('rows') or [])}
                for d in core.list_project_items('datasets', project_id)]

    def ui_actions(self):
        return automation.STEP_ACTIONS

    def ui_problems(self, steps):
        return automation.validate_steps(steps)

    def normalize_url(self, raw, scheme):
        return core.normalize_url(raw, scheme)

    def browse(self, url):
        recorder.open_browser(url)

    def record(self, url):
        script = recorder.launch_codegen(url)
        if not (script or '').strip():
            raise ValueError('No se generó ninguna grabación')
        return recorder.import_codegen(script)

    def import_codegen(self, script):
        return recorder.import_codegen(script)

    def request_key(self, draft):
        return ws.request_key(draft)

    def history_project(self, draft):
        return ws._history_project(draft)

    def implementation_parts(self, project_id, draft):
        if drafts.kind_of(draft) == 'ui':
            if not (draft.get('name') or '').strip():
                raise ValueError('Ponle un nombre a la prueba UI antes de guardarla')
            problems = automation.validate_steps(draft.get('steps') or [])
            if problems:
                raise ValueError('\n'.join(problems))
            parts = core.case_parts({'type': 'ui', 'name': draft['name'], 'steps': draft['steps'],
                                     'environment_id': draft.get('env_id') or None,
                                     'timeout_ms': int(draft.get('timeout_ms') or 10000),
                                     'record_video': bool(draft.get('record_video')),
                                     'record_step_screenshots': bool(draft.get('record_step_screenshots'))})
            return {k: parts[k] for k in ('title', 'steps', 'environment_id', 'settings')}
        case, env = ws.build_case(draft)
        env_doc = _persistent_env(project_id, draft, env)
        if drafts.kind_of(draft) == 'chat':
            chat = draft.get('chat') or {}
            if any(not (chat.get(k) or '').strip() for k in ('message_path', 'thread_request_path',
                                                             'thread_response_path', 'reply_path')):
                raise ValueError('Completa el mapeo del chat en «Parámetros» antes de guardar la conversación')
            if not (draft.get('name') or '').strip():
                raise ValueError('Ponle un nombre a la conversación antes de guardarla')
            case.update(chat=chat, chat_template=True,
                        **{k: draft.get(k) for k in drafts.CHAT_ATTRIBUTES})
        parts = core.case_parts({**case, 'project_id': project_id, 'environment_id': env_doc['id']})
        return {'title': parts['title'], 'steps': parts['steps'], 'environment_id': parts['environment_id'],
                'attributes': parts['attributes']}

    def environment_for(self, implementation):
        env_id = implementation.get('environment_id') or ''
        if env_id and core.get('environments', env_id) is None:
            env_id = ''
        if not env_id:
            envs = core.list_project_items('environments', implementation['project_id'])
            env_id = envs[0]['id'] if len(envs) == 1 else ''
        return env_id

    def prefill_draft(self, method, path, environment_id, module_id):
        if environment_id and core.get('environments', environment_id) is None:
            environment_id = ''
        draft = {**drafts.new_draft(), 'method': (method or 'GET').upper(), 'url': path or '', 'env_id': environment_id,
                 'module_id': module_id or None}
        operation = next((op for op in (core.get('modules', module_id) or {}).get('operations', [])
                          if op['method'] == draft['method'] and op['path'] == path), None) if module_id else None
        if operation:
            sample = core.sample_request_for_operation(operation)
            if sample['query']:
                draft['query'] = drafts.dict_to_rows(sample['query'])
            if sample['body'] is not None:
                draft['body'] = json.dumps(sample['body'], indent=2, ensure_ascii=False)
        return draft

    def prefill_ui_draft(self, name, url, module_id):
        draft = drafts.new_draft('ui')
        draft.update(name=name or '', module_id=module_id or None)
        if url:
            draft['steps'] = [{'action': 'navigate', 'url': url}]
        envs = core.list_project_items('environments', core.get_active_project_id())
        if len(envs) == 1:
            draft['env_id'] = envs[0]['id']
        return draft

    def connectivity(self, draft):
        env, path = ws.resolve_target(draft)
        return core.check_connectivity(env['base_url'] + path)

    def curl(self, draft):
        case, env = ws.build_case(draft)
        return agent.curl_command(case['method'], env['base_url'].rstrip('/') + case['path'], case['headers'],
                                  case['body'], case['query'])

    def snapshot_assertions(self, http_status, body, mode, ignore):
        return core.snapshot_assertions(http_status, body, mode, ignore)

    def json_paths(self, body):
        try:
            return core.json_paths(json.loads(body))
        except (TypeError, ValueError):
            return []

    def volatile_paths(self, body):
        try:
            return core.suggest_volatile_paths(json.loads(body))
        except (TypeError, ValueError):
            return []

    def diff(self, previous_body, body):
        return ws.diff_bodies(previous_body, body)

    def describe_rule(self, rule):
        return agent.describe_rule(rule)

    def show_run(self, run_doc):
        show_run(run_doc)

    def render_assertions(self, get_rules, get_results, get_paths):
        return assertion_rows(get_rules, get_results, get_paths=get_paths)

    def extensions(self):
        return [Extension('capture', 'Capturas', 'photo_camera', _render_capture, placement='toolbar',
                          kinds=('api', 'ui')),
                Extension('defect', 'Reportar defecto', 'bug_report', _render_report_defect, placement='toolbar',
                          kinds=('api', 'ui')),
                Extension('batch', 'Lote', 'table_rows', _render_batch, kinds=('api',)),
                Extension('agent', 'Agente', 'smart_toy', _render_agent, kinds=('api',)),
                Extension('chat_params', 'Parámetros', 'tune', _chat_panel('params'), kinds=('chat',)),
                Extension('chat_ai', 'Asistente de IA', 'smart_toy', _chat_panel('ai'), placement='assistant',
                          kinds=('chat',)),
                Extension('chat_assistant', 'Hablale al Asistente', 'forum', _chat_panel('assistant'),
                          placement='assistant', kinds=('chat',))]


set_host(V1WorkbenchHost())


@protected_page(screen.ROUTE)
def workbench_route(item: str = '', method: str = '', path: str = '', environment: str = '', module: str = '',
                    focus: str = '', name: str = '', url: str = '', flow: str = '', suite: str = '', new: str = ''):
    screen.workbench_page(item, method, path, environment, module, focus, name, url, flow, suite, new)


def _to_workbench(**params):
    query = urlencode({k: v for k, v in params.items() if v})
    ui.navigate.to(screen.ROUTE + (f'?{query}' if query else ''))


@protected_page('/cases')
def cases_route():
    """Casos API is the workbench focused on API requests (E6.2b-2c)."""
    _to_workbench(focus='api')


@protected_page('/cases/edit')
def case_edit_route(id: str = '', module: str = '', op: int = -1):
    """An API case opens in the focused workbench; «create from an operation» opens a new tab for it."""
    if id:
        _to_workbench(focus='api', item=id)
        return
    operations = (core.get('modules', module) or {}).get('operations', []) if module else []
    if 0 <= op < len(operations):
        _to_workbench(focus='api', method=operations[op]['method'], path=operations[op]['path'], module=module)
        return
    _to_workbench(focus='api')


@protected_page('/suites/edit')
def flow_edit_route(id: str = ''):
    """A flow is a tab of the full workbench (E6.2b-2e); the list of flows (/suites) keeps its batch actions."""
    _to_workbench(flow=id) if id else _to_workbench(new='flow')


@protected_page('/suite-groups/edit')
def suite_edit_route(id: str = ''):
    """A suite is a tab of the full workbench (E6.2b-2e); the list of suites keeps its batch actions."""
    _to_workbench(suite=id) if id else _to_workbench(new='suite')


@protected_page('/chat')
def chat_route(case: str = ''):
    """Conversaciones is the workbench focused on conversations (E6.2b-2d)."""
    _to_workbench(focus='chat', item=case)


@protected_page('/ui-cases')
def ui_cases_route(id: str = '', name: str = '', url: str = ''):
    """Casos UI is the workbench focused on browser tests; a view of a component starts a new one at its route."""
    _to_workbench(focus='ui', item=id, name=name, url=url)


@protected_page('/workspace')
def workspace_redirect(case: str = '', method: str = '', path: str = '', environment: str = '', module: str = ''):
    """The old Workspace is the workbench now (E6.2b-2b): old links keep working."""
    params = {k: v for k, v in (('item', case), ('method', method), ('path', path), ('environment', environment),
                                ('module', module)) if v}
    ui.navigate.to(screen.ROUTE + (f'?{urlencode(params)}' if params else ''))


@protected_page('/lab')
def lab_redirect():
    ui.navigate.to(screen.ROUTE)
