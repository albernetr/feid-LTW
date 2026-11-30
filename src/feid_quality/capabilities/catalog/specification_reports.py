"""The reports of a project's specification (CR-8): one requirement, one test case or the traceability matrix, with the
sections an output document asks for — as data for a screen, as a file, or left to be opened in a tab."""
from __future__ import annotations

import base64
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .history import MEDIA
from .specification_records import Specifications, requirement_record

reports = representation.specification_report


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ReportInput(_Input):
    kind: Literal['story', 'test_case', 'matrix']
    record_id: str | None = Field(None, max_length=36, description='El requisito o el caso de prueba')
    document_key: str | None = Field(None, max_length=128, description='El documento que dice qué secciones lleva')


class ReportOutput(BaseModel):
    data: dict = Field(description='ltw.spec_report/1')


def _file_path(ref: dict) -> str:
    return str(execution.evidence_dir() / f'{ref["id"]}-{ref["filename"]}')


def _report(ctx: CapabilityContext, data: ReportInput) -> dict:
    document = representation.get_document(ctx.connection, ctx.project_id, data.document_key) if data.document_key else None
    layout = {'body': list(document.body) if document else None, 'name': document.name if document else '',
              'generated_at': utc_now().isoformat()}
    specifications = Specifications(ctx.connection, ctx.project_id)
    if data.kind == 'matrix':
        stories = requirements.list_requirements(ctx.connection, ctx.project_id)
        records = [requirement_record(ctx.connection, r) for r in sorted(stories, key=lambda r: r.created_at, reverse=True)]
        rows = [{**row, 'story': record} for record in records for row in specifications.verifying(record['id'])]
        return reports.of_matrix(records, rows, **layout)
    if not data.record_id:
        raise InvalidValue('Indica el requisito o el caso de prueba')
    if data.kind == 'story':
        found = requirements.get_requirement(ctx.connection, data.record_id)
        if found is None or found.project_id != ctx.project_id:
            raise NotFound('Requisito inexistente', requirement_id=data.record_id)
        return reports.of_story(requirement_record(ctx.connection, found), specifications.verifying(found.id), **layout)
    found = test_design.get_specification(ctx.connection, data.record_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Caso de prueba inexistente', specification_id=data.record_id)
    return reports.of_test_case(specifications.record(found), **layout)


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
    content = representation.export_report(reports.document(report, _file_path), data.format)
    stem = re.sub(r'[\\/:*?"<>|]+', '_', report['title']).replace(' ', '_') if data.kind != 'matrix' else 'matriz_trazabilidad'
    return FileOutput(filename=f'{stem}.{data.format}', media_type=MEDIA[data.format],
                      content_base64=base64.b64encode(content).decode('ascii'))


class ViewOutput(BaseModel):
    record_id: str
    file: str = Field(description='Abrirlo en /evidence/<record_id>/<file>')


def _view(ctx: CapabilityContext, data: ReportInput) -> ViewOutput:
    if not data.record_id:
        raise InvalidValue('Indica el requisito o el caso de prueba')
    content = representation.export_report(reports.document(_report(ctx, data), _file_path), 'html')
    return ViewOutput(record_id=data.record_id, file=execution.write_evidence_view(data.record_id, content.decode('utf-8')))


class PreviewInput(_Input):
    applies_to: str = Field('report', max_length=64, description='user_story | test_case | report')
    name: str = Field('', max_length=255)
    body: list = []


class PreviewOutput(BaseModel):
    html: str


def _preview(ctx: CapabilityContext, data: PreviewInput) -> PreviewOutput:
    report = reports.preview(data.applies_to, data.body, data.name, generated_at=utc_now().isoformat())
    return PreviewOutput(html=representation.export_report(reports.document(report, _file_path), 'html').decode('utf-8'))


_REF = dict(requires_project=True)
_R = 'representation.specification_reports'
CAPABILITIES = [
    Capability(f'{_R}.get', 'El reporte de un requisito, de un caso de prueba o la matriz de trazabilidad, como datos.',
               EffectClass.READ, ReportInput, ReportOutput, _get, **_REF),
    Capability(f'{_R}.export', 'El mismo reporte como archivo: html, pdf, docx o md.', EffectClass.READ, ExportInput,
               FileOutput, _export, **_REF),
    Capability(f'{_R}.view', 'Deja el reporte en HTML para abrirlo en una pestaña.', EffectClass.EXECUTE, ReportInput,
               ViewOutput, _view, **_REF),
    Capability(f'{_R}.preview', 'Una plantilla (de captura o de salida) dibujada con datos de ejemplo.', EffectClass.READ,
               PreviewInput, PreviewOutput, _preview),
]
