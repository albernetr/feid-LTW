"""Reportes (CR-24): one document of one, several or every record of a kind —requirements, test cases, executable tests,
suites, entries of the history or the traceability matrix—, shaped by an output document or by a visual design, as a
file or left to be opened in a tab. What each record says comes from its own report."""
from __future__ import annotations

import base64
import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .health_reports import HealthReports
from .history import MEDIA, entries, evidence_meta, evidence_path, record_view
from .representation import Photos, file_path
from .specification_reports import SpecificationReports

rd = representation.blocks
documents = representation.report_documents
Kind = Literal['story', 'test_case', 'case', 'suite', 'evidence', 'matrix']
TITLES = {'story': 'Historias de usuario', 'test_case': 'Casos de prueba', 'case': 'Casos ejecutables',
          'suite': 'Suites', 'evidence': 'Evidencias', 'matrix': 'Matriz de trazabilidad'}
TARGETS = {'story': 'user_story', 'test_case': 'test_case'}      # what a visual design reads its data from
EVIDENCE_KINDS = {'api': 'API', 'ui': 'UI', 'suite': 'Flujo', 'suite_group': 'Suite'}
EVIDENCE_OFFERED = 200
CHOSEN_MAX = 500


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- what there is to choose

class KindInput(_Input):
    kind: Kind


class DocumentOption(BaseModel):
    key: str
    name: str
    design: bool = Field(description='Un diseño visual, que se dibuja con los datos de cada registro')


class DocumentsOutput(BaseModel):
    documents: list[DocumentOption]


def _documents(ctx: CapabilityContext, data: KindInput) -> DocumentsOutput:
    found = representation.list_documents(ctx.connection, ctx.project_id)
    return DocumentsOutput(documents=[DocumentOption(key=d.key, name=d.name, design=documents.is_design(d))
                                      for d in found if documents.serves(d, data.kind)])


class Item(BaseModel):
    id: str
    name: str
    detail: str = Field('', description='Lo que lo distingue de otro con el mismo nombre')


class ItemsOutput(BaseModel):
    items: list[Item]
    total: int = Field(description='Cuántos hay (del historial se ofrecen los más recientes)')


def _history(ctx: CapabilityContext) -> list[Item]:
    found, _, _ = execution.find_history(ctx.connection, ctx.project_id, limit=1_000_000)
    return [Item(id=e.id, name=e.name, detail=' · '.join(filter(None, (
        EVIDENCE_KINDS[e.kind], representation.evidence_document.STATUS_ES.get(e.outcome.value.lower()) if e.outcome else '',
        f'{e.started_at.astimezone():%Y-%m-%d %H:%M:%S}', f'en «{e.workflow}»' if e.workflow else ''))))
        for e in found if e.kind in EVIDENCE_KINDS]


def _items(ctx: CapabilityContext, data: KindInput) -> ItemsOutput:
    if data.kind == 'story':
        found = [Item(id=r.id, name=r.title, detail=r.code or '')
                 for r in requirements.list_requirements(ctx.connection, ctx.project_id)]
    elif data.kind == 'test_case':
        found = [Item(id=s.id, name=s.title, detail=s.code or '')
                 for s in test_design.list_specifications(ctx.connection, ctx.project_id)]
    elif data.kind == 'case':
        found = [Item(id=i.id, name=i.title, detail='UI' if i.kind is materialization.StepKind.UI else 'API')
                 for i in materialization.list_implementations(ctx.connection, ctx.project_id) if not materialization.is_own(i)]
    elif data.kind == 'suite':
        found = [Item(id=s.id, name=s.title, detail=f'{len(s.members)} miembro(s)')
                 for s in test_design.list_suites(ctx.connection, ctx.project_id)]
    elif data.kind == 'evidence':
        every = _history(ctx)
        return ItemsOutput(items=every[:EVIDENCE_OFFERED], total=len(every))
    else:
        found = []
    return ItemsOutput(items=found, total=len(found))


# --------------------------------------------------------------------------- the report

