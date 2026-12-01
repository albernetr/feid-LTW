"""The folder where executions keep their evidence files (screenshots, traces, videos). A storage path is always
relative to it; nothing outside the folder is ever touched."""
from __future__ import annotations

import logging
import os
import re
import uuid
from pathlib import Path

_log = logging.getLogger(__name__)
UUID = re.compile(r'[0-9a-fA-F-]{8,64}')   # the ids the history has always used


def discard(folder: Path, storage_paths: list[str]) -> int:
    """Removes the files that are still there; returns how many went. A path that escapes the folder is ignored."""
    root = Path(folder).resolve()
    removed = 0
    for storage_path in storage_paths:
        target = (root / storage_path).resolve()
        if not target.is_relative_to(root) or target == root:
            _log.warning('Evidence path outside its folder ignored: %s', storage_path)
            continue
        if target.is_file():
            target.unlink()
            removed += 1
    return removed


def clear(folder: Path) -> None:
    """Everything in it. A file someone has open stays, and the log says so."""
    folder = Path(folder)
    for target in sorted(folder.rglob('*'), key=lambda p: len(p.parts), reverse=True) if folder.is_dir() else []:
        try:
            target.rmdir() if target.is_dir() and not target.is_symlink() else target.unlink()
        except OSError as exc:
            _log.warning('Evidence not removed: %s (%s)', target, exc)


def resolve(folder: Path, record_id: str, filename: str) -> Path:
    """The evidence file of an entry of the history, only if it lives right inside the folder and belongs to that
    entry (its name starts with the entry's id). ValueError when the request is not allowed; FileNotFoundError when
    the file is gone (purged)."""
    if not UUID.fullmatch(record_id or ''):
        raise ValueError('Identificador de ejecución inválido')
    base = Path(folder).resolve()
    target = (base / Path(filename or '').name).resolve()
    if target.parent != base or not target.name.startswith(record_id):
        raise ValueError('Ruta de evidencia no permitida')
    if not target.is_file():
        raise FileNotFoundError('La evidencia ya no existe (puede haber sido purgada)')
    return target


def usable(path: str) -> Path:
    """The folder a person chose, if it can be written to. ValueError says why not."""
    value = (path or '').strip()
    if not value:
        raise ValueError('Indica una carpeta')
    if not Path(value).is_dir():
        raise ValueError(f'«{value}» no es una carpeta existente')
    if not os.access(value, os.W_OK):
        raise ValueError(f'No se puede escribir en «{value}»')
    return Path(value)


def save_unique(folder: Path, filename: str, content: bytes | str) -> Path:
    """Writes into a folder the person chose (their team's evidence folder), with a readable name and never over an
    existing file (a numeric suffix is added). Separators and reserved characters in the name are replaced, so a
    case name like «GET /api/users/2» stays one file inside that folder."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f'La carpeta de evidencia ya no existe: {folder}')
    safe_name = re.sub(r'[\/:*?"<>|]+', '_', filename or '').strip() or 'evidencia'
    stem, suffix = Path(safe_name).stem, Path(safe_name).suffix
    target, n = folder / safe_name, 1
    while target.exists():
        target, n = folder / f'{stem}-{n}{suffix}', n + 1
    if isinstance(content, str):
        target.write_text(content, encoding='utf-8')
    else:
        target.write_bytes(content)
    return target


def keep(folder: Path, filename: str, content: bytes) -> dict:
    """A file someone attaches (an image of a document, a field's attachment), under an id of its own so it can be
    served like an entry's evidence. Answers {id, filename, size}."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid.uuid4())
    safe_name = re.sub(r'[\\/:*?"<>|]+', '_', filename or 'archivo').strip() or 'archivo'
    (folder / f'{file_id}-{safe_name}').write_bytes(content)
    return {'id': file_id, 'filename': safe_name, 'size': len(content)}
