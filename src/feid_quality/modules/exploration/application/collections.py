"""Collection use cases (E6.2b-2f). A personal collection is only its owner's; a shared one belongs to its project:
anyone who works in it sees it and adds, edits or removes its items, and only its owner renames it, changes whether
it is shared or deletes it."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound, PreconditionFailed

from ..domain.collection import (MAX_FOLDER, SEPARATOR, Collection, CollectionItem, clean_folder, folders_of, inside,
                                 moved, parent_of, pin)
from ..domain.session import SessionKind, SessionScope


def _kind(kind) -> SessionKind:
    try:
        return SessionKind(kind)
    except ValueError:
        raise InvalidValue('Tipo de elemento de colección inválido')


def _title_free(repository, actor_id: str, project_id: str | None, title: str, except_id: str | None = None) -> None:
    """Two collections the same person sees never share a name: picking one by its name must not be a guess."""
    wanted = (title or '').strip().casefold()
    for found in repository.visible(actor_id=actor_id, project_id=project_id, include_loose=project_id is None):
        if found.id != except_id and found.title.strip().casefold() == wanted:
            raise Conflict(f'Ya tienes una colección llamada «{found.title}»')


def create(repository, *, owner_id: str, project_id: str | None, title: str, shared: bool = False,
           description: str = '', at: dt.datetime, id: str | None = None) -> Collection:
    _title_free(repository, owner_id, project_id, title)
    collection = Collection(id=id or str(uuid.uuid4()), owner_id=owner_id, project_id=project_id,
                            title=(title or '').strip(), description=description or '', created_at=at, updated_at=at,
                            scope=SessionScope.PROJECT if shared else SessionScope.USER)
    repository.add_collection(collection)
    return collection


def visible(repository, *, actor_id: str, project_id: str | None,
            include_loose: bool = True) -> list[tuple[Collection, list[CollectionItem]]]:
    found = repository.visible(actor_id=actor_id, project_id=project_id, include_loose=include_loose)
    items = repository.items([c.id for c in found])
    return [(c, [i for i in items if i.collection_id == c.id]) for c in found]


def collection_for(repository, collection_id: str, actor_id: str, project_id: str | None) -> Collection:
    """The collection, if the actor sees it from that project (a loose one from anywhere)."""
    found = repository.get_collection(collection_id)
    if found is None or not found.visible_to(actor_id) or (found.project_id and found.project_id != project_id):
        raise NotFound('Colección inexistente', collection_id=collection_id)
    return found


def _owned(collection: Collection, actor_id: str, what: str) -> None:
    if collection.owner_id != actor_id:
        raise PreconditionFailed(f'Solo quien creó la colección puede {what}')


def shared_in(repository, project_id: str) -> list[tuple[Collection, list[CollectionItem]]]:
    """The ones the project shares, whoever made them."""
    found = sorted((c for c in repository.for_project(project_id) if c.shared), key=lambda c: (c.title, c.created_at))
    items = repository.items([c.id for c in found])
    return [(c, [i for i in items if i.collection_id == c.id]) for c in found]


def put(repository, collection: Collection, items: list[CollectionItem]) -> None:
    """One that comes from another installation (a package): added, or replacing the one with its id. An item that
    is still there keeps the response pinned here."""
    current = repository.get_collection(collection.id)
    (repository.add_collection if current is None else repository.update_collection)(collection)
    here = {i.id: i for i in repository.items([collection.id])}
    for item in items:
        mine = here.pop(item.id, None)
        if mine is None:
            repository.add_item(item)
        else:
            repository.update_item(dataclasses.replace(item, response=mine.response, summary=mine.summary))
    for gone in here:
        repository.delete_item(gone)


def update(repository, collection_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
           title: str | None = None, shared: bool | None = None, description: str | None = None,
           variables: dict | None = None) -> Collection:
    current = collection_for(repository, collection_id, actor_id, project_id)
    fields = {}
    if title is not None and title.strip() != current.title:
        _owned(current, actor_id, 'cambiarle el nombre')
        _title_free(repository, actor_id, project_id, title, except_id=current.id)
        fields['title'] = title.strip()
    if shared is not None and shared != current.shared:
        _owned(current, actor_id, 'decidir si se comparte')
        fields['scope'] = SessionScope.PROJECT if shared else SessionScope.USER
    if description is not None:
        fields['description'] = description
    if variables is not None:     # what all its items share (environment < collection < request)
        fields['attributes'] = {**current.attributes,
                                'variables': {str(k).strip(): '' if v is None else str(v)
                                              for k, v in variables.items() if str(k).strip()}}
    if not fields:
        return current
    updated = dataclasses.replace(current, updated_at=at, **fields)
    repository.update_collection(updated)
    return updated


def delete(repository, collection_id: str, *, actor_id: str, project_id: str | None) -> Collection:
    current = collection_for(repository, collection_id, actor_id, project_id)
    _owned(current, actor_id, 'eliminarla')
    repository.delete_collection(current.id)
    return current


def add_item(repository, *, collection_id: str, actor_id: str, project_id: str | None, kind, title: str,
             request: dict, at: dt.datetime, response: dict | None = None, summary: dict | None = None,
             note: str = '', source_record_id: str | None = None, id: str | None = None,
             folder: str = '') -> CollectionItem:
    collection = collection_for(repository, collection_id, actor_id, project_id)
    item = CollectionItem(id=id or str(uuid.uuid4()), collection_id=collection.id,
                          position=repository.next_position(collection.id), kind=_kind(kind),
                          title=(title or '').strip(), request=request, response=pin(response),
                          summary=dict(summary or {}) if response else {}, note=note or '',
                          source_record_id=source_record_id, created_by=actor_id, created_at=at, updated_at=at,
                          folder=(folder or '').strip())
    repository.add_item(item)
    _touch(repository, collection, at)
    return item


def item_for(repository, item_id: str, actor_id: str, project_id: str | None) -> tuple[CollectionItem, Collection]:
    found = repository.get_item(item_id)
    if found is None:
        raise NotFound('Elemento de colección inexistente', item_id=item_id)
    return found, collection_for(repository, found.collection_id, actor_id, project_id)


_UNSET = object()


def update_item(repository, item_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
                title=None, request=None, note=None, response=_UNSET, summary=None,
                converted_to=_UNSET, folder=None) -> CollectionItem:
    """Only what is given changes; `response={}` (or None) unpins the response."""
    current, collection = item_for(repository, item_id, actor_id, project_id)
    fields = {}
    if title is not None:
        fields['title'] = title.strip()
    if request is not None:
        fields['request'] = request
    if note is not None:
        fields['note'] = note
    if response is not _UNSET:
        fields['response'] = pin(response)
        fields['summary'] = dict(summary or {}) if response else {}
    if converted_to is not _UNSET:
        fields['converted_to'] = converted_to or None
    if folder is not None:
        fields['folder'] = folder.strip()
    if not fields:
        return current
    updated = dataclasses.replace(current, updated_at=at, **fields)
    repository.update_item(updated)
    _touch(repository, collection, at)
    return updated


def delete_item(repository, item_id: str, *, actor_id: str, project_id: str | None) -> CollectionItem:
    current, _ = item_for(repository, item_id, actor_id, project_id)
    repository.delete_item(current.id)
    return current


def delete_for_project(repository, project_id: str) -> int:
    found = repository.for_project(project_id)
    for collection in found:
        repository.delete_collection(collection.id)
    return len(found)


def _touch(repository, collection: Collection, at: dt.datetime) -> None:
    repository.update_collection(dataclasses.replace(collection, updated_at=at))


# --------------------------------------------------------------------------- folders (WB-17)
# A folder is the path its items keep ('A / B'); an empty one is kept by its collection until it has something.

def _kept_folders(collection: Collection, folders: list[str]) -> Collection:
    return dataclasses.replace(collection, attributes={**collection.attributes,
                                                       'folders': sorted(set(f for f in folders if f))})


def _renumbered(repository, ordered: list[CollectionItem], at: dt.datetime) -> None:
    """Positions 1..n in that order; only what changed is written."""
    for position, item in enumerate(ordered, start=1):
        current = repository.get_item(item.id)
        if current.position != position or current.folder != item.folder:
            repository.update_item(dataclasses.replace(item, position=position, updated_at=at))


def move_item(repository, item_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime, folder: str,
              before_id: str | None = None) -> CollectionItem:
    """To a folder of its collection ('' : its top), before another item or at the end."""
    item, collection = item_for(repository, item_id, actor_id, project_id)
    folder = clean_folder(folder)
    others = [i for i in sorted(repository.items([collection.id]), key=lambda i: i.position) if i.id != item.id]
    target = dataclasses.replace(item, folder=folder, updated_at=at)
    index = next((n for n, i in enumerate(others) if i.id == before_id), len(others))
    _renumbered(repository, others[:index] + [target] + others[index:], at)
    _touch(repository, collection, at)
    return repository.get_item(item.id)


def _folder_change(repository, collection_id: str, actor_id: str, project_id: str | None, at: dt.datetime,
                   folder: str, to: str, drop_own_docs: bool = False) -> Collection:
    """`folder` (and its subfolders) becomes `to`: its items and the empty ones it keeps."""
    collection = collection_for(repository, collection_id, actor_id, project_id)
    items = repository.items([collection.id])
    if folder not in folders_of(collection, items):
        raise NotFound(f'La carpeta «{folder}» no existe')
    for item in items:
        if inside(item.folder, folder):
            repository.update_item(dataclasses.replace(item, folder=moved(item.folder, folder, to), updated_at=at))
    kept = [moved(f, folder, to) for f in collection.attributes.get('folders') or []]
    docs = {}       # its documentation goes with it; a folder that goes away loses its own
    for path, text in (collection.attributes.get('folder_docs') or {}).items():
        if drop_own_docs and path == folder:
            continue
        if moved(path, folder, to):
            docs[moved(path, folder, to)] = text
    updated = _kept_folders(dataclasses.replace(collection, updated_at=at,
                                                attributes={**collection.attributes, 'folder_docs': docs}), kept)
    repository.update_collection(updated)
    return updated


def create_folder(repository, collection_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
                  path: str) -> Collection:
    collection = collection_for(repository, collection_id, actor_id, project_id)
    path = clean_folder(path)
    if not path:
        raise InvalidValue('La carpeta necesita un nombre')
    if len(path) > MAX_FOLDER:
        raise InvalidValue(f'La carpeta admite hasta {MAX_FOLDER} caracteres')
    if path in folders_of(collection, repository.items([collection.id])):
        raise Conflict(f'Ya existe la carpeta «{path}»')
    updated = _kept_folders(dataclasses.replace(collection, updated_at=at),
                            [*(collection.attributes.get('folders') or []), path])
    repository.update_collection(updated)
    return updated


def rename_folder(repository, collection_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
                  path: str, name: str) -> Collection:
    name = clean_folder(name)
    if not name or SEPARATOR in name:
        raise InvalidValue('Escribe solo el nombre de la carpeta (sin «/»)')
    parent = parent_of(path)
    return _folder_change(repository, collection_id, actor_id, project_id, at, path,
                          f'{parent}{SEPARATOR}{name}' if parent else name)


def move_folder(repository, collection_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
                path: str, into: str) -> Collection:
    """Into another folder ('' : the top); never into itself or one of its subfolders."""
    into = clean_folder(into)
    if inside(into, path):
        raise InvalidValue('Una carpeta no puede ir dentro de sí misma')
    name = path.split(SEPARATOR)[-1]
    return _folder_change(repository, collection_id, actor_id, project_id, at, path,
                          f'{into}{SEPARATOR}{name}' if into else name)


def delete_folder(repository, collection_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
                  path: str) -> Collection:
    """The folder goes; what it had goes up to the folder above it (nothing is deleted)."""
    return _folder_change(repository, collection_id, actor_id, project_id, at, path, parent_of(path),
                          drop_own_docs=True)


def document_folder(repository, collection_id: str, *, actor_id: str, project_id: str | None, at: dt.datetime,
                    path: str, docs: str) -> Collection:
    """A folder's documentation, in Markdown (WB-18); empty: it has none."""
    collection = collection_for(repository, collection_id, actor_id, project_id)
    if path not in folders_of(collection, repository.items([collection.id])):
        raise NotFound(f'La carpeta «{path}» no existe')
    kept = {k: v for k, v in (collection.attributes.get('folder_docs') or {}).items() if k != path}
    if (docs or '').strip():
        kept[path] = docs
    updated = dataclasses.replace(collection, updated_at=at, attributes={**collection.attributes, 'folder_docs': kept})
    repository.update_collection(updated)
    return updated


def documentation_of(repository, item_id: str, actor_id: str, project_id: str | None) -> list[tuple[str, str]]:
    """What the people wrote about where an item lives, outermost first: its collection and each folder above it
    (label, text); the item's own note is the item's documentation, not part of this."""
    item, collection = item_for(repository, item_id, actor_id, project_id)
    found = [(f'Colección «{collection.title}»', collection.description or '')]
    docs, path = collection.attributes.get('folder_docs') or {}, ''
    for name in (item.folder or '').split(SEPARATOR) if item.folder else []:
        path = f'{path}{SEPARATOR}{name}' if path else name
        found.append((f'Carpeta «{path}»', docs.get(path) or ''))
    return [(label, text.strip()) for label, text in found if text.strip()]
