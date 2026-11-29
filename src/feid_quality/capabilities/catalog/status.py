"""The executive status report (`ltw.status/1`, CR-2): traffic light, trend, what fails and since when, over the
project's execution history, and the same report as a file (HTML, PDF, Markdown or JSON) through the document
engine. What still lives in the v1 — the observed interfaces and whether the scheduler runs — comes in the input."""
from __future__ import annotations

import base64
import json

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.test_design import api as test_design
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability

report = execution.status_report
rd, charts = representation.blocks, representation.charts


class ObservedModule(BaseModel):
    model_config = ConfigDict(extra='ignore')
    module: str = Field(..., max_length=255)
    drift: int = 0
    unbaselined: int = 0
    company: str = ''
    owner: str = ''


class ReportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    days: int = Field(14, ge=1, le=365)
    notes: str = Field('', max_length=20000)
    title: str = Field('', max_length=255)
    observer: list[ObservedModule] = Field([], description='Los componentes observados (hoy los da la v1)')
    scheduler_running: bool = False


class ReportOutput(BaseModel):
    report: dict = Field(description='El documento ltw.status/1, con `trend_svg` y la `spark_svg` de cada flujo y suite')


def _case_row(i) -> dict:
    technical = i.steps[0].technical if i.steps else {}
    target = f'{technical.get("method", "")} {technical.get("path", "")}'.strip() if i.kind.value == 'HTTP' else ''
    return {'id': i.id, 'name': i.title, 'target': target,
            'owner': ((i.attributes or {}).get('code_hints') or {}).get('owner', '')}


def _collect(ctx: CapabilityContext, data: ReportInput) -> dict:
    project = projects.get_project(ctx.connection, ctx.project_id)
    cases = [_case_row(i) for i in materialization.list_implementations(ctx.connection, ctx.project_id)
             if not materialization.is_own(i)]
    workflows = [{'id': w.id, 'name': w.title, 'steps': len(w.steps)}
                 for w in materialization.list_workflows(ctx.connection, ctx.project_id)]
    suites = [{'id': s.id, 'name': s.title, 'members': len(s.members)}
              for s in test_design.list_suites(ctx.connection, ctx.project_id)]
    found = report.build(
        project={'id': ctx.project_id, 'name': project.name if project else ''}, cases=cases,
        executions=execution.list_executions(ctx.connection, ctx.project_id),
        runs=execution.list_runs(ctx.connection, ctx.project_id), workflows=workflows, suites=suites,
        schedules=execution.list_schedules(ctx.connection, ctx.project_id),
        observer=[m.model_dump() for m in data.observer], scheduler_running=data.scheduler_running,
        days=data.days, notes=data.notes, title=data.title)
    found['trend_svg'] = charts.trend_svg(found['trend'])
    for row in found['suites'] + found['suite_groups']:
        row['spark_svg'] = charts.spark_svg(row['spark'])
    found['summary_text'] = report.summary_text(found)
    return found


def _get(ctx: CapabilityContext, data: ReportInput) -> ReportOutput:
    return ReportOutput(report=_collect(ctx, data))


# --------------------------------------------------------------------------- as a document

def _spark_text(statuses):
    return ', '.join(charts.STATUS_LABEL.get(s, s) for s in statuses) if statuses else '—'


def _status(value):
    return charts.STATUS_LABEL.get(value, 'Sin ejecutar')


def _pct(value):
    return f'{value}%' if value is not None else '—'


