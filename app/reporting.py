"""What is left of the v1 reporting: the maturity of a component (CR-6), the history reports of one case and of one
suite (CR-24) and the command line of the status report. The executive status report itself moved to the v2
(`execution.status_report`, CR-2)."""
import datetime as dt
import html
import json
import statistics
import sys
from pathlib import Path
from . import core, v2_render
from feid_quality.modules.representation.application import rendering
from feid_quality.modules.representation.domain import document_blocks as rd
from feid_quality.modules.representation.infrastructure.renderers import render as report_render

FORMAT = 'ltw.status/1'
RANGES = (7, 14, 30, 90)
GREEN_RATE, AMBER_RATE = 0.95, 0.80
DECISIVE = ('passed', 'failed', 'error')                      # cancelled / skipped say nothing about health
RAG = {'green': 'VERDE', 'amber': 'ÁMBAR', 'red': 'ROJO', 'grey': 'SIN DATOS'}
RAG_COLOR = {'green': '#16a34a', 'amber': '#d97706', 'red': '#dc2626', 'grey': '#6b7280'}
STATUS_ES = {'passed': 'Pasó', 'failed': 'Falló', 'error': 'Error', 'cancelled': 'Cancelada', 'skipped': 'Omitido'}
STATUS_COLOR = {'passed': '#16a34a', 'failed': '#dc2626', 'error': '#d97706', 'cancelled': '#9ca3af', 'skipped': '#9ca3af'}


def component_maturity(component_id):
    """Nivel de madurez de un Componente, derivado de la estabilidad real de sus Casos (el mismo semáforo
    verde/ámbar/rojo del Resumen ejecutivo) — no una etiqueta manual. El último run decisivo de cada caso
    decide si ese caso cuenta como pasando hoy; el color sale de qué fracción de los casos *con datos* pasa."""
    cases = [c for c in core.list_items('cases') if c.get('module_id') == component_id]
    if not cases:
        return {'rag': 'grey', 'passed': 0, 'with_data': 0, 'total': 0}
    case_ids = {c['id'] for c in cases}
    runs = sorted((r for r in core.list_items('runs') if r.get('type') in ('api', 'ui') and r.get('case_id') in case_ids and r.get('status') in DECISIVE),
                  key=lambda r: r.get('started_at', ''))
    latest = {}
    for run in runs:
        latest[run['case_id']] = run
    passed = sum(1 for r in latest.values() if r['status'] == 'passed')
    with_data = len(latest)
    rate = _rate(passed, with_data)
    rag = 'grey' if rate is None else ('green' if rate >= GREEN_RATE else ('amber' if rate >= AMBER_RATE else 'red'))
    return {'rag': rag, 'passed': passed, 'with_data': with_data, 'total': len(cases)}


def _when(iso):
    try:
        value = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)


def _local_day(moment):
    return moment.astimezone().date()


def _pct(value):
    return None if value is None else round(value * 100, 1)


def _rate(passed, total):
    return None if not total else passed / total


def _failure_text(run):
    for item in run.get('assertions') or []:
        if not item.get('passed'):
            rule = item.get('rule') or {}
            return f'{rule.get("type", "aserción")} {rule.get("path", "")} → obtenido {json.dumps(item.get("actual"), ensure_ascii=False)[:120]}'.replace('  ', ' ')
    return (run.get('error') or '')[:200]


# --------------------------------------------------------------------------- small graphics (moved to the v2, CR-2)

from feid_quality.modules.representation.domain.charts import spark_svg, trend_svg  # noqa: E402,F401


# --------------------------------------------------------------------------- rendering

def _fmt(iso):
    moment = _when(iso)
    return moment.astimezone().strftime('%Y-%m-%d %H:%M') if moment else '—'


def _arrow(delta):
    return '—' if delta is None else (f'▲ +{delta}' if delta > 0 else (f'▼ {delta}' if delta < 0 else '= 0'))


def render_pdf(html_text, destination):
    """Alias de compatibilidad: la implementación real vive en report_render.render_pdf_from_html (motor de
    render único de toda la reportería), para que nadie que ya llame `reporting.render_pdf` deba cambiar."""
    from feid_quality.modules.representation.infrastructure.renderers import render as report_render
    return report_render.render_pdf_from_html(html_text, destination)


# --------------------------------------------------------------------------- reporte de UNA Suite (suite_group)

FORMAT_SUITE_GROUP = 'ltw.suite_group_report/1'

