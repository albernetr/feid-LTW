"""Collections from other API clients (WB-10): Postman v2.x (alone, or in a .zip with its environments), Bruno (its
folder as a .zip), Insomnia v4 and HAR. `read` tells the format by its content, never by the file's name."""
from __future__ import annotations

import io
import json
import zipfile

from . import bruno, har, insomnia, postman
from .model import ImportedCollection, ImportedEnvironment, ImportedRequest, ImportError_, Row, secret_name

__all__ = ['read', 'ImportedCollection', 'ImportedEnvironment', 'ImportedRequest', 'ImportError_', 'Row',
           'secret_name', 'FORMATS']

FORMATS = 'Postman (v2.1, .json o .zip con sus ambientes), Bruno (la carpeta en .zip), Insomnia (v4, .json) o HAR'
MAX_UNZIPPED = 50 * 1024 * 1024


def _json(raw: bytes):
    try:
        return json.loads(raw.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        return None


def _from_json(data, sensitive_headers) -> ImportedCollection:
    if postman.looks_like(data):
        return postman.parse(data)
    if insomnia.looks_like(data):
        return insomnia.parse(data)
    if har.looks_like(data):
        return har.parse(data, sensitive_headers)
    if postman.looks_like_environment(data):
        raise ImportError_('Es un ambiente de Postman, sin peticiones: ponlo en un .zip junto con su colección')
    if isinstance(data, dict) and data.get('__export_format') and data.get('__export_format') != 4:
        raise ImportError_('Exportación de Insomnia que no es v4: expórtala de nuevo en formato «Insomnia v4 (JSON)»')
    raise ImportError_(f'No se reconoce el contenido. Se importan: {FORMATS}')


def _from_zip(raw: bytes, sensitive_headers) -> ImportedCollection:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ImportError_('El .zip está dañado') from exc
    with archive:
        names = [i for i in archive.infolist() if not i.is_dir() and '..' not in i.filename.split('/')]
        if sum(i.file_size for i in names) > MAX_UNZIPPED:
            raise ImportError_('El .zip descomprimido pasa de 50 MB')
        bru = {i.filename: archive.read(i).decode('utf-8', 'replace') for i in names
               if i.filename.endswith('.bru') or i.filename.endswith('bruno.json')}
        if any(n.endswith('.bru') for n in bru):
            return bruno.parse(bru)
        documents = [d for d in (_json(archive.read(i)) for i in names if i.filename.endswith('.json')) if d is not None]
    collections = [d for d in documents if postman.looks_like(d)]
    if len(collections) == 1:
        return postman.parse(collections[0], [d for d in documents if postman.looks_like_environment(d)])
    if len(collections) > 1:
        raise ImportError_('El .zip trae varias colecciones de Postman: impórtalas de a una')
    if len(documents) == 1:
        return _from_json(documents[0], sensitive_headers)
    raise ImportError_(f'No se reconoce el contenido del .zip. Se importan: {FORMATS}')


def read(content: bytes, sensitive_headers=()) -> ImportedCollection:
    if content[:4] == b'PK\x03\x04':
        return _from_zip(content, sensitive_headers)
    data = _json(content)
    if data is None:
        raise ImportError_(f'El archivo no es JSON ni .zip. Se importan: {FORMATS}')
    return _from_json(data, sensitive_headers)
