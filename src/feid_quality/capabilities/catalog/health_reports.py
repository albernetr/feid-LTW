"""How one suite or one executable test has done over time (CR-14): as data, as a file, or left to be opened in a tab."""
from __future__ import annotations

import base64
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.representation import api as representation
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .history import MEDIA
from .representation import file_path

reports = representation.health_report


class ReportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['suite', 'case']
    target_id: str = Field(..., max_length=36, description='La suite o el caso ejecutable')
    days: int = Field(14, ge=1, le=365)
    document_key: str | None = Field(None, max_length=128, description='El documento que dice qué secciones lleva')


class ReportOutput(BaseModel):
    data: dict = Field(description='ltw.suite_group_report/1 o ltw.case_report/1')


def _suite(ctx: CapabilityContext, data: ReportInput) -> dict:
    found = test_design.get_suite(ctx.connection, data.target_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Suite inexistente', suite_id=data.target_id)
    members = []
    for member in sorted(found.members, key=lambda m: m.position):
        flow = member.member_type.value == 'WORKFLOW'
        record = (materialization.get_workflow if flow else materialization.get_implementation)(ctx.connection, member.member_id)
        members.append({'type': 'flow' if flow else 'case', 'id': member.member_id, 'name': record.title if record else ''})
    return execution.health_report.of_suite({'id': found.id, 'name': found.title}, members,
                                            execution.list_runs(ctx.connection, ctx.project_id), days=data.days, now=utc_now())


def _case(ctx: CapabilityContext, data: ReportInput) -> dict:
    found = materialization.get_implementation(ctx.connection, data.target_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Caso inexistente', implementation_id=data.target_id)
    case = materialization.case_of(materialization.implementation_data(found))
    request = f'{case.get("method") or ""} {case.get("path") or ""}'.strip() if case.get('type') != 'ui' else ''
    return execution.health_report.of_case({'id': found.id, 'name': found.title, 'request': request},
                                           execution.list_executions(ctx.connection, ctx.project_id), days=data.days,
                                           now=utc_now())


def _report(ctx: CapabilityContext, data: ReportInput) -> dict:
    document = representation.get_document(ctx.connection, ctx.project_id, data.document_key) if data.document_key else None
    figures = (_suite if data.kind == 'suite' else _case)(ctx, data)
    return reports.report(figures, list(document.body) if document else None, document.name if document else '')


def _get(ctx: CapabilityContext, data: ReportInput) -> ReportOutput:
    return ReportOutput(data=_report(ctx, data))


class ExportInput(ReportInput):
    format: Literal['html', 'pdf', 'docx', 'md'] = 'html'


class FileOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str


def _export(ctx: CapabilityContext, data: ExportInput) -> FileOutput:
    report = _report(ctx, data)
    content = representation.export_report(reports.document(report, file_path), data.format)
    stem = re.sub(r'[\\/:*?"<>|]+', '_', report['title'] or 'reporte').replace(' ', '_')
    return FileOutput(filename=f'{stem}.{data.format}', media_type=MEDIA[data.format],
                      content_base64=base64.b64encode(content).decode('ascii'))


class ViewOutput(BaseModel):
    record_id: str
    file: str = Field(description='Abrirlo en /evidence/<record_id>/<file>')


def _view(ctx: CapabilityContext, data: ReportInput) -> ViewOutput:
    content = representation.export_report(reports.document(_report(ctx, data), file_path), 'html')
    return ViewOutput(record_id=data.target_id, file=execution.write_evidence_view(data.target_id, content.decode('utf-8')))


_REF = dict(requires_project=True)
_R = 'representation.health_reports'
CAPABILITIES = [
    Capability(f'{_R}.get', 'Cómo le ha ido a una suite o a un caso ejecutable, como datos.', EffectClass.READ,
               ReportInput, ReportOutput, _get, **_REF),
    Capability(f'{_R}.export', 'El mismo reporte como archivo: html, pdf, docx o md.', EffectClass.READ, ExportInput,
               FileOutput, _export, **_REF),
    Capability(f'{_R}.view', 'Deja el reporte en HTML para abrirlo en una pestaña.', EffectClass.EXECUTE, ReportInput,
               ViewOutput, _view, **_REF),
]
