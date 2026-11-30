"""Representation capabilities: the catalog of field schemas. Without a project they act on the global library;
with one, on the schemas that project sees (global + its own)."""
from __future__ import annotations

import base64
import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.files import evidence_folder
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .specification_records import Specifications, requirement_record

SCHEMA = 'FIELD_SCHEMA'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FieldIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field_id: str | None = Field(None, max_length=36, description='Vacío para un campo nuevo')
    key: str = Field(..., max_length=64)
    label: str = Field(..., max_length=255)
    type: representation.AttributeType = representation.AttributeType.STRING
    required: bool = False
    description: str = ''
    length: int | None = Field(None, ge=1)
    allowed_values: list[str] | None = None
    item_type: representation.AttributeType | None = None
    properties: list['FieldIn'] | None = None


class SchemaOut(BaseModel):
    id: str
    key: str
    version: int
    name: str
    description: str
    artifact_type: str
    status: str
    project_id: str | None
    is_builtin: bool
    cloned_from: str | None
    fields: list[dict]
    capture_layout: dict | None
    records: int = Field(description='Registros capturados con esta versión')
    updated_by: str
    updated_at: dt.datetime


def _records(ctx: CapabilityContext, schema: representation.FieldSchema) -> int:
    if schema.artifact_type is ArtifactType.REQUIREMENT:
        return requirements.count_with_schema(ctx.connection, schema.key, schema.version)
    if schema.artifact_type is ArtifactType.TEST_SPECIFICATION:
        return test_design.count_with_schema(ctx.connection, schema.key, schema.version)
    return 0   # defects are not captured with a schema yet


def _out(ctx: CapabilityContext, s: representation.FieldSchema) -> SchemaOut:
    return SchemaOut(id=s.id, key=s.key, version=s.version, name=s.name, description=s.description,
                     artifact_type=s.artifact_type.value, status=s.status.value, project_id=s.project_id,
                     is_builtin=s.is_builtin, cloned_from=s.cloned_from, fields=[f.to_dict() for f in s.fields],
                     capture_layout=s.capture_layout, records=_records(ctx, s), updated_by=s.updated_by,
                     updated_at=s.updated_at)


def _fields(items: list[FieldIn] | None) -> list[dict] | None:
    return None if items is None else [i.model_dump(exclude_none=True) for i in items]


class ListInput(_Input):
    artifact_type: ArtifactType | None = None