# Reproduce exactamente el orden/contenido del antiguo _suite_group_doc fijo — quien exporta sin elegir
# plantilla (los botones por fila de suite_groups.py) no ve ningún cambio.
DEFAULT_SUITE_GROUP_TEMPLATE_BODY = [{'field': 'suite_status', 'label': 'Estado'}, {'field': 'suite_kpis', 'label': 'Indicadores'},
                                     {'field': 'suite_trend', 'label': 'Ejecuciones por día'}, {'field': 'suite_members', 'label': 'Miembros'}]


def _resolve_suite_group_report_field(field, data):
    if field == 'suite_status':
        return {'kind': 'badge', 'label': STATUS_ES.get(data['status'], 'Sin ejecutar'), 'color': STATUS_COLOR.get(data['status'], '#6b7280')}
    if field == 'suite_kpis':
        return {'kind': 'cards', 'items': [{'value': f'{data["success_rate"]}%' if data['success_rate'] is not None else '—', 'label': 'Tasa de éxito'},
                                           {'value': _arrow(data['delta']), 'label': 'vs. periodo anterior'},
                                           {'value': data['runs'], 'label': 'Ejecuciones'}]}
    if field == 'suite_trend':
        return {'kind': 'trend_svg', 'markup': trend_svg(data['trend']), 'caption': 'Verde: pasaron · Rojo: fallaron'}
    if field == 'suite_members':
        if not data['members']:
            return None
        return {'kind': 'table', 'columns': ['Miembro', 'Tipo', 'Estado'],
                'rows': [[m['name'], 'Flujo' if m['type'] == 'flow' else 'Caso', STATUS_ES.get(m['status'], 'Sin ejecutar')] for m in data['members']]}
    return None


def build_suite_group_report_data(group_id, days=14, now=None, template=None):
    """Agregado histórico de UNA Suite (suite_groups) — mismo espíritu que collect(), acotado a un grupo en
    vez de todo el proyecto. El estado de cada miembro es el de la ÚLTIMA corrida de ESTA Suite (sus propios
    item_runs), no el último run suelto de ese Flujo/Caso en cualquier otro lado — responde "¿qué pasó la
    última vez que se corrió ESTA Suite?", no el estado global del miembro."""
    group = core.get('suite_groups', group_id)
    if group is None:
        raise ValueError('Suite inexistente')
    now = now or dt.datetime.now(dt.timezone.utc)
    start, previous_start = now - dt.timedelta(days=days), now - dt.timedelta(days=2 * days)
    runs = [r for r in core.list_items('runs') if r.get('type') == 'suite_group' and r.get('group_id') == group_id]
    for r in runs:
        r['_t'] = _when(r.get('started_at'))
    runs = sorted((r for r in runs if r['_t']), key=lambda r: r['_t'])
    decisive = [r for r in runs if r['status'] in DECISIVE]
    period = [r for r in decisive if start <= r['_t'] <= now]
    previous = [r for r in decisive if previous_start <= r['_t'] < start]
    rate = _rate(sum(r['status'] == 'passed' for r in period), len(period))
    rate_prev = _rate(sum(r['status'] == 'passed' for r in previous), len(previous))
    last = decisive[-1] if decisive else None

    last_item_runs = {(it.get('type'), it.get('id')): it for it in (last or {}).get('item_runs', [])}
    members = []
    for m in group.get('members') or []:
        item = last_item_runs.get((m['type'], m['id']))
        record = core.get('suites' if m['type'] == 'flow' else 'cases', m['id']) or {}
        members.append({'type': m['type'], 'id': m['id'], 'name': (item or {}).get('name') or record.get('name', ''),
                        'status': item['status'] if item else 'never'})

    trend = []
    for offset in range(days - 1, -1, -1):
        day = _local_day(now) - dt.timedelta(days=offset)
        todays = [r for r in decisive if _local_day(r['_t']) == day]
        ok = sum(r['status'] == 'passed' for r in todays)
        trend.append({'day': day.isoformat(), 'runs': len(todays), 'passed': ok, 'failed': len(todays) - ok, 'success_rate': _pct(_rate(ok, len(todays)))})

    data = {'format': FORMAT_SUITE_GROUP, 'title': group.get('name', ''), 'group_id': group_id, 'generated_at': now.isoformat(),
            'period': {'days': days}, 'status': last['status'] if last else 'never', 'last_run': last['started_at'] if last else None,
            'runs': len(period), 'success_rate': _pct(rate), 'success_rate_previous': _pct(rate_prev),
            'delta': None if rate is None or rate_prev is None else round((rate - rate_prev) * 100, 1),
            'members': members, 'trend': trend}
    body = (template or {}).get('body') or DEFAULT_SUITE_GROUP_TEMPLATE_BODY
    data['template_name'] = (template or {}).get('name') or 'Suite (por defecto)'
    data['sections'] = rendering.build_sections(body, lambda f: _resolve_suite_group_report_field(f, data), None)
    return data