class ReportInput(_Input):
    kind: Kind
    ids: list[str] = Field([], max_length=CHOSEN_MAX, description='Los registros, en el orden en que van (la matriz no '
                                                                  'lleva)')
    document_key: str | None = Field(None, max_length=128, description='Vacío: el documento por defecto de ese reporte')
    header_mode: Literal['per_item', 'single'] = Field('per_item', description=(
        'Con un diseño visual y varios registros: su encabezado y su pie por cada uno, o una sola vez'))


class _Sources:
    """Where each record's report comes from, read once for all of them."""

    def __init__(self, ctx: CapabilityContext, document) -> None:
        self.ctx = ctx
        self.document = document
        self.body = list(document.body) if document else None
        self.name = document.name if document else ''
        self.specifications = SpecificationReports(ctx)
        self.health = HealthReports(ctx)

    def view(self, record_id: str) -> dict:
        view = record_view(self.ctx.connection, self.ctx.project_id, record_id)
        if view['kind'] not in EVIDENCE_KINDS:
            raise NotFound('Esa ejecución no tiene un reporte de evidencia', record_id=record_id)
        return view

    def report(self, kind: str, record_id: str | None) -> dict:
        if kind in ('case', 'suite'):
            report = self.health.report(kind, record_id, document=self.document)
            return representation.health_report.document(report, file_path)
        if kind == 'evidence':
            data = execution.evidence_report(self.view(record_id), entries(self.ctx), utc_now().isoformat())
            return self._evidence(data, evidence_meta(data))
        report = self.specifications.report(kind, record_id, document=self.document)
        return representation.specification_report.document(report, file_path)

    def evidence_of_many(self, ids: list[str]) -> dict:
        data = execution.evidence_report_of_many(f'Evidencias ({len(ids)} ejecuciones)', [self.view(i) for i in ids],
                                                 utc_now().isoformat(), lookup=entries(self.ctx), run_type='selection')
        return self._evidence(data, f'{len(ids)} ejecuciones · generada {representation.local_time(data["generated_at"])}')

    def _evidence(self, data: dict, meta: str) -> dict:
        return rd.doc(data['title'], representation.evidence_document.blocks(data, self.body, file_path, evidence_path), meta=meta)

    def title(self, kind: str, record_id: str) -> str:
        """How a record is called in a document of several."""
        found = None
        if kind == 'story':
            found = requirements.get_requirement(self.ctx.connection, record_id)
        elif kind == 'test_case':
            found = test_design.get_specification(self.ctx.connection, record_id)
        elif kind == 'case':
            found = materialization.get_implementation(self.ctx.connection, record_id)
        elif kind == 'suite':
            found = test_design.get_suite(self.ctx.connection, record_id)
        if found is None or found.project_id != self.ctx.project_id:
            raise NotFound('Uno de los elementos elegidos ya no existe en el proyecto', record_id=record_id)
        code = getattr(found, 'code', None)
        return f'{code} · {found.title}' if code else found.title


def _combined(count: int) -> str:
    return f'{count} elemento(s) combinados'


def _sections(sources: _Sources, data: ReportInput, ids: list[str]) -> tuple[dict, dict]:
    """(the document, its header and footer) of a report whose sections a document chooses."""
    if data.kind == 'matrix':
        doc = sources.report('matrix', None)
    elif len(ids) == 1:
        doc = sources.report(data.kind, ids[0])
    elif data.kind == 'evidence':
        doc = sources.evidence_of_many(ids)
    else:
        blocks = []
        for record_id in ids:
            blocks += [rd.heading(sources.title(data.kind, record_id), level=1), *sources.report(data.kind, record_id)['blocks']]
        doc = rd.doc(TITLES[data.kind], blocks, meta=_combined(len(ids)))
    document = sources.document
    around = representation.render_blocks(header=document.header, footer=document.footer, file_path=file_path) if document else {}
    return doc, {'header': around.get('header') or [], 'footer': around.get('footer') or []}