def status_blocks(r: dict) -> list:
    """The report as document blocks (the same content the v1 exported)."""
    k, fmt, arrow = r['kpis'], report.when, report.arrow
    blocks = [rd.banner(report.RAG_COLOR[r['rag']['level']], f'Estado general: {r["rag"]["label"]}',
                        [r['headline']] + r['rag']['reasons'])]
    if r.get('notes'):
        blocks += [rd.heading('Comentarios'), rd.text(r['notes'])]
    c = k['cases']
    blocks.append(rd.cards([
        {'value': _pct(k['success_rate']), 'label': 'Tasa de éxito'},
        {'value': arrow(k['delta']), 'label': 'vs. periodo anterior'},
        {'value': f'{k["suites_healthy"]}/{k["suites_total"]}', 'label': 'Flujos sanos'},
        {'value': c['failed'] + c['error'], 'label': 'Casos fallando'},
        {'value': c['never'], 'label': 'Casos sin ejecutar'},
        {'value': k['executions'], 'label': 'Ejecuciones'},
        {'value': f'{k["avg_response_ms"]} ms' if k['avg_response_ms'] is not None else '—', 'label': 'Respuesta media'}]))
    blocks += [rd.heading('Ejecuciones por día'), rd.svg(charts.trend_svg(r['trend'])),
               rd.text('Verde: pasaron · Rojo: fallaron')]
    if r['suites']:
        blocks.append(rd.heading('Flujos'))
        blocks.append(rd.table(['Flujo', 'Último estado', 'Última ejecución', 'Ejec.', 'Éxito', 'Cambio', 'Recientes'],
                               [[s['name'], _status(s['status']), fmt(s['last_run']), s['runs'], _pct(s['success_rate']),
                                 arrow(s['delta']), _spark_text(s['spark'])] for s in r['suites']]))
    if r['suite_groups']:
        blocks.append(rd.heading('Suites'))
        blocks.append(rd.table(['Suite', 'Último estado', 'Última ejecución', 'Ejec.', 'Éxito', 'Cambio', 'Miembros',
                                'Recientes'],
                               [[g['name'], _status(g['status']), fmt(g['last_run']), g['runs'], _pct(g['success_rate']),
                                 arrow(g['delta']), g['members'], _spark_text(g['spark'])] for g in r['suite_groups']]))
    if r['failing']:
        blocks.append(rd.heading('Qué está fallando'))
        blocks.append(rd.table(['Caso', 'Falla desde', 'Seguidas', 'Detalle'],
                               [[f'{f["name"]} ({f["target"]})', fmt(f['since']), f['consecutive_failures'],
                                 f['detail'][:200]] for f in r['failing']]))
    if r['unstable']:
        blocks.append(rd.heading('Casos inestables'))
        blocks.append(rd.text('Pasan y fallan sin que nadie haya cambiado la prueba: candidatos a revisar.'))
        blocks.append(rd.table(['Caso', 'Ejec.', 'Cambios de estado', 'Éxito'],
                               [[u['name'], u['runs'], u['flips'], f'{u["pass_rate"]}%'] for u in r['unstable']]))
    if r['slow']:
        blocks.append(rd.heading('Más lentos'))
        blocks.append(rd.table(['Caso', 'Promedio', 'Máximo', 'Ejec.'],
                               [[s['name'], f'{s["avg_ms"]} ms', f'{s["max_ms"]} ms', s['runs']] for s in r['slow']]))
    o, s = r['observer'], r['schedules']
    blocks.append(rd.heading('Cambios en interfaces observadas'))
    if o['changes']:
        blocks.append(rd.bullet_list([f'{c["module"]}: {c["pending"]} cambio(s) pendiente(s)'
                                      + (f' · responsable: {c["owner"]}' if c['owner'] else '')
                                      + (f' ({c["company"]})' if c['company'] else '') for c in o['changes']]))
    else:
        blocks.append(rd.text(f'Sin cambios pendientes en {o["modules"]} componente(s) observados.'))
    blocks.append(rd.heading('Programaciones'))
    blocks.append(rd.text(f'{s["enabled"]} activa(s) de {s["total"]}; vencidas sin ejecutar: {s["overdue"]}; '
                          f'scheduler {"en marcha" if s["scheduler_running"] else "detenido"}.'))
    blocks.append(rd.text(f'Criterio del semáforo: verde con éxito ≥ {r["thresholds"]["green_at_least"]:.0f}% y sin '
                          f'fallos pendientes; rojo si algún flujo falla o el éxito baja de '
                          f'{r["thresholds"]["red_below"]:.0f}%; ámbar en el resto. Generado por Local Test Workspace · '
                          f'{report.FORMAT}.'))
    return blocks


class ExportInput(ReportInput):
    format: str = Field('html', pattern='^(html|pdf|md|json)$')


class ExportOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str
    rag: str = Field(description='green, amber, red o grey')
    headline: str


_MEDIA = {'html': 'text/html', 'pdf': 'application/pdf', 'md': 'text/markdown', 'json': 'application/json'}


def _export(ctx: CapabilityContext, data: ExportInput) -> ExportOutput:
    found = _collect(ctx, data)
    if data.format == 'json':
        plain = {k: v for k, v in found.items() if k not in ('trend_svg', 'summary_text')}
        for row in plain['suites'] + plain['suite_groups']:
            row.pop('spark_svg', None)
        content = json.dumps(plain, indent=2, ensure_ascii=False).encode('utf-8')
    else:
        title = found['title']
        meta = (f'Proyecto {found["project"]["name"]} · últimos {found["period"]["days"]} días · generado '
                f'{report.when(found["generated_at"])}')
        content = representation.export_document(title, {'body': status_blocks(found)}, data.format, meta=meta)
    stem = f'estatus-{found["project"]["name"]}-{found["generated_at"][:10]}'.replace(' ', '_')
    return ExportOutput(filename=f'{stem}.{data.format}', media_type=_MEDIA[data.format],
                        content_base64=base64.b64encode(content).decode('ascii'), rag=found['rag']['level'],
                        headline=found['headline'])


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.status_report.get', 'El reporte de estatus del proyecto (ltw.status/1): semáforo, tendencia, '
               'qué falla y desde cuándo, inestables y lentos.', EffectClass.READ, ReportInput, ReportOutput, _get,
               **_REF),
    Capability('execution.status_report.export', 'El reporte de estatus como archivo (html, pdf, md o json).',
               EffectClass.READ, ExportInput, ExportOutput, _export, **_REF),
]
