"""Attachments in SQL: written once, read by id, gone with their project."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select

from ...domain.attachment import Attachment
from .tables import ATTACHMENTS

A = ATTACHMENTS.c


class SqlAttachmentRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, attachment: Attachment) -> None:
        self._connection.execute(insert(ATTACHMENTS).values(**_row(attachment)))

    def get(self, attachment_id: str) -> Attachment | None:
        row = self._connection.execute(select(ATTACHMENTS).where(A.id == attachment_id)).mappings().first()
        return _entity(row) if row else None

    def list(self, project_id: str) -> list[Attachment]:
        rows = self._connection.execute(select(ATTACHMENTS).where(A.project_id == project_id)
                                        .order_by(A.created_at, A.id)).mappings()
        return [_entity(r) for r in rows]

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(ATTACHMENTS).where(A.project_id == project_id)).rowcount


def _row(attachment: Attachment) -> dict:
    return {'id': attachment.id, 'project_id': attachment.project_id, 'filename': attachment.filename,
            'content_type': attachment.content_type, 'size': attachment.size, 'content': attachment.content,
            'created_by': attachment.created_by, 'created_at': attachment.created_at}


def _entity(row) -> Attachment:
    return Attachment(id=row['id'], project_id=row['project_id'], filename=row['filename'],
                      content_type=row['content_type'], size=int(row['size']), content=bytes(row['content']),
                      created_by=row['created_by'], created_at=row['created_at'])