def _design(ctx: CapabilityContext, document, sources: _Sources, data: ReportInput, ids: list[str]) -> tuple[dict, dict]:
    """The same of a visual design, drawn with the data of each record."""
    target = TARGETS[data.kind]
    photos = Photos(ctx, target)
    schemas = [s for s in representation.list_schemas(ctx.connection, ctx.project_id) if s.key in document.schema_refs]
    schemas.sort(key=lambda s: document.schema_refs.index(s.key))
    drawn = [representation.render_blocks(
        header=document.header, body=document.body, footer=document.footer, target=target, project_id=ctx.project_id,
        field_types=documents.widgets(schemas), snapshot=photos.of(record_id), file_path=file_path) for record_id in ids]
    if len(ids) == 1:
        return rd.doc(document.name, drawn[0]['body']), drawn[0]
    blocks = []
    for record_id, regions in zip(ids, drawn):
        blocks.append(rd.heading(sources.title(data.kind, record_id), level=1))
        blocks += regions['body'] if data.header_mode == 'single' else \
            regions['header'] + regions['body'] + regions['footer']
    around = {'header': drawn[0]['header'], 'footer': drawn[-1]['footer']} if data.header_mode == 'single' else {}
    return rd.doc(document.name, blocks, meta=_combined(len(ids))), around


def _report(ctx: CapabilityContext, data: ReportInput, fmt: str) -> tuple[str, bytes]:
    """(its title, the file)."""
    ids = list(dict.fromkeys(data.ids))
    if data.kind != 'matrix' and not ids:
        raise InvalidValue('Marca al menos un elemento')
    document = None
    if data.document_key:
        document = representation.get_document(ctx.connection, ctx.project_id, data.document_key)
        if not documents.serves(document, data.kind):
            raise InvalidValue(f'El documento «{document.name}» no tiene nada que mostrar en ese reporte')
    sources = _Sources(ctx, document)
    if document is not None and documents.is_design(document):
        doc, around = _design(ctx, document, sources, data, ids)
    else:
        doc, around = _sections(sources, data, ids)
    if around.get('header') or around.get('footer'):
        content = representation.export_document(doc['title'], {**around, 'body': doc['blocks']}, fmt, meta=doc.get('meta') or '')
    else:
        content = representation.export_report(doc, fmt)
    return doc['title'], content


class ExportInput(ReportInput):
    format: Literal['html', 'pdf', 'docx', 'md'] = 'html'


class FileOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str


def _export(ctx: CapabilityContext, data: ExportInput) -> FileOutput:
    title, content = _report(ctx, data, data.format)
    stem = re.sub(r'[\\/:*?"<>|\s]+', '_', title).strip('_')[:120] or 'reporte'
    return FileOutput(filename=f'{stem}.{data.format}', media_type=MEDIA[data.format],
                      content_base64=base64.b64encode(content).decode('ascii'))


class ViewOutput(BaseModel):
    record_id: str
    file: str = Field(description='Abrirlo en /evidence/<record_id>/<file>')


def _view(ctx: CapabilityContext, data: ReportInput) -> ViewOutput:
    """One preview of each kind per person and project: the next one takes its place."""
    _, content = _report(ctx, data, 'html')
    view_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'report:{ctx.project_id}:{ctx.actor.id}:{data.kind}'))
    return ViewOutput(record_id=view_id, file=execution.write_evidence_view(view_id, content.decode('utf-8')))


_REF = dict(requires_project=True)
_R = 'representation.reports'
CAPABILITIES = [
    Capability(f'{_R}.documents', 'Los documentos de salida que pueden dar forma a un reporte: los suyos y los comunes que '
               'muestran algo en él.', EffectClass.READ, KindInput, DocumentsOutput, _documents, **_REF),
    Capability(f'{_R}.items', 'Los registros de los que se puede sacar un reporte.', EffectClass.READ, KindInput, ItemsOutput,
               _items, **_REF),
    Capability(f'{_R}.export', 'Un solo documento de uno o varios registros (o de la matriz), como archivo: html, pdf, docx '
               'o md.', EffectClass.READ, ExportInput, FileOutput, _export, **_REF),
    Capability(f'{_R}.view', 'Deja el mismo documento en HTML para abrirlo en una pestaña.', EffectClass.EXECUTE, ReportInput,
               ViewOutput, _view, **_REF),
]