def _suite_group_doc(data):
    meta = f'Últimos {data["period"]["days"]} días · generado {_fmt(data["generated_at"])}'
    return rd.doc(data['title'], rendering.sections_to_blocks(data['sections'], file_path=v2_render.file_path), meta=meta)


def render_suite_group_html(data):
    return report_render.render_html(_suite_group_doc(data))


def render_suite_group_markdown(data):
    return report_render.render_markdown(_suite_group_doc(data))


def render_suite_group_docx(data):
    return report_render.render_docx(_suite_group_doc(data))


# --------------------------------------------------------------------------- reporte de UN Caso (Pruebas: API/UI)

FORMAT_CASE = 'ltw.case_report/1'

# Reproduce exactamente el orden/contenido del antiguo _case_doc fijo — quien exporta sin elegir plantilla
# (los botones por fila de cases.py) no ve ningún cambio.
DEFAULT_CASE_TEMPLATE_BODY = [{'field': 'case_status', 'label': 'Estado'}, {'field': 'case_target', 'label': 'Método y ruta'},
                              {'field': 'case_kpis', 'label': 'Indicadores'}, {'field': 'case_trend', 'label': 'Ejecuciones por día'},
                              {'field': 'case_recent_runs', 'label': 'Corridas recientes'}]


def _resolve_case_report_field(field, data):
    if field == 'case_status':
        return {'kind': 'badge', 'label': STATUS_ES.get(data['status'], 'Sin ejecutar'), 'color': STATUS_COLOR.get(data['status'], '#6b7280')}
    if field == 'case_target':
        return data['target'] or None
    if field == 'case_kpis':
        return {'kind': 'cards', 'items': [{'value': f'{data["success_rate"]}%' if data['success_rate'] is not None else '—', 'label': 'Tasa de éxito'},
                                           {'value': _arrow(data['delta']), 'label': 'vs. periodo anterior'},
                                           {'value': data['runs'], 'label': 'Ejecuciones'},
                                           {'value': f'{data["avg_duration_ms"]} ms' if data['avg_duration_ms'] is not None else '—', 'label': 'Respuesta media'}]}
    if field == 'case_trend':
        return {'kind': 'trend_svg', 'markup': trend_svg(data['trend']), 'caption': 'Verde: pasaron · Rojo: fallaron'}
    if field == 'case_recent_runs':
        if not data['recent']:
            return None
        return {'kind': 'table', 'columns': ['Inicio', 'Estado', 'Duración', 'Detalle'],
                'rows': [[_fmt(r['started_at']), STATUS_ES.get(r['status'], r['status']), f'{r["duration_ms"]} ms' if r['duration_ms'] is not None else '—', r['detail'][:160]]
                         for r in data['recent']]}
    return None