class ListOutput(BaseModel):
    schemas: list[SchemaOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = representation.list_schemas(ctx.connection, ctx.project_id, data.artifact_type)
    return ListOutput(schemas=[_out(ctx, s) for s in found])


class SchemaRef(_Input):
    key: str = Field(..., max_length=128)
    version: int | None = Field(None, ge=1, description='Vacío: la versión más reciente')


class GetOutput(BaseModel):
    field_schema: SchemaOut
    versions: list[int]


def _get(ctx: CapabilityContext, data: SchemaRef) -> dict:
    found = representation.get_schema(ctx.connection, ctx.project_id, data.key, data.version)
    ctx.touch(SCHEMA, found.id, found.version)
    versions = [s.version for s in representation.schema_versions(ctx.connection, ctx.project_id, data.key)]
    return {'field_schema': _out(ctx, found), 'versions': versions}


class CreateInput(_Input):
    artifact_type: ArtifactType
    name: str = Field(..., max_length=255)
    key: str | None = Field(None, max_length=64, description='Vacío: se deriva del nombre')
    description: str = ''
    fields: list[FieldIn] = Field(default_factory=list)
    capture_layout: dict | None = None


def _create(ctx: CapabilityContext, data: CreateInput) -> SchemaOut:
    created = representation.create_schema(
        ctx.connection, project_id=ctx.project_id, artifact_type=data.artifact_type, name=data.name, key=data.key,
        description=data.description, fields=_fields(data.fields), capture_layout=data.capture_layout,
        by=ctx.actor.id, at=utc_now())
    ctx.record_version(SCHEMA, created.id, created.version, created.content(), 'Esquema creado')
    return _out(ctx, created)


class CloneInput(SchemaRef):
    name: str | None = Field(None, max_length=255)


def _clone(ctx: CapabilityContext, data: CloneInput) -> SchemaOut:
    copy = representation.clone_schema(ctx.connection, project_id=ctx.project_id, key=data.key,
                                       version=data.version, name=data.name, by=ctx.actor.id, at=utc_now())
    ctx.record_version(SCHEMA, copy.id, copy.version, copy.content(), f'Clonado de {copy.cloned_from}')
    return _out(ctx, copy)


class UpdateInput(_Input):
    key: str = Field(..., max_length=128)
    name: str | None = Field(None, max_length=255)
    description: str | None = None
    fields: list[FieldIn] | None = None
    capture_layout: dict | None = None


class UpdateOutput(BaseModel):
    field_schema: SchemaOut
    new_version: bool = Field(description='True si el cambio creó una versión nueva (la anterior estaba en uso)')
    removed: list[str]
    retyped: list[dict]
    records_on_previous: int


def _update(ctx: CapabilityContext, data: UpdateInput) -> dict:
    changes = {}
    if 'capture_layout' in data.model_fields_set:
        changes['capture_layout'] = data.capture_layout
    edit = representation.update_schema(
        ctx.connection, lambda s: _records(ctx, s) > 0, project_id=ctx.project_id, key=data.key, by=ctx.actor.id,
        at=utc_now(), name=data.name, description=data.description, fields=_fields(data.fields), **changes)
    kept = edit.schema
    if edit.superseded is not None:
        ctx.record_version(SCHEMA, kept.id, kept.version, kept.content(), 'Versión nueva (la anterior está en uso)')
    else:
        ctx.touch(SCHEMA, kept.id, kept.version)
    previous = edit.superseded
    return {'field_schema': _out(ctx, kept), 'new_version': previous is not None, **edit.impact,
            'records_on_previous': _records(ctx, previous) if previous else 0}


def _archive(ctx: CapabilityContext, data: SchemaRef) -> SchemaOut:
    archived = representation.archive_schema(ctx.connection, project_id=ctx.project_id, key=data.key,
                                             by=ctx.actor.id, at=utc_now())
    ctx.touch(SCHEMA, archived.id, archived.version)
    return _out(ctx, archived)


CAPABILITIES = [
    Capability('representation.schemas.list', 'Lista los esquemas que ve el proyecto (globales y propios), en su '
               'versión más reciente.', EffectClass.READ, ListInput, ListOutput, _list),
    Capability('representation.schemas.get', 'Devuelve un esquema (una versión) y la lista de sus versiones.',
               EffectClass.READ, SchemaRef, GetOutput, _get),
    Capability('representation.schemas.create', 'Crea un esquema con sus campos y su disposición de captura.',
               EffectClass.WRITE, CreateInput, SchemaOut, _create),
    Capability('representation.schemas.clone', 'Crea un esquema nuevo a partir de otro (p. ej. de uno incorporado).',
               EffectClass.WRITE, CloneInput, SchemaOut, _clone),
    Capability('representation.schemas.update', 'Cambia un esquema: en el sitio si nadie usa su versión actual; si '
               'no, crea la versión siguiente. Informa los campos quitados o con otro tipo.', EffectClass.WRITE,
               UpdateInput, UpdateOutput, _update),
    Capability('representation.schemas.archive', 'Archiva un esquema: deja de ofrecerse para registros nuevos.',
               EffectClass.DESTRUCTIVE, SchemaRef, SchemaOut, _archive),
]


# --------------------------------------------------------------------------- document templates

DOCUMENT = 'DOCUMENT_TEMPLATE'


class DocumentOut(BaseModel):
    id: str
    key: str
    name: str
    description: str
    target: str
    status: str
    project_id: str | None
    is_builtin: bool
    cloned_from: str | None
    header: list | None
    body: list
    footer: list | None
    schema_refs: list[str]
    version: int
    updated_by: str
    updated_at: dt.datetime


def _doc_out(d: representation.DocumentTemplate) -> DocumentOut:
    content = d.content()
    return DocumentOut(id=d.id, key=d.key, name=d.name, description=d.description, target=d.target.value,
                       status=d.status.value, project_id=d.project_id, is_builtin=d.is_builtin,
                       cloned_from=d.cloned_from, header=content['header'], body=content['body'],
                       footer=content['footer'], schema_refs=content['schema_refs'], version=d.version,
                       updated_by=d.updated_by, updated_at=d.updated_at)


class DocumentListInput(_Input):
    target: representation.DocumentTarget | None = None


class DocumentListOutput(BaseModel):
    documents: list[DocumentOut]


def _list_documents(ctx: CapabilityContext, data: DocumentListInput) -> DocumentListOutput:
    found = representation.list_documents(ctx.connection, ctx.project_id, data.target)
    return DocumentListOutput(documents=[_doc_out(d) for d in found
                                         if d.status is representation.DocumentStatus.ACTIVE])


class DocumentRef(_Input):
    key: str = Field(..., max_length=128)


def _get_document(ctx: CapabilityContext, data: DocumentRef) -> DocumentOut:
    found = representation.get_document(ctx.connection, ctx.project_id, data.key)
    ctx.touch(DOCUMENT, found.id, found.version)
    return _doc_out(found)


class DocumentCreateInput(_Input):
    target: representation.DocumentTarget
    name: str = Field(..., max_length=255)
    key: str | None = Field(None, max_length=64)
    description: str = ''
    header: list | None = None
    body: list = Field(default_factory=list)
    footer: list | None = None
    schema_refs: list[str] = Field(default_factory=list)


def _create_document(ctx: CapabilityContext, data: DocumentCreateInput) -> DocumentOut:
    created = representation.create_document(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id,
                                             at=utc_now(), **data.model_dump())
    ctx.record_version(DOCUMENT, created.id, created.version, created.content(), 'Documento creado')
    return _doc_out(created)


class DocumentCloneInput(DocumentRef):
    name: str | None = Field(None, max_length=255)


def _clone_document(ctx: CapabilityContext, data: DocumentCloneInput) -> DocumentOut:
    copy = representation.clone_document(ctx.connection, project_id=ctx.project_id, key=data.key, name=data.name,
                                         by=ctx.actor.id, at=utc_now())
    ctx.record_version(DOCUMENT, copy.id, copy.version, copy.content(), f'Clonado de {copy.cloned_from}')
    return _doc_out(copy)


class DocumentUpdateInput(DocumentRef):
    name: str | None = Field(None, max_length=255)
    description: str | None = None
    target: representation.DocumentTarget | None = None
    header: list | None = Field(None, description='null quita el encabezado (solo si se envía)')
    body: list | None = None
    footer: list | None = Field(None, description='null quita el pie (solo si se envía)')
    schema_refs: list[str] | None = None


def _update_document(ctx: CapabilityContext, data: DocumentUpdateInput) -> DocumentOut:
    given = data.model_dump(exclude_unset=True, exclude={'key'})
    before, after = representation.update_document(ctx.connection, project_id=ctx.project_id, key=data.key,
                                                   by=ctx.actor.id, at=utc_now(), **given)
    if after.version != before.version:
        ctx.record_version(DOCUMENT, after.id, after.version, after.content(), 'Documento actualizado')
    else:
        ctx.touch(DOCUMENT, after.id, after.version)
    return _doc_out(after)


def _delete_document(ctx: CapabilityContext, data: DocumentRef) -> DocumentOut:
    gone = representation.delete_document(ctx.connection, project_id=ctx.project_id, key=data.key)
    ctx.touch(DOCUMENT, gone.id, gone.version)
    return _doc_out(gone)


CAPABILITIES += [
    Capability('representation.documents.list', 'Lista los documentos (plantillas de salida) que ve el proyecto.',
               EffectClass.READ, DocumentListInput, DocumentListOutput, _list_documents),
    Capability('representation.documents.get', 'Devuelve un documento con su encabezado, cuerpo y pie.',
               EffectClass.READ, DocumentRef, DocumentOut, _get_document),
    Capability('representation.documents.create', 'Crea un documento.', EffectClass.WRITE, DocumentCreateInput,
               DocumentOut, _create_document),
    Capability('representation.documents.clone', 'Crea un documento a partir de otro (p. ej. de uno incorporado).',
               EffectClass.WRITE, DocumentCloneInput, DocumentOut, _clone_document),
    Capability('representation.documents.update', 'Cambia un documento; su historia queda en las versiones.',
               EffectClass.WRITE, DocumentUpdateInput, DocumentOut, _update_document),
    Capability('representation.documents.delete', 'Elimina un documento propio. Irreversible.',
               EffectClass.DESTRUCTIVE, DocumentRef, DocumentOut, _delete_document),
]


# --------------------------------------------------------------------------- render and export (E5.4)


class RenderInput(_Input):
    key: str | None = Field(None, max_length=128, description='Un documento guardado, o vacío para un borrador')
    header: list | None = None
    body: list | None = None
    footer: list | None = None
    target: str | None = Field(None, max_length=64, description='De qué se lee: user_story o test_case (otro: sin datos)')
    field_types: dict | None = None
    record_id: str | None = Field(None, max_length=36, description='El registro que se muestra; vacío: los ejemplos del diseño')


class RenderOutput(BaseModel):
    title: str
    header: list
    body: list
    footer: list
    html: dict = Field(description='Fragmento HTML de cada región, para una vista previa en pantalla')


def file_path(ref: dict) -> str | None:
    """Where a kept file is ({id, filename}: `representation.files.store`); None when it is not there any more. A
    document may come from outside, so its references never leave the folder."""
    try:
        return str(evidence_folder.resolve(execution.evidence_dir(), str(ref['id']), f'{ref["id"]}-{ref["filename"]}'))
    except (ValueError, FileNotFoundError):
        return None


class Photos:
    """The data documents are drawn with: a record, what is related to it (a requirement's test cases) and every record
    of the project (for a listing), read once."""

    def __init__(self, ctx: CapabilityContext, target: str | None) -> None:
        self._target = target
        self._records: list[dict] | None = None
        if not ctx.project_id or target not in ('user_story', 'test_case'):
            return
        self._specifications = Specifications(ctx.connection, ctx.project_id)
        if target == 'test_case':
            self._records = [self._specifications.record(s) for s in
                             sorted(self._specifications.found, key=lambda s: s.created_at, reverse=True)]
        else:
            found = requirements.list_requirements(ctx.connection, ctx.project_id)
            self._records = [requirement_record(ctx.connection, r)
                             for r in sorted(found, key=lambda r: r.created_at, reverse=True)]

    def of(self, record_id: str | None) -> dict | None:
        if self._records is None:
            return None
        record = next((r for r in self._records if r['id'] == record_id), None)
        if record_id and record is None:
            raise NotFound('El registro ya no existe en el proyecto', record_id=record_id)
        related = self._specifications.verifying(record_id) if record and self._target == 'user_story' else None
        return {'record': record, 'related': related or None, 'records': self._records}


def _regions(ctx: CapabilityContext, data: RenderInput) -> tuple[str, dict]:
    title, header, body, footer = 'Borrador', data.header, data.body or [], data.footer
    if data.key:
        saved = representation.get_document(ctx.connection, ctx.project_id, data.key)
        title, header, body, footer = saved.name, saved.header, saved.body, saved.footer
    regions = representation.render_blocks(header=header, body=body, footer=footer, target=data.target,
                                           project_id=ctx.project_id, field_types=data.field_types,
                                           snapshot=Photos(ctx, data.target).of(data.record_id), file_path=file_path)
    return title, regions


def _render(ctx: CapabilityContext, data: RenderInput) -> RenderOutput:
    title, regions = _regions(ctx, data)
    html = {region: representation.html_fragment(blocks) if blocks else '' for region, blocks in regions.items()}
    return RenderOutput(title=title, html=html, **regions)


class ExportInput(RenderInput):
    format: str = Field('html', pattern='^(html|md|docx|pdf)$')
    title: str | None = Field(None, max_length=255)


class ExportOutput(BaseModel):
    filename: str
    media_type: str
    content_base64: str


_MEDIA = {'html': 'text/html', 'md': 'text/markdown',
          'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'pdf': 'application/pdf'}


def _export(ctx: CapabilityContext, data: ExportInput) -> ExportOutput:
    title, regions = _regions(ctx, data)
    title = data.title or title
    content = representation.export_document(title, regions, data.format)
    stem = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in title).strip('_') or 'documento'
    return ExportOutput(filename=f'{stem}.{data.format}', media_type=_MEDIA[data.format],
                        content_base64=base64.b64encode(content).decode('ascii'))


CAPABILITIES += [
    Capability('representation.documents.render', 'Dibuja un documento (o un borrador), con los datos de un registro si se indica.',
               EffectClass.READ, RenderInput, RenderOutput, _render),
    Capability('representation.documents.export', 'Exporta un documento (o un borrador) a HTML, Markdown, Word o PDF.',
               EffectClass.READ, ExportInput, ExportOutput, _export),
]


# --------------------------------------------------------------------------- files a document or a field carries

MAX_FILE_BYTES = 30 * 1024 * 1024


class FileInput(_Input):
    filename: str = Field(..., max_length=255)
    content_type: str = Field('', max_length=255)
    content_base64: str


class FileOutput(BaseModel):
    file: dict = Field(description='{id, filename, content_type, size}: se sirve en /evidence/<id>/<id>-<filename>')


def _store_file(ctx: CapabilityContext, data: FileInput) -> FileOutput:
    """The file is kept on disk and only its reference goes into the record."""
    try:
        content = base64.b64decode(data.content_base64, validate=True)
    except ValueError as exc:
        raise InvalidValue('El contenido del archivo no es base64 válido') from exc
    if len(content) > MAX_FILE_BYTES:
        raise InvalidValue(f'El archivo supera {MAX_FILE_BYTES // 1024 // 1024} MB')
    kept = evidence_folder.keep(execution.evidence_dir(), data.filename, content)
    return FileOutput(file={**kept, 'content_type': data.content_type})


CAPABILITIES += [
    Capability('representation.files.store', 'Guarda un archivo (imagen o adjunto) que lleva un documento o un campo, y '
               'devuelve su referencia.', EffectClass.WRITE, FileInput, FileOutput, _store_file),
]
