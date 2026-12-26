"""The package (.zip) that carries work between installations (CR-23): a manifest and one JSON record per file, in a
folder per kind. Reading one trusts nothing: every entry is checked and bounded before any of it is used. Plus what a
package never carries: the value of what is secret."""
from __future__ import annotations

import io
import json
import re
import zipfile
import zlib

from feid_quality.shared_kernel.errors import InvalidValue

FORMAT = 'ltw.package/1'
MANIFEST = 'manifest.json'
MAX_ENTRY_BYTES = 10_000_000
MAX_TOTAL_BYTES = 200_000_000
MAX_ENTRIES = 50_000
RECORD_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')

SENSITIVE_NAME = re.compile(r'token|password|passwd|secret|key|authorization|cookie', re.I)
_REFERENCE = re.compile(r'\{\{[^{}]+\}\}')
_SCHEME = re.compile(r'\b(bearer|basic|token|apikey)\b', re.I)


def only_references(value) -> bool:
    """A text that takes all it says from somewhere else («Bearer {{secret:API}}») gives nothing away."""
    return isinstance(value, str) and bool(_REFERENCE.search(value)) and \
        not _SCHEME.sub('', _REFERENCE.sub('', value)).strip()


def without_secrets(values: dict | None, sensitive=SENSITIVE_NAME.search) -> dict:
    """The values without those whose name is sensitive, unless they only refer to something."""
    return {k: v for k, v in (values or {}).items() if not sensitive(str(k)) or only_references(v)}


def write(manifest: dict, records: list[tuple[str, dict]]) -> bytes:
    """Whatever it writes, `read` takes back."""
    files = [(MANIFEST, {'format': FORMAT, **manifest})] + [(f'{kind}/{r["id"]}.json', r) for kind, r in records]
    if len(files) > MAX_ENTRIES:
        raise InvalidValue(f'El paquete tendría más de {MAX_ENTRIES} elementos: exporta por proyecto o sin el historial')
    out, total = io.BytesIO(), 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files:
            raw = json.dumps(content, ensure_ascii=False).encode('utf-8')
            total += len(raw)
            if len(raw) > MAX_ENTRY_BYTES or total > MAX_TOTAL_BYTES:
                raise InvalidValue('El paquete sería demasiado grande: exporta por proyecto o sin el historial')
            archive.writestr(name, raw)
    return out.getvalue()


def read(content: bytes, kinds) -> tuple[dict, dict[str, list[dict]]]:
    """(manifest, the records of each kind, in the order the package has them)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        raise InvalidValue('El archivo no es un ZIP válido')
    with archive:
        entries = archive.infolist()
        names = [e.filename for e in entries]
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL_BYTES:
            raise InvalidValue('El paquete es demasiado grande')
        if len(set(names)) != len(names):
            raise InvalidValue('El paquete tiene entradas duplicadas')
        if MANIFEST not in names:
            raise InvalidValue('No es un paquete de este programa: falta manifest.json')
        manifest = _json(archive, archive.getinfo(MANIFEST))
        if manifest.get('format') != FORMAT:
            raise InvalidValue(f'El formato del paquete no es {FORMAT}')
        records: dict[str, list[dict]] = {}
        for entry in entries:
            if entry.filename == MANIFEST:
                continue
            kind, _, name = entry.filename.partition('/')
            stem = name.removesuffix('.json')
            if (entry.external_attr >> 16) & 0o170000 == 0o120000 or kind not in kinds or stem == name \
                    or not RECORD_ID.fullmatch(stem):
                raise InvalidValue(f'El paquete tiene una entrada que no es suya: {entry.filename[:120]}')
            record = _json(archive, entry)
            if record.get('id') != stem:
                raise InvalidValue(f'El nombre de {entry.filename} no coincide con su id')
            records.setdefault(kind, []).append(record)
    return manifest, records


def _json(archive: zipfile.ZipFile, entry: zipfile.ZipInfo) -> dict:
    """Never more bytes than allowed, whatever the entry says it has."""
    try:
        with archive.open(entry) as file:
            raw = file.read(MAX_ENTRY_BYTES + 1)
    except (RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError, zlib.error):   # damaged, or locked
        raise InvalidValue(f'No se pudo leer {entry.filename[:120]}')
    if len(raw) > MAX_ENTRY_BYTES:
        raise InvalidValue(f'La entrada {entry.filename[:120]} es demasiado grande')
    try:
        found = json.loads(raw)
    except (ValueError, RecursionError):
        raise InvalidValue(f'JSON inválido en {entry.filename[:120]}')
    if not isinstance(found, dict):
        raise InvalidValue(f'Registro inválido en {entry.filename[:120]}')
    return found
