"""The detail of one entry of the history (CR-1, CR-21): what it sent and received, what it checked, its UI steps, its
evidence and, for a flow or a suite, what it ran — opened from Inicio, Resumen, Historial, Defectos and the bench.
And what can be done with it: the agent brief of a failure, the AI verdict, its evidence as a file (or in a new tab,
or into the team's folder, or into a ticket) and reporting a defect. Everything goes through capabilities."""
from __future__ import annotations

import base64
import json

from nicegui import run, ui

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components import badge, guard, local_time, source_text
from feid_quality.entrypoints.web.shared.failure_explanation import explanation_view
from feid_quality.entrypoints.web.shared.timeline_view import draw_timeline
from feid_quality.platform.files import evidence_folder

from .defect_report import report_dialog

STATUS_LABEL = {'passed': 'Pasó', 'failed': 'Falló', 'error': 'Error', 'cancelled': 'Cancelada', 'skipped': 'Omitido'}
STATUS_TONE = {'passed': 'positive', 'failed': 'negative', 'error': 'warning', 'cancelled': 'neutral', 'skipped': 'neutral'}
EVIDENCE_FILES = (('screenshot', 'Descargar captura', 'image'), ('trace', 'Descargar traza (Playwright)', 'timeline'),
                  ('video', 'Descargar video', 'videocam'))
FORMATS = (('html', 'HTML', 'download'), ('pdf', 'PDF', 'picture_as_pdf'), ('docx', 'Word', 'description'),
           ('md', 'Markdown', 'code'))
FAILED = ('failed', 'error')


def status_badge(status: str | None) -> None:
    badge(STATUS_LABEL.get(status, status or '—'), STATUS_TONE.get(status, 'neutral'))


def evidence_url(record_id: str, filename: str) -> str:
    return f'/evidence/{record_id}/{filename}'


def open_in_new_tab(record_id: str, filename: str, client=None) -> None:
    """window.open instead of navigating: the evidence route serves a file, not a page. `client`: the page resolved
    beforehand, when a refresh in the same handler left the current slot stale."""
    code = f'window.open({json.dumps(evidence_url(record_id, filename))}, "_blank")'
    (client.run_javascript if client is not None else ui.run_javascript)(code)


