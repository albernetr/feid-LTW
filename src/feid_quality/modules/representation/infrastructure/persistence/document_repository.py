"""SQL implementation of `DocumentRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, or_, select, update

from ...domain.document import DocumentStatus, DocumentTarget, DocumentTemplate
from .tables import DOCUMENT_TEMPLATES

D = DOCUMENT_TEMPLATES.c


class SqlDocumentRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, document_id: str) -> DocumentTemplate | None:
        row = self._connection.execute(select(DOCUMENT_TEMPLATES).where(D.id == document_id)).mappings().first()
        return _document(row) if row else None

    def by_key(self, project_id: str | None, key: str) -> DocumentTemplate | None:
        visible = D.project_id.is_(None) if project_id is None else or_(D.project_id.is_(None), D.project_id == project_id)
        row = self._connection.execute(select(DOCUMENT_TEMPLATES).where(visible, D.key == key)).mappings().first()
        return _document(row) if row else None

    def visible(self, project_id: str | None, target: DocumentTarget | None = None) -> list[DocumentTemplate]:
        query = select(DOCUMENT_TEMPLATES).where(
            D.project_id.is_(None) if project_id is None else or_(D.project_id.is_(None), D.project_id == project_id))
        if target is not None:
            query = query.where(D.target == target.value)
        found = [_document(r) for r in self._connection.execute(query).mappings()]
        return sorted(found, key=lambda d: (not d.is_builtin, d.name.casefold()))

    def key_taken(self, key: str) -> bool:
        return self._connection.execute(select(D.id).where(D.key == key).limit(1)).first() is not None

    def add(self, document: DocumentTemplate) -> None:
        self._connection.execute(insert(DOCUMENT_TEMPLATES).values(**_row(document)))

    def update(self, document: DocumentTemplate) -> None:
        self._connection.execute(update(DOCUMENT_TEMPLATES).where(D.id == document.id).values(**_row(document)))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(DOCUMENT_TEMPLATES).where(D.project_id == project_id)).rowcount

    def delete(self, document_id: str) -> None:
        self._connection.execute(delete(DOCUMENT_TEMPLATES).where(D.id == document_id))


def _row(d: DocumentTemplate) -> dict:
    return {'id': d.id, 'project_id': d.project_id, 'key': d.key, 'name': d.name, 'description': d.description,
            'target': d.target.value, 'status': d.status.value, 'is_builtin': d.is_builtin, 'cloned_from': d.cloned_from,
            'header': list(d.header) if d.header is not None else None, 'body': list(d.body),
            'footer': list(d.footer) if d.footer is not None else None, 'schema_refs': list(d.schema_refs),
            'version': d.version, 'created_by': d.created_by, 'created_at': d.created_at, 'updated_by': d.updated_by,
            'updated_at': d.updated_at}


def _document(row) -> DocumentTemplate:
    return DocumentTemplate(
        id=row['id'], key=row['key'], name=row['name'], target=DocumentTarget(row['target']),
        status=DocumentStatus(row['status']), body=tuple(row['body'] or ()), version=row['version'],
        created_by=row['created_by'], created_at=row['created_at'], updated_by=row['updated_by'],
        updated_at=row['updated_at'], header=tuple(row['header']) if row['header'] is not None else None,
        footer=tuple(row['footer']) if row['footer'] is not None else None, project_id=row['project_id'],
        description=row['description'] or '', is_builtin=bool(row['is_builtin']), cloned_from=row['cloned_from'],
        schema_refs=tuple(row['schema_refs'] or ()))
