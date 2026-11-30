"""Public facade of `representation`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Connection

from feid_quality.shared_kernel.artifacts import ArtifactType

from .application import documents as _documents
from .application import schemas as _schemas
from .application.schemas import Edit, InUse
from .domain import builtins
from .domain.document import DocumentStatus, DocumentTarget, DocumentTemplate
from .domain.fields import AttributeType, FieldDefinition
from .domain.schema import FieldSchema, SchemaStatus
from .infrastructure.persistence.document_repository import SqlDocumentRepository
from .infrastructure.persistence.schema_repository import SqlSchemaRepository

DEFAULT_REQUIREMENT_SCHEMA = builtins.DEFAULT_REQUIREMENT_SCHEMA
BASE_FIELDS = builtins.BASE_FIELDS     # the requirement base, in every requirement schema
STORY_FIELDS = builtins.STORY_FIELDS   # Como / Quiero / Para

__all__ = [
    'AttributeType', 'FieldDefinition', 'FieldSchema', 'SchemaStatus', 'Edit', 'InUse', 'DEFAULT_REQUIREMENT_SCHEMA',
    'BASE_FIELDS', 'STORY_FIELDS',
    'ensure_builtin_schemas', 'resolve_schema', 'get_schema', 'schema_versions', 'list_schemas', 'create_schema',
    'clone_schema', 'update_schema', 'archive_schema',
    'DocumentTemplate', 'DocumentTarget', 'DocumentStatus', 'ensure_builtin_documents', 'get_document', 'list_documents',
    'create_document', 'clone_document', 'update_document', 'delete_document', 'render_blocks', 'export_document',
    'html_fragment',
]


def ensure_builtin_schemas(connection: Connection) -> int:
    return _schemas.ensure_builtins(SqlSchemaRepository(connection))


def resolve_schema(connection: Connection, project_id: str | None, key: str, version: int | None = None) -> FieldSchema:
    """The schema a record is validated with; InvalidValue when it does not exist for the project."""
    return _schemas.resolve(SqlSchemaRepository(connection), project_id, key, version)


def get_schema(connection: Connection, project_id: str | None, key: str, version: int | None = None) -> FieldSchema:
    return _schemas.get(SqlSchemaRepository(connection), project_id, key, version)


def schema_versions(connection: Connection, project_id: str | None, key: str) -> list[FieldSchema]:
    return SqlSchemaRepository(connection).versions(project_id, key)


def list_schemas(connection: Connection, project_id: str | None,
                 artifact_type: ArtifactType | None = None) -> list[FieldSchema]:
    return SqlSchemaRepository(connection).latest(project_id, artifact_type)


def create_schema(connection: Connection, **fields) -> FieldSchema:
    return _schemas.create(SqlSchemaRepository(connection), **fields)


def clone_schema(connection: Connection, **fields) -> FieldSchema:
    return _schemas.clone(SqlSchemaRepository(connection), **fields)


def update_schema(connection: Connection, in_use: InUse, **fields) -> Edit:
    return _schemas.update(SqlSchemaRepository(connection), in_use, **fields)


def own_schema_versions(connection: Connection, project_id: str | None) -> list[FieldSchema]:
    return _schemas.own_versions(SqlSchemaRepository(connection), project_id)


def put_schema(connection: Connection, schema: FieldSchema) -> FieldSchema:
    return _schemas.put(SqlSchemaRepository(connection), schema)


def archive_schema(connection: Connection, **fields) -> FieldSchema:
    return _schemas.archive(SqlSchemaRepository(connection), **fields)


# --------------------------------------------------------------------------- document templates

def ensure_builtin_documents(connection: Connection) -> int:
    return _documents.ensure_builtins(SqlDocumentRepository(connection))


def get_document(connection: Connection, project_id: str | None, key: str) -> DocumentTemplate:
    return _documents.get(SqlDocumentRepository(connection), project_id, key)


def list_documents(connection: Connection, project_id: str | None,
                   target: DocumentTarget | None = None) -> list[DocumentTemplate]:
    return SqlDocumentRepository(connection).visible(project_id, target)


def create_document(connection: Connection, **fields) -> DocumentTemplate:
    return _documents.create(SqlDocumentRepository(connection), **fields)


def clone_document(connection: Connection, **fields) -> DocumentTemplate:
    return _documents.clone(SqlDocumentRepository(connection), **fields)


def put_document(connection: Connection, document: DocumentTemplate) -> DocumentTemplate:
    return _documents.put(SqlDocumentRepository(connection), document)


def delete_for_project(connection: Connection, project_id: str) -> int:
    """The project's own schemas and documents."""
    return SqlSchemaRepository(connection).delete_for_project(project_id) + \
        SqlDocumentRepository(connection).delete_for_project(project_id)


def update_document(connection: Connection, **fields) -> tuple[DocumentTemplate, DocumentTemplate]:
    return _documents.update(SqlDocumentRepository(connection), **fields)


def delete_document(connection: Connection, **fields) -> DocumentTemplate:
    return _documents.delete(SqlDocumentRepository(connection), **fields)


# --------------------------------------------------------------------------- rendering (E5.4)

def render_blocks(*, header=None, body=(), footer=None, target: str | None = None, project_id: str | None = None,
                  field_types: dict | None = None, snapshot: dict | None = None, file_path=None) -> dict:
    """A document (or an unsaved draft) as blocks per region, with the data photo the caller supplies. `file_path`:
    where a file it names is, for the exports that carry it inside."""
    from .application import rendering
    data = snapshot or {}
    resolver = rendering.SnapshotResolver(data.get('record'), data.get('related'), data.get('records'), file_path)
    ctx = rendering.RenderContext(resolver=resolver, record=data.get('record'), project_id=project_id,
                                  target=target, field_types=field_types)
    return {region: rendering.elements_to_blocks(list(elements or []), ctx)
            for region, elements in (('header', header), ('body', body), ('footer', footer))}


def html_fragment(blocks: list) -> str:
    """Blocks as an HTML fragment for an on-screen preview."""
    from .infrastructure.renderers import render
    return render.render_html_fragment(blocks)


def export_document(title: str, regions: dict, kind: str, meta: str = '') -> bytes:
    """The blocks of `render_blocks` as a file: html, md, docx or pdf."""
    import tempfile
    from .domain import document_blocks as rd
    from .infrastructure.renderers import render
    header, body, footer = (regions.get(r) or [] for r in ('header', 'body', 'footer'))
    if kind == 'pdf':
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'document.pdf'
            render.render_layout_pdf(header, rd.doc(title, body, meta=meta), footer, target)
            return target.read_bytes()
    if kind == 'docx' and (header or footer):
        return render.render_layout_docx(header, rd.doc(title, body, meta=meta), footer)
    return render.render(rd.doc(title, header + body + footer, meta=meta), kind)


# --------------------------------------------------------------------------- building documents in code (CR-2)

from .domain import charts, document_blocks as blocks  # noqa: E402,F401


# --------------------------------------------------------------------------- the reports of a specification (CR-8)
from .application import evidence_document, health_report, report_documents, specification_report  # noqa: E402,F401

from .application.rendering import local_time  # noqa: E402,F401

__all__ += ['specification_report', 'health_report', 'evidence_document', 'report_documents', 'export_report', 'local_time']


def export_report(doc: dict, kind: str) -> bytes:
    """A document of blocks as a file: html, md, docx or pdf."""
    import tempfile
    from .infrastructure.renderers import render
    if kind != 'pdf':
        return render.render(doc, kind)
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / 'report.pdf'
        render.render_pdf_from_html(render.render_html(doc), target)
        return target.read_bytes()
