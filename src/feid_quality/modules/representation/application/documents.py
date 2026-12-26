"""Document template use cases."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Protocol

from feid_quality.shared_kernel.errors import Conflict, NotFound, PreconditionFailed

from ..domain.builtin_documents import BUILTIN_DOCUMENTS
from ..domain.document import DocumentStatus, DocumentTarget, DocumentTemplate
from ..domain.schema import slug


class DocumentRepository(Protocol):
    def get(self, document_id: str) -> DocumentTemplate | None: ...
    def by_key(self, project_id: str | None, key: str) -> DocumentTemplate | None: ...
    def visible(self, project_id: str | None, target: DocumentTarget | None = None) -> list[DocumentTemplate]: ...
    def key_taken(self, key: str) -> bool: ...
    def add(self, document: DocumentTemplate) -> None: ...
    def update(self, document: DocumentTemplate) -> None: ...
    def delete(self, document_id: str) -> None: ...


def ensure_builtins(repository: DocumentRepository) -> int:
    """Seeds the built-in documents; owned by the code, a stored copy is brought back to its definition."""
    changed = 0
    for document in BUILTIN_DOCUMENTS:
        stored = repository.get(document.id)
        if stored is None:
            repository.add(document)
            changed += 1
        elif stored.content() != document.content():
            repository.update(document)
            changed += 1
    return changed


def _free_key(repository: DocumentRepository, wanted: str) -> str:
    key, n = slug(wanted), 1
    while repository.key_taken(key):
        n += 1
        key = f'{slug(wanted)[:60]}_{n}'
    return key


def get(repository: DocumentRepository, project_id: str | None, key: str) -> DocumentTemplate:
    found = repository.by_key(project_id, key)
    if found is None:
        raise NotFound('Documento inexistente', key=key)
    return found


def create(repository: DocumentRepository, *, project_id: str | None, target: DocumentTarget, name: str, by: str,
           at: dt.datetime, key: str | None = None, description: str = '', header=None, body=(), footer=None,
           schema_refs=(), document_id: str | None = None) -> DocumentTemplate:
    if key and repository.key_taken(key):
        raise Conflict(f'Ya existe un documento con la clave «{key}»')
    document = DocumentTemplate(
        id=document_id or str(uuid.uuid4()), key=key or _free_key(repository, name), name=name.strip(), target=target,
        status=DocumentStatus.ACTIVE, body=tuple(body or ()), version=1, created_by=by, created_at=at,
        updated_by=by, updated_at=at, header=tuple(header) if header is not None else None,
        footer=tuple(footer) if footer is not None else None, project_id=project_id,
        description=(description or '').strip(), schema_refs=tuple(schema_refs or ()))
    repository.add(document)
    return document


def clone(repository: DocumentRepository, *, project_id: str | None, key: str, name: str | None, by: str,
          at: dt.datetime) -> DocumentTemplate:
    source = get(repository, project_id, key)
    name = (name or f'{source.name} (copia)').strip()
    copy = dataclasses.replace(source, id=str(uuid.uuid4()), key=_free_key(repository, name), name=name, version=1,
                               status=DocumentStatus.ACTIVE, is_builtin=False, cloned_from=source.key,
                               project_id=project_id, created_by=by, created_at=at, updated_by=by, updated_at=at)
    repository.add(copy)
    return copy


def put(repository: DocumentRepository, document: DocumentTemplate) -> DocumentTemplate:
    """One that comes from another installation (a package) and is not here. A key already taken where it is seen
    gets a suffix."""
    taken = repository.by_key(document.project_id, document.key) is not None
    document = dataclasses.replace(document, key=_free_key(repository, document.key) if taken else document.key,
                                   is_builtin=False)
    repository.add(document)
    return document


_KEEP = object()


def update(repository: DocumentRepository, *, project_id: str | None, key: str, by: str, at: dt.datetime,
           name=None, description=None, target=None, header=_KEEP, body=None, footer=_KEEP,
           schema_refs=None) -> tuple[DocumentTemplate, DocumentTemplate]:
    """(before, after); `header`/`footer` None removes the region."""
    current = get(repository, project_id, key)
    if current.project_id != project_id:
        raise PreconditionFailed('Este documento es de otro alcance: clónalo para adaptarlo aquí')
    changes = {}
    if name is not None:
        changes['name'] = name.strip()
    if description is not None:
        changes['description'] = description.strip()
    if target is not None:
        changes['target'] = target
    if body is not None:
        changes['body'] = tuple(body)
    if header is not _KEEP:
        changes['header'] = tuple(header) if header is not None else None
    if footer is not _KEEP:
        changes['footer'] = tuple(footer) if footer is not None else None
    if schema_refs is not None:
        changes['schema_refs'] = tuple(schema_refs)
    after = current.edited(by=by, at=at, **changes)
    if after is not current:
        repository.update(after)
    return current, after


def delete(repository: DocumentRepository, *, project_id: str | None, key: str) -> DocumentTemplate:
    current = get(repository, project_id, key)
    if current.is_builtin:
        raise PreconditionFailed('Los documentos incorporados no se eliminan')
    if current.project_id != project_id:
        raise PreconditionFailed('Este documento es de otro alcance')
    repository.delete(current.id)
    return current
