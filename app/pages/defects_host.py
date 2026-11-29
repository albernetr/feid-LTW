"""The v1 hosts the defects screen, which lives in `feid_quality.entrypoints.web.defects` (E6.4a, a new context: there
were no defects in the v1). This module supplies what the screen asks of its host (`DefectsHost`) — the
`ltw.failure/1` brief of a run (agent.py), running a saved test again to verify a fix, an execution's detail and
rendering a document — mounts its routes, and offers `report_from_run` / `report_from_tab` to the run detail and the
workbench. Everything here disappears with `app/`."""
import base64
import datetime as dt
import json
import tempfile
from contextlib import contextmanager
from pathlib import Path

from nicegui import ui

from feid_quality.entrypoints.web.defects import screen
from feid_quality.entrypoints.web.defects.host import set_host

from .. import agent, automation, core, v2_bridge, workspace as ws
from .common import frame, protected_page, require_project, show_run


def _executed_by(actor_id):
    return None if not actor_id or actor_id == v2_bridge.LOCAL_ACTOR.id else actor_id


def _excerpt(text, limit=4000):
    text = text or ''
    return text if len(text) <= limit else text[:limit] + f'… ({len(text)} caracteres)'


class V1DefectsHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        project_id = core.get_active_project_id()
        return project_id if project_id and core.get_project(project_id) else None

    def actor_id(self):
        return v2_bridge.current_actor().id

    def actor_name(self, actor_id):
        from .requirements_host import V1RequirementsHost
        return V1RequirementsHost().actor_name(actor_id)

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def require_project(self):
        return require_project()

    def brief_from_run(self, run):
        return agent.failure_from_run(run)

    def brief_from_try(self, draft, result):
        """What was sent and what came back, for a response kept in the history (no run is left of it)."""
        try:
            case, env = ws.build_case(draft)
            url = env['base_url'].rstrip('/') + case['path']
            request = {'method': case['method'], 'url': url, 'headers': case['headers'], 'query': case['query'],
                       'body': case['body']}
        except ValueError:
            request = {'method': draft.get('method'), 'url': draft.get('url')}
        status = result.get('http_status')
        title = f'{draft.get("name") or request["method"]} {request.get("url") or ""} → {status or "sin respuesta"}'
        failed = [a for a in result.get('assertions') or [] if not a.get('passed')]
        lines = [f'# Fallo: {title}', '', f'- Petición: `{request["method"]} {request.get("url")}`',
                 f'- Respuesta: HTTP {status or "—"} en {result.get("duration_ms") or "—"} ms']
        lines += [f'- Falló: {agent.describe_rule(a["rule"])} → {json.dumps(a.get("actual"), ensure_ascii=False)[:200]}'
                  for a in failed]
        if result.get('error'):
            lines.append(f'- Error: {result["error"]}')
        lines += ['', '```', _excerpt(result.get('body') or '', 2000), '```']
        return {'format': agent.FORMAT_FAILURE, 'title': title, 'kind': 'exploration',
                'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'request': request,
                'expected': {'rules': [agent.describe_rule(r) for r in draft.get('assertions') or []],
                             'failed': [{'assertion': agent.describe_rule(a['rule']), 'rule': a['rule'],
                                         'actual': a.get('actual')} for a in failed]},
                'response': {'status': status, 'duration_ms': result.get('duration_ms'),
                             'headers': result.get('headers') or {}, 'body': _excerpt(result.get('body') or '')},
                'error': result.get('error'), 'diagnosis': {}, 'brief_markdown': '\n'.join(lines)}

    def rerun(self, implementation_id, environment_id, actor_id):
        case = core.get('cases', implementation_id)
        if case is None:
            raise ValueError('La prueba que detectó el defecto ya no existe')
        env = core.get('environments', environment_id or '') or core.get('environments', case.get('environment_id') or '')
        if env is None:
            raise ValueError('La prueba no tiene un ambiente donde ejecutarse')
        meta = {'executed_by': _executed_by(actor_id)}
        run = automation.execute_ui(case, env, meta=meta) if case.get('type') == 'ui' \
            else core.execute_api(case, env, None, True, meta=meta)
        return {'execution_id': run['id'], 'status': run.get('status')}

    def show_execution(self, execution_id):
        run = core.get('runs', execution_id)
        if run is None:
            raise ValueError('Esa ejecución ya no está en el historial')
        show_run(run)

    def environments(self, project_id):
        return {e['id']: e['name'] for e in core.list_project_items('environments', project_id)}

    def run_blocking(self, capability_id, payload=None, *, project_id=None):
        from .connectors_host import blocking
        return blocking(capability_id, payload, project_id=project_id)

    def export_document(self, defect, fmt):
        from feid_quality.modules.representation.domain import document_blocks as rd
        from feid_quality.modules.representation.infrastructure.renderers import render as report_render
        brief = defect.get('failure_brief') or {}
        blocks = [rd.kv([('Estado', screen.STATUS_LABELS.get(defect['status'], defect['status'])),
                         ('Severidad', screen.SEVERITY_LABELS.get(defect['severity'], defect['severity'])),
                         ('Prioridad', screen.PRIORITY_LABELS.get(defect['priority'], defect['priority'])),
                         ('Detectado', screen.DETECTION_LABELS.get(defect['detection'].get('kind'), '—'))])]
        if defect.get('description'):
            blocks.append(rd.text(defect['description']))
        values = [(k.replace('_', ' ').capitalize(), str(v)) for k, v in (defect.get('attributes') or {}).items() if v]
        if values:
            blocks += [rd.heading('Detalle', 2), rd.kv(values)]
        if brief:
            blocks.append(rd.heading('Evidencia', 2))
            blocks.append(rd.text(brief.get('title') or ''))
            if brief.get('request'):
                blocks.append(rd.code(json.dumps(brief['request'], indent=2, ensure_ascii=False, default=str), 'json'))
            if brief.get('response'):
                blocks.append(rd.code(str((brief['response'] or {}).get('body') or '')[:20000], 'json'))
        if defect.get('verifications'):
            blocks.append(rd.heading('Verificaciones', 2))
            blocks.append(rd.bullet_list([f'{"Pasó" if v["passed"] else "Falló"} · {str(v["at"])[:16]}'
                                          for v in defect['verifications']]))
        doc = rd.doc(f'{defect.get("code") or ""} {defect["title"]}'.strip(), blocks,
                     meta=f'Defecto · generado {dt.datetime.now().strftime("%Y-%m-%d %H:%M")}')
        if fmt == 'docx':
            content = report_render.render_docx(doc)
        elif fmt == 'pdf':
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / 'd.pdf'
                report_render.render_pdf_from_html(report_render.render_html(doc), target)
                content = target.read_bytes()
        else:
            fmt, content = 'html', report_render.render_html(doc).encode('utf-8')
        stem = defect.get('code') or defect['id'][:8]
        return {'filename': f'{stem}.{fmt}', 'content_base64': base64.b64encode(content).decode('ascii')}


