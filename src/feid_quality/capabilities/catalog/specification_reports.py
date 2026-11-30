"""The reports of a project's specification (CR-8): one requirement, one test case or the traceability matrix, with the
sections an output document asks for — as data, or as pages to be read on a screen. As a file: `reports`."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .representation import file_path
from .specification_records import Specifications, requirement_record

reports = representation.specification_report


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SpecificationReports:
    """The reports of a project's specification, read once."""

    def __init__(self, ctx: CapabilityContext) -> None:
        self._ctx = ctx
        self._read: Specifications | None = None

    @property
    def _specifications(self) -> Specifications:
        if self._read is None:
            self._read = Specifications(self._ctx.connection, self._ctx.project_id)
        return self._read

    def report(self, kind: str, record_id: str | None, document=None) -> dict:
        """`document`: the output document that says which sections it has."""
        connection, project_id = self._ctx.connection, self._ctx.project_id
        layout = {'body': list(document.body) if document else None, 'name': document.name if document else '',
                  'generated_at': utc_now().isoformat()}
        if kind == 'matrix':
            stories = requirements.list_requirements(connection, project_id)
            records = [requirement_record(connection, r) for r in sorted(stories, key=lambda r: r.created_at, reverse=True)]
            rows = [{**row, 'story': record} for record in records for row in self._specifications.verifying(record['id'])]
            return reports.of_matrix(records, rows, **layout)
        if not record_id:
            raise InvalidValue('Indica el requisito o el caso de prueba')
        found = (requirements.get_requirement if kind == 'story' else test_design.get_specification)(connection, record_id)
        if found is None or found.project_id != project_id:
            raise NotFound('Requisito inexistente' if kind == 'story' else 'Caso de prueba inexistente', record_id=record_id)
        schema = representation.resolve_schema(connection, project_id, found.schema_ref, found.schema_version)
        layout['field_types'] = representation.report_documents.widgets([schema])
        if kind == 'story':
            return reports.of_story(requirement_record(connection, found), self._specifications.verifying(found.id), **layout)
        return reports.of_test_case(self._specifications.record(found), **layout)


class ReportInput(_Input):
    kind: Literal['story', 'test_case', 'matrix']
    record_id: str | None = Field(None, max_length=36, description='El requisito o el caso de prueba')
    document_key: str | None = Field(None, max_length=128, description='El documento que dice qué secciones lleva')


class ReportOutput(BaseModel):
    data: dict = Field(description='ltw.spec_report/1')


def _report(ctx: CapabilityContext, data: ReportInput) -> dict:
    document = representation.get_document(ctx.connection, ctx.project_id, data.document_key) if data.document_key else None
    return SpecificationReports(ctx).report(data.kind, data.record_id, document)


def _get(ctx: CapabilityContext, data: ReportInput) -> ReportOutput:
    return ReportOutput(data=_report(ctx, data))


class Page(BaseModel):
    label: str
    html: str


class PagesOutput(BaseModel):
    title: str
    pages: list[Page] = Field(description='El documento y, aparte, cada sección que su plantilla muestra como pestaña')


def _pages(ctx: CapabilityContext, data: ReportInput) -> PagesOutput:
    report = _report(ctx, data)
    return PagesOutput(title=report['title'], pages=[
        Page(label=p['label'], html=representation.html_fragment(p['blocks'])) for p in reports.pages(report, file_path)])


class PreviewInput(_Input):
    applies_to: str = Field('report', max_length=64, description='user_story | test_case | report')
    name: str = Field('', max_length=255)
    body: list = []


class PreviewOutput(BaseModel):
    html: str


def _preview(ctx: CapabilityContext, data: PreviewInput) -> PreviewOutput:
    report = reports.preview(data.applies_to, data.body, data.name, generated_at=utc_now().isoformat())
    return PreviewOutput(html=representation.export_report(reports.document(report, file_path), 'html').decode('utf-8'))


_REF = dict(requires_project=True)
_R = 'representation.specification_reports'
CAPABILITIES = [
    Capability(f'{_R}.get', 'El reporte de un requisito, de un caso de prueba o la matriz de trazabilidad, como datos.',
               EffectClass.READ, ReportInput, ReportOutput, _get, **_REF),
    Capability(f'{_R}.pages', 'El mismo reporte para leerlo en pantalla, por páginas.', EffectClass.READ, ReportInput,
               PagesOutput, _pages, **_REF),
    Capability(f'{_R}.preview', 'Una plantilla (de captura o de salida) dibujada con datos de ejemplo.', EffectClass.READ,
               PreviewInput, PreviewOutput, _preview),
]