def _shown(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _stem(record: dict) -> str:
    return ''.join('_' if ch in '\\/:*?"<>|' else ch for ch in (record['name'] or record['id'])).replace(' ', '_')


# --------------------------------------------------------------------------- what it holds

def _children(record: dict, project_id: str) -> None:
    flow = record['kind'] == 'suite'
    with ui.column().classes('w-full gap-1'):
        for entry in record['children']:
            with ui.row().classes('items-center gap-2'):
                status_badge(entry.get('status'))
                if flow:
                    name = (entry.get('alias') + ' · ' if entry.get('alias') else '') + \
                        (entry.get('case_name') or (entry.get('case_id') or '')[:8])
                    ui.label(name + (f' ({entry["environment"]})' if entry.get('environment') else ''))
                    if entry.get('attempts', 1) > 1:
                        ui.label(f'({entry["attempts"]} intentos)').classes('text-gray-500 text-sm')
                else:
                    is_flow = entry.get('type') == 'flow'
                    ui.badge('Flujo' if is_flow else 'Caso', color='deep-orange' if is_flow else 'primary').classes('text-xs')
                    ui.label(entry.get('name') or (entry.get('id') or '')[:8])
                if entry.get('error'):
                    ui.label(entry['error']).classes('text-red-700 text-sm')
                if entry.get('recorded'):
                    ui.button('Ver detalle', on_click=lambda _, r=entry['run_id']: show(project_id, r)).props('flat dense')


def _ui_steps(record: dict) -> None:
    for step in record['steps']:
        with ui.row().classes('items-center gap-2'):
            ui.icon('check_circle' if step.get('passed') else 'cancel', color='positive' if step.get('passed') else 'negative')
            ui.label(f'{step.get("index", 0) + 1}. {step["label"]}')
            if step.get('screenshot'):
                ui.button(icon='photo', on_click=lambda _, f=step['screenshot']: open_in_new_tab(record['id'], f)) \
                    .props('flat round dense size=sm').mark(f'ui-step-screenshot-{step.get("index", 0)}') \
                    .tooltip('Ver captura de este paso')


def _http(record: dict, project_id: str) -> None:
    ui.label(f'HTTP {record["http_status"] or "—"} · {record["duration_ms"] or "—"} ms').classes('text-gray-600')
    sent = record['request']
    if sent:
        ui.label(f'{sent.get("method", "")} {sent.get("url", "")}').classes('font-mono text-sm')
        if sent.get('auth'):
            ui.label(f'Autenticación: {sent["auth"]}').classes('text-sm text-gray-600').mark('detail-auth')
        if sent.get('verify_tls') is False:
            ui.label('⚠ TLS sin verificar: no se comprobó el certificado del servidor').classes(
                'text-sm font-medium text-red-700').mark('detail-tls-unverified')
        hops = (record['response'] or {}).get('redirects') or []
        if hops:     # followed on purpose: never silent
            with ui.column().classes('w-full gap-0 px-2 py-1 rounded').style(
                    'background:var(--ltw-warning-soft);border:1px solid #f59e0b').mark('detail-redirects'):
                ui.label(f'↪ Se siguieron {len(hops)} redirección(es); la respuesta es la del destino final') \
                    .classes('text-sm font-medium text-amber-900')
                for index, hop in enumerate(hops, 1):
                    ui.label(f'{index}. {hop.get("method", "")} {hop.get("url", "")} → {hop.get("status")} → '
                             f'{hop.get("location", "")}').classes('font-mono text-xs')
                ui.label(f'Destino final: {(record["response"] or {}).get("final_url", "")}').classes('font-mono text-xs')
        timeline = (record['response'] or {}).get('timeline') or []
        if timeline:     # where the time went (WB-13)
            with ui.expansion('Tiempos (dónde se fue el tiempo)').classes('w-full').mark('detail-timeline'):
                draw_timeline(timeline)
        for line in record['enriched']:
            ui.label('✎ ' + line).classes('text-sm text-blue-800')
        if sent.get('body') is not None or sent.get('query'):
            with ui.expansion('Petición enviada (lo que salió)').classes('w-full'):
                if sent.get('query'):
                    ui.code(json.dumps(sent['query'], indent=2, ensure_ascii=False), language='json').classes('w-full')
                if sent.get('body') is not None:
                    body = sent['body']
                    ui.code(body if isinstance(body, str) else json.dumps(body, indent=2, ensure_ascii=False),
                            language='json').classes('w-full')
    for item in record['assertions']:
        rule = item['rule']
        with ui.row().classes('items-start gap-2 no-wrap'):
            ui.icon('check_circle' if item['passed'] else 'cancel', color='positive' if item['passed'] else 'negative')
            detail = ' '.join(_shown(rule[k])[:80] for k in ('path', 'name', 'expected') if rule.get(k) not in (None, ''))
            ui.label(f'{item["label"]} {detail}').classes('text-sm')
            if not item['passed']:
                actual = item['actual']
                shown = '\n'.join(actual) if isinstance(actual, list) and all(isinstance(x, str) for x in actual) \
                    else _shown(actual)
                ui.label(f'→ {shown[:400]}').classes('text-sm text-red-700 whitespace-pre-wrap')
    if record['extracted']:
        ui.label('Variables extraídas: ' + ', '.join(record['extracted'])).classes('text-sm text-gray-600')
    _agent_brief_button(record, project_id)
    if record['response']:
        with ui.expansion('Respuesta').classes('w-full'):
            ui.code(str(record['response'].get('body', ''))[:5000], language='json').classes('w-full')


def _agent_brief_button(record: dict, project_id: str) -> None:
    """The failure of an API or a browser test with all its context, ready for an agent to go to the code."""
    if record['status'] in FAILED and record['saved']:
        ui.button('Brief para agente', icon='smart_toy', on_click=guard(lambda: _agent_brief(project_id, record['source']))) \
            .props('outline dense no-caps').tooltip('Fallo con todo el contexto, listo para que un agente vaya al código')


def _evidence(record: dict) -> None:
    files = record['evidence']
    for key, label, icon in EVIDENCE_FILES:
        if not files.get(key):
            continue

        def download(_, name=files[key]):
            try:
                ui.download(evidence_folder.resolve(session.evidence_folder(), record['id'], name))
            except (ValueError, FileNotFoundError) as exc:
                ui.notify(str(exc), type='warning')
        ui.button(label, icon=icon, on_click=download).props('flat dense')
        if key == 'video':
            def save_video(_, name=files[key]):
                try:
                    content = evidence_folder.resolve(session.evidence_folder(), record['id'], name).read_bytes()
                    saved = session.invoke('execution.team_folder.save', {
                        'filename': f'{_stem(record)}.webm', 'content_base64': base64.b64encode(content).decode('ascii')})
                    ui.notify(f'Video guardado en {saved["path"]}', type='positive', multi_line=True)
                except (ValueError, FileNotFoundError) as exc:
                    ui.notify(str(exc), type='warning')
            ui.button('Guardar video en mi carpeta', icon='folder', on_click=save_video).props('flat dense')
    if files.get('screenshot'):
        ui.image(evidence_url(record['id'], files['screenshot'])).classes('w-full border')
    if files.get('video'):
        ui.video(evidence_url(record['id'], files['video'])).classes('w-full border')


# --------------------------------------------------------------------------- what can be done with it

def _agent_brief(project_id: str, source: dict) -> None:
    """The failure as an agent-ready brief (ltw.failure/1)."""
    failure = session.invoke('execution.failure.get', source, project_id=project_id)['failure']
    with ui.dialog() as dialog, ui.card().classes('w-[860px] max-w-full'):
        ui.label('Brief para agente').classes('text-lg font-semibold')
        ui.label(f'{failure["title"]} · diagnóstico (heurístico): {failure["diagnosis"]["category"]}') \
            .classes('text-sm text-gray-600')
        source_text(failure['brief_markdown'], '58vh')
        with ui.row().classes('gap-2'):
            ui.button('Copiar Markdown', icon='content_copy',
                      on_click=lambda: (ui.clipboard.write(failure['brief_markdown']),
                                        ui.notify('Brief copiado', type='positive'))).props('color=primary no-caps')
            ui.button('Descargar failure.json', icon='download',
                      on_click=lambda: ui.download(json.dumps(failure, indent=2, ensure_ascii=False).encode('utf-8'),
                                                   'failure.ltw.json')).props('outline no-caps')
            ui.button('Cerrar', on_click=dialog.close).props('flat')
    dialog.open()


def _verdict(record: dict, project_id: str, state: dict) -> None:
    """The AI's reasoned verdict on an API or UI case run (nothing is stored; it goes into the evidence exported)."""
    criterion = session.invoke('execution.verdict.criterion', record['source'], project_id=project_id)

    async def ask():
        state['busy'] = True
        verdict_view.refresh()
        try:
            answer = await run.io_bound(session.in_background('execution.verdict.ask', record['source'],
                                                              project_id=project_id))
            state['verdict'] = {'passed': answer['passed'], 'reasoning': answer['reasoning']}
        except ValueError as exc:
            ui.notify(str(exc), type='negative', multi_line=True)
        finally:
            state['busy'] = False
            verdict_view.refresh()

    @ui.refreshable
    def verdict_view():
        model = session.invoke('governance.models.status')
        ui.label(f'Criterio del veredicto: {criterion["source"]}').classes('text-xs text-gray-500')
        if state['verdict']:
            passed = state['verdict']['passed']
            with ui.row().classes('items-center gap-2'):
                ui.icon('check_circle' if passed else 'cancel', color='positive' if passed else 'negative')
                ui.label('Pasa' if passed else 'No pasa').classes('font-medium')
            ui.label(state['verdict']['reasoning']).classes('text-sm text-gray-700').mark('run-verdict-reasoning')
        ui.button('Pedir veredicto al modelo', icon='psychology', on_click=guard(ask)) \
            .props('flat dense no-caps').mark('run-ask-verdict').set_enabled(model['ready'] and not state['busy'])
        if not model['ready']:
            ui.label(model['problem']).classes('text-xs text-gray-500')
    verdict_view()


def _evidence_actions(record: dict, project_id: str, state: dict) -> None:
    async def download(fmt):
        found = await run.io_bound(session.in_background(
            'execution.evidence_report.export', {**record['source'], 'format': fmt, 'verdict': state['verdict']},
            project_id=project_id))
        ui.download(base64.b64decode(found['content_base64']), found['filename'])
        ui.notify('Evidencia generada', type='positive')

    async def view_in_tab():
        found = await run.io_bound(session.in_background(
            'execution.evidence_report.view', {**record['source'], 'verdict': state['verdict']},
            project_id=project_id))
        open_in_new_tab(found['record_id'], found['file'])

    async def save_to_folder():
        saved = await run.io_bound(session.in_background(
            'execution.evidence_report.save', {**record['source'], 'format': 'html', 'verdict': state['verdict']},
            project_id=project_id))
        ui.notify(f'Evidencia guardada en {saved["path"]}', type='positive', multi_line=True)

    with ui.row().classes('items-center gap-2'):
        ui.label('Descargar evidencia:').classes('text-sm text-gray-600')
        ui.button('Ver en pestaña nueva', icon='open_in_new', on_click=guard(view_in_tab)) \
            .props('flat dense no-caps').mark('run-view-evidence-tab')
        ui.button('Guardar en mi carpeta', icon='folder', on_click=guard(save_to_folder)) \
            .props('flat dense no-caps').mark('run-save-evidence-folder')
        for fmt, label, icon in FORMATS:
            ui.button(label, icon=icon, on_click=guard(lambda f=fmt: download(f))).props('flat dense no-caps')
        ui.button('Enviar a Jira/Azure DevOps', icon='send',
                  on_click=guard(lambda: _send_to_ticket(record, project_id, state))).props('flat dense no-caps')


def _send_to_ticket(record: dict, project_id: str, state: dict) -> None:
    destinations = session.invoke('execution.evidence_report.destinations', project_id=project_id)['destinations']
    if not destinations:
        ui.notify('No hay integraciones configuradas. Ve a «Integraciones» para agregar una.', type='warning')
        return
    with ui.dialog() as dialog, ui.card().classes('w-96'):
        ui.label('Enviar evidencia a un ticket').classes('text-lg font-semibold')
        target = ui.select({d['id']: f'{d["name"]} ({d["platform"]})' for d in destinations}, value=destinations[0]['id'],
                           label='Integración').props('outlined dense').classes('w-full')
        ticket = ui.input('Ticket (Jira, p. ej. PROJ-123) o work item (Azure DevOps)').props('outlined dense').classes('w-full')
        kind = ui.select({'pdf': 'PDF', 'html': 'HTML', 'docx': 'Word', 'md': 'Markdown'}, value='pdf', label='Formato') \
            .props('outlined dense').classes('w-full')

        async def send():
            ticket_value = (ticket.value or '').strip()
            if not ticket_value:
                raise ValueError('Indica el ticket o work item de destino')
            await run.io_bound(session.in_background(
                'execution.evidence_report.attach',
                {**record['source'], 'format': kind.value, 'verdict': state['verdict'],
                 'destination_id': target.value, 'ticket': ticket_value}, project_id=project_id))
            ui.notify('Evidencia enviada', type='positive')
            dialog.close()
        with ui.row().classes('gap-2 justify-end w-full'):
            ui.button('Cancelar', on_click=dialog.close).props('flat')
            ui.button('Enviar', icon='send', on_click=guard(send)).props('color=primary')
    dialog.open()


def _report_defect(record: dict, project_id: str, dialog) -> None:
    """From the detail, with its failure as the evidence: a counted run of a saved test, or else reported by hand."""
    failure = session.invoke('execution.failure.get', {**record['source'], 'within_flow': False},
                             project_id=project_id)['failure']
    counted = bool(record['implementation_id']) and record['saved']
    detection = {'kind': 'EXECUTION' if counted else 'MANUAL', 'execution_id': record['id'] if counted else None,
                 'implementation_id': record['implementation_id'] if counted else None, 'workflow_id': record['workflow_id'],
                 'environment_id': record['environment_id']}
    dialog.close()
    report_dialog(project_id=project_id, title=failure.get('title') or record['name'], failure_brief=failure,
                  detection=detection)


# --------------------------------------------------------------------------- the dialog

def show(project_id: str, record_id: str | None = None, *, unsaved: dict | None = None) -> None:
    """Opens the detail of an entry of the project's history (`record_id`), or of a run that was never saved
    (`unsaved`: the run as execution.executions.record takes it). ValueError when the entry is no longer there."""
    source = {'record_id': record_id} if record_id else {'unsaved': unsaved}
    record = session.invoke('execution.records.get', source, project_id=project_id)
    record['source'] = source
    state = {'verdict': None, 'busy': False}
    kind = record['kind']
    with ui.dialog() as dialog, ui.card().classes('w-[820px] max-w-full'):
        with ui.row().classes('items-center gap-3'):
            status_badge(record['status'])
            ui.label(record['name']).classes('text-lg font-semibold')
            ui.label(local_time(record['started_at'])).classes('text-gray-500 text-sm')
        if record['executed_by']:
            ui.label(f'Ejecutado por: {record["executed_by_name"]}').classes('text-xs text-gray-500')
        if record['error']:
            ui.label(record['error']).classes('text-red-700 whitespace-pre-wrap')
        if record['draws']:
            used = ' · '.join(f'{d["alias"]} = fila {d["row"]} de «{d["dataset"]}»' for d in record['draws'])
            ui.label('Sorteos: ' + used).classes('text-xs text-gray-500 break-words')
        if kind in ('suite', 'suite_group'):
            _children(record, project_id)
        elif kind == 'ui':
            _ui_steps(record)
            _agent_brief_button(record, project_id)
            _evidence(record)
        elif kind in ('screenshot', 'video'):   # a hand capture: only its media
            _evidence(record)
        else:
            _http(record, project_id)
        if kind in ('api', 'ui'):
            _verdict(record, project_id, state)
            if record['status'] in FAILED:
                with ui.expansion('Explicar el fallo con IA', icon='auto_awesome').classes('w-full border rounded')                         .mark('run-explain'):
                    explanation_view(record['source'], project_id)
        if kind not in ('screenshot', 'video'):
            _evidence_actions(record, project_id, state)
            if record['status'] in FAILED and kind in ('api', 'ui'):
                ui.button('Reportar defecto', icon='bug_report', on_click=guard(lambda: _report_defect(record, project_id, dialog))) \
                    .props('outline dense no-caps color=negative').mark('run-report-defect')
        with ui.row().classes('justify-end w-full'):
            ui.button('Cerrar', on_click=dialog.close).props('flat')
    dialog.open()
