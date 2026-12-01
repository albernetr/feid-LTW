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
from .history import user_name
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


class DraftInput(_Input):
    """What a person is writing, saved or not."""
    kind: Literal['story', 'test_case']
    schema_ref: str = Field(..., max_length=128)
    schema_version: int | None = Field(None, ge=1)
    attributes: dict = {}
    priority: str | None = None
    description: str = ''
    criteria: list[dict] = Field([], description='{code?, text, given, when, then}')
    depends_on: list[str] = []
    preconditions: str = ''
    test_type: str | None = None
    steps: list[dict] = []
    requirement_id: str | None = Field(None, max_length=36, description='La historia que verifica un caso de prueba')
    criterion_ids: list[str] = []


class DraftOutput(BaseModel):
    html: str = Field(description='Vacío: todavía no hay nada escrito')


def _criteria(found) -> list[dict]:
    return [{'code': c.code, 'text': c.text, **{k: (c.attributes or {}).get(k) for k in ('given', 'when', 'then')}} for c in found]


def _about(ctx: CapabilityContext, data: DraftInput, layout: dict) -> tuple[str, list] | None:
    """The story a test case verifies: its title, the fields of it the test case's schema asks for, and the criteria it
    covers."""
    story = requirements.get_requirement(ctx.connection, data.requirement_id) if data.requirement_id else None
    if story is None or story.project_id != ctx.project_id:
        return None
    keys = set((layout.get('linked_story_fields') or {}).get(story.schema_ref) or ())
    sections: list = []
    if keys:
        schema = representation.resolve_schema(ctx.connection, ctx.project_id, story.schema_ref, story.schema_version)
        sections = reports.sections_of(reports.fields_placed((schema.capture_layout or {}).get('body'), keys), story.attributes or {}, {
            'content': story.description or None, 'criteria': reports.criteria_list(_criteria(story.criteria)),
            'priority': reports.PRIORITY_ES.get(story.priority.value.lower()), **dict.fromkeys(
                ('title', 'status', 'feature_id', 'depends_on', 'linked_test_cases', 'assigned_to'))})
    covered = reports.criteria_list(_criteria(c for c in story.criteria if c.id in data.criterion_ids))
    if covered:
        sections.append({'kind': 'field', 'field': 'criteria', 'label': 'Criterios que verifica', 'width': 'full', 'field_type': None,
                         'content': covered})
    return f'Historia: {" ".join(filter(None, (story.code, story.title)))}', sections


def _draft(ctx: CapabilityContext, data: DraftInput) -> DraftOutput:
    schema = representation.resolve_schema(ctx.connection, ctx.project_id, data.schema_ref, data.schema_version)
    layout = schema.capture_layout or {}
    priority = reports.PRIORITY_ES.get((data.priority or '').lower())
    if data.kind == 'story':
        others = [requirements.get_requirement(ctx.connection, i) for i in data.depends_on]
        criteria = reports.criteria_list(data.criteria)
        known = {'content': data.description or None, 'priority': priority, 'criteria': criteria, 'given': criteria,
                 'depends_on': [r.title for r in others if r and r.project_id == ctx.project_id] or None,
                 'assigned_to': user_name(ctx.connection, data.attributes.get('assigned_to')) or None,
                 **dict.fromkeys(('title', 'status', 'feature_id', 'linked_test_cases', 'when', 'then'))}
        about = None
    else:
        known = {'preconditions': data.preconditions or None, 'priority': priority,
                 'type': reports.TYPE_ES.get((data.test_type or '').lower()), 'steps': reports.step_table(data.steps),
                 **dict.fromkeys(('title', 'story_id', 'feature_id', 'linked_case_id', 'status'))}
        about = _about(ctx, data, layout)
    blocks = reports.drafted(reports.sections_of(layout.get('body') or reports.essentials(data.kind), data.attributes, known), about, file_path)
    return DraftOutput(html=representation.html_fragment(blocks) if blocks else '')


_REF = dict(requires_project=True)
_R = 'representation.specification_reports'
CAPABILITIES = [
    Capability(f'{_R}.get', 'El reporte de un requisito, de un caso de prueba o la matriz de trazabilidad, como datos.',
               EffectClass.READ, ReportInput, ReportOutput, _get, **_REF),
    Capability(f'{_R}.pages', 'El mismo reporte para leerlo en pantalla, por páginas.', EffectClass.READ, ReportInput,
               PagesOutput, _pages, **_REF),
    Capability(f'{_R}.draft', 'Un requisito o un caso de prueba como documento, mientras se escribe.', EffectClass.READ,
               DraftInput, DraftOutput, _draft, **_REF),
    Capability(f'{_R}.preview', 'Una plantilla (de captura o de salida) dibujada con datos de ejemplo.', EffectClass.READ,
               PreviewInput, PreviewOutput, _preview),
]