def build_case_report_data(case_id, days=14, now=None, template=None):
    """Agregado histórico de UN Caso (API o UI) — su historial de corridas propio, no una ejecución puntual
    (eso ya lo cubre evidence_report.py). Responde "¿cómo le ha ido a este Caso en el tiempo?"."""
    case = core.get('cases', case_id)
    if case is None:
        raise ValueError('Caso inexistente')
    now = now or dt.datetime.now(dt.timezone.utc)
    start, previous_start = now - dt.timedelta(days=days), now - dt.timedelta(days=2 * days)
    runs = [r for r in core.list_items('runs') if r.get('type') in ('api', 'ui') and r.get('case_id') == case_id]
    for r in runs:
        r['_t'] = _when(r.get('started_at'))
    runs = sorted((r for r in runs if r['_t']), key=lambda r: r['_t'])
    decisive = [r for r in runs if r['status'] in DECISIVE]
    period = [r for r in decisive if start <= r['_t'] <= now]
    previous = [r for r in decisive if previous_start <= r['_t'] < start]
    rate = _rate(sum(r['status'] == 'passed' for r in period), len(period))
    rate_prev = _rate(sum(r['status'] == 'passed' for r in previous), len(previous))
    last = decisive[-1] if decisive else None
    durations = [r['duration_ms'] for r in period if r.get('duration_ms')]

    recent = [{'started_at': r['started_at'], 'status': r['status'], 'duration_ms': r.get('duration_ms'),
              'detail': _failure_text(r) if r['status'] != 'passed' else ''} for r in decisive[-20:]]

    trend = []
    for offset in range(days - 1, -1, -1):
        day = _local_day(now) - dt.timedelta(days=offset)
        todays = [r for r in decisive if _local_day(r['_t']) == day]
        ok = sum(r['status'] == 'passed' for r in todays)
        trend.append({'day': day.isoformat(), 'runs': len(todays), 'passed': ok, 'failed': len(todays) - ok, 'success_rate': _pct(_rate(ok, len(todays)))})

    data = {'format': FORMAT_CASE, 'title': case.get('name', ''), 'case_id': case_id, 'case_type': case.get('type', 'api'),
            'target': f'{case.get("method", "")} {case.get("path", "")}'.strip() if case.get('type', 'api') == 'api' else '',
            'generated_at': now.isoformat(), 'period': {'days': days}, 'status': last['status'] if last else 'never',
            'last_run': last['started_at'] if last else None, 'runs': len(period),
            'success_rate': _pct(rate), 'success_rate_previous': _pct(rate_prev),
            'delta': None if rate is None or rate_prev is None else round((rate - rate_prev) * 100, 1),
            'avg_duration_ms': round(statistics.mean(durations)) if durations else None, 'recent': recent[::-1], 'trend': trend}
    body = (template or {}).get('body') or DEFAULT_CASE_TEMPLATE_BODY
    data['template_name'] = (template or {}).get('name') or 'Caso ejecutable (por defecto)'
    data['sections'] = rendering.build_sections(body, lambda f: _resolve_case_report_field(f, data), None)
    return data


def _case_doc(data):
    meta = f'Últimos {data["period"]["days"]} días · generado {_fmt(data["generated_at"])}'
    return rd.doc(data['title'], rendering.sections_to_blocks(data['sections'], file_path=v2_render.file_path), meta=meta)


def render_case_html(data):
    return report_render.render_html(_case_doc(data))


def render_case_markdown(data):
    return report_render.render_markdown(_case_doc(data))


def render_case_docx(data):
    return report_render.render_docx(_case_doc(data))


# --------------------------------------------------------------------------- command line

def cli(argv):
    """python run.py --status-report salida.html [--project NOMBRE] [--days N] [--notes TEXTO]   (extension decides: .html .md .json .pdf)

    The report itself lives in the v2 (`execution.status_report.export`, CR-2); without --project it is the active
    project's."""
    import base64
    from . import automation, observer, v2_bridge
    args = list(argv)

    def take(flag, default=None):
        if flag in args:
            index = args.index(flag)
            value = args[index + 1] if index + 1 < len(args) else default
            del args[index:index + 2]
            return value
        return default
    destination, project_name, days, notes = take('--status-report'), take('--project'), take('--days', '14'), take('--notes', '')
    if not destination:
        print('Indica el archivo de salida: --status-report reporte.html', file=sys.stderr)
        return 2
    try:
        days = int(days)
        if not 1 <= days <= 365:
            raise ValueError
    except ValueError:
        print('--days debe ser un entero entre 1 y 365', file=sys.stderr)
        return 2
    if project_name:
        match = core.find_project_by_name(project_name)
        if match is None:
            print(f'No existe el proyecto «{project_name}». Disponibles: ' + ', '.join(p['name'] for p in core.list_projects()), file=sys.stderr)
            return 2
        project_id = match['id']
    else:
        project_id = core.get_active_project_id()
        if not project_id or not core.get_project(project_id):
            print('No hay un proyecto activo: indica --project NOMBRE', file=sys.stderr)
            return 2
    kind = Path(destination).suffix.lower().lstrip('.')
    if kind == 'markdown':
        kind = 'md'
    if kind not in ('html', 'pdf', 'md', 'json'):
        print('Formato no reconocido (html, md, json o pdf)', file=sys.stderr)
        return 2
    out = v2_bridge.invoke('execution.status_report.export', {
        'days': days, 'notes': notes or '', 'format': kind, 'scheduler_running': automation.scheduler_active(),
        'observer': observer.module_summaries(project_id)}, project_id=project_id)
    Path(destination).write_bytes(base64.b64decode(out['content_base64']))
    print(f'{RAG[out["rag"]]}: {out["headline"]}\nReporte: {destination}')
    return {'green': 0, 'grey': 0, 'amber': 1, 'red': 1}[out['rag']]