set_host(V1DefectsHost())


# --------------------------------------------------------------------------- where defects are reported from

def report_from_run(run):
    """From an execution's detail: a counted run of a saved test (or a try that left a run behind)."""
    project_id = run.get('project_id') or core.get_active_project_id()
    if not project_id:
        raise ValueError('Elige un proyecto activo para reportar el defecto')
    counted = bool(run.get('case_id')) and core.get('runs', run['id']) is not None
    detection = {'kind': 'EXECUTION' if counted else 'MANUAL', 'execution_id': run['id'] if counted else None,
                 'implementation_id': run.get('case_id') if counted else None, 'workflow_id': run.get('suite_id'),
                 'environment_id': run.get('environment_id')}
    brief = agent.failure_from_run(run)
    screen.report_dialog(project_id=project_id, title=brief.get('title') or run.get('case_name') or '',
                         failure_brief=brief, detection=detection)


def report_from_tab(context):
    """From a workbench tab: its last run if it just ran, or the response loaded from the history."""
    project_id = context.project_id
    if not project_id:
        raise ValueError('Elige un proyecto activo para reportar el defecto')
    draft, run, result = context.draft(), context.run(), context.result()
    source = draft.get('source') or {}
    implementation_id = source.get('id') if source.get('type') == 'implementation' else None
    counted = bool(run) and bool(run.get('implementation_id')) and context.counted()
    detection = {'kind': 'EXECUTION' if counted else ('EXPLORATION' if (run or result) else 'MANUAL'),
                 'execution_id': run['id'] if counted else None, 'record_id': None if counted else context.record(),
                 'implementation_id': implementation_id,
                 'environment_id': (run or {}).get('environment_id') or draft.get('env_id') or None}   # where it ran
    if run:
        source = {'record_id': run['id']} if counted else {'unsaved': run}
        brief = v2_bridge.invoke('execution.failure.get', {**source, 'within_flow': False},
                                 project_id=project_id)['failure']
    elif result:
        brief = V1DefectsHost().brief_from_try(draft, result)
    else:
        brief = {}
    screen.report_dialog(project_id=project_id, title=brief.get('title') or draft.get('name') or '',
                         failure_brief=brief, detection=detection,
                         on_reported=lambda d: ui.notify(f'Defecto {d["code"]} reportado: lo encuentras en «Defectos»',
                                                         type='positive'))


@protected_page(screen.ROUTE)
def defects_route(status: str = 'open'):
    screen.defects_list(status)


@protected_page(f'{screen.ROUTE}/view')
def defect_route(id: str = ''):
    screen.defect_view(id)
