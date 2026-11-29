"""The workspace package (.zip) of Import / Export (CR-23): what never leaves it (secrets, sensitive headers) and how it
is read back, moved from the v1 `core` as it was."""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlparse

SENSITIVE_NAME = re.compile(r'token|password|passwd|secret|key|authorization|cookie', re.I)
from feid_quality.modules.execution.api import SENSITIVE_HEADERS as _SENSITIVE_HEADERS


UUID_RE = re.compile(r'^[0-9a-fA-F-]{8,64}$')


MAX_ENTRY_BYTES = 10_000_000


MAX_TOTAL_BYTES = 100_000_000


MAX_ENTRIES = 5000


def _sanitize_for_export(table, obj):
    obj = copy.deepcopy(obj)
    if table == 'environments':
        obj.pop('secrets', None)
        obj.pop('ui_session_saved_at', None)   # la sesión en sí vive en el llavero de ESTA máquina, bajo el id actual del ambiente — importarla con otro id (o en otra máquina) no la trae consigo
        obj['variables'] = {k: v for k, v in obj.get('variables', {}).items() if not SENSITIVE_NAME.search(k)}
    elif table == 'schedules':
        obj['enabled'] = False
    elif table == 'cases':
        obj['headers'] = {k: v for k, v in (obj.get('headers') or {}).items() if k.lower() not in _SENSITIVE_HEADERS}
    elif table == 'runs':
        for key in ('request', 'response', 'screenshot', 'trace'):
            obj.pop(key, None)
    elif table == 'modules':
        obj.pop('source_spec', None)
    return obj


def _safe_entry_name(name):
    return not (name.startswith('/') or '\\' in name or '..' in name.split('/') or ':' in name or '\x00' in name)


def read_package(source, portable_tables=()):
    """Validates a ZIP without touching the database. Returns {'manifest', 'records': [(table, obj)]}."""
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile:
        raise ValueError('El archivo no es un ZIP válido.')
    with archive as z:
        entries = z.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL_BYTES:
            raise ValueError('Paquete demasiado grande.')
        names = [e.filename for e in entries]
        if len(set(names)) != len(names):
            raise ValueError('Paquete con entradas duplicadas.')
        if 'manifest.json' not in names:
            raise ValueError('Falta manifest.json.')
        records, manifest = [], None
        for e in entries:
            if not _safe_entry_name(e.filename) or e.is_dir():
                raise ValueError('Entrada ZIP inválida.')
            if (e.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Entrada ZIP inválida (enlace simbólico).')
            if e.file_size > MAX_ENTRY_BYTES or (e.compress_size and e.file_size / e.compress_size > 200 and e.file_size > 100_000):
                raise ValueError('Entrada ZIP sospechosa (tamaño/ratio).')
            raw = z.open(e).read(MAX_ENTRY_BYTES + 1)
            if len(raw) > MAX_ENTRY_BYTES:
                raise ValueError('Entrada ZIP demasiado grande.')
            try:
                obj = json.loads(raw)
            except ValueError:
                raise ValueError(f'JSON inválido en {e.filename}.')
            if e.filename == 'manifest.json':
                manifest = obj
                continue
            parts = e.filename.split('/')
            if len(parts) != 2 or parts[0] not in portable_tables or not parts[1].endswith('.json'):
                raise ValueError('Entrada ZIP inválida.')
            if not isinstance(obj, dict) or not isinstance(obj.get('id'), str) or not UUID_RE.fullmatch(obj['id']):
                raise ValueError(f'Registro inválido en {e.filename}.')
            if 'name' in obj and not isinstance(obj['name'], str):
                raise ValueError(f'Nombre inválido en {e.filename}.')
            if parts[1] != obj['id'] + '.json':
                raise ValueError(f'El nombre de {e.filename} no coincide con su id.')
            if 'case_ids' in obj and (not isinstance(obj['case_ids'], list) or not all(isinstance(x, str) for x in obj['case_ids'])):
                raise ValueError(f'case_ids inválido en {e.filename}.')
            records.append((parts[0], obj))
    if not isinstance(manifest, dict) or manifest.get('format') != 'local-test-workspace' or manifest.get('schema_version') != 1:
        raise ValueError('Formato o versión incompatible.')
    return {'manifest': manifest, 'records': records}
