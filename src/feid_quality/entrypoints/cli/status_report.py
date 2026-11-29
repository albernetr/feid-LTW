"""The executive status report from the command line (CR-2):

    python run.py --status-report salida.html [--project NOMBRE] [--days N] [--notes TEXTO]

The extension decides the format (.html .md .json .pdf). Without --project it is the active project's. Exit code: 0
healthy (green or no data), 1 needs attention (amber or red), 2 wrong usage. It only calls capabilities (R4)."""
from __future__ import annotations

import base64
import sys
from pathlib import Path
from typing import Callable

from feid_quality.capabilities import CapabilityError

FLAG = '--status-report'
RAG = {'green': 'VERDE', 'amber': 'ÁMBAR', 'red': 'ROJO', 'grey': 'SIN DATOS'}
EXIT = {'green': 0, 'grey': 0, 'amber': 1, 'red': 1}
FORMATS = ('html', 'pdf', 'md', 'json')

Invoke = Callable[..., dict]


def _take(args: list[str], flag: str, default=None):
    if flag in args:
        index = args.index(flag)
        value = args[index + 1] if index + 1 < len(args) else default
        del args[index:index + 2]
        return value
    return default


def _project_id(invoke: Invoke, name: str | None) -> str | None:
    """The project named (ignoring capitalization) or, without a name, the active one; None after saying why."""
    if not name:
        project_id = invoke('projects.active.get')['project_id']
        if not project_id:
            print('No hay un proyecto activo: indica --project NOMBRE', file=sys.stderr)
        return project_id
    projects = invoke('projects.list')['projects']
    match = next((p for p in projects if p['name'].strip().lower() == name.strip().lower()), None)
    if match is None:
        print(f'No existe el proyecto «{name}». Disponibles: ' + ', '.join(p['name'] for p in projects), file=sys.stderr)
        return None
    return match['id']


def main(argv: list[str], invoke: Invoke) -> int:
    args = list(argv)
    destination, project_name = _take(args, FLAG), _take(args, '--project')
    days, notes = _take(args, '--days', '14'), _take(args, '--notes', '')
    if not destination:
        print('Indica el archivo de salida: --status-report reporte.html', file=sys.stderr)
        return 2
    try:
        days = int(days)
        if not 1 <= days <= 365:
            raise ValueError
    except ValueError:
        print('--days debe ser un entero entre 1 y 365', file=sys.stderr)
        return 2
    kind = Path(destination).suffix.lower().lstrip('.')
    kind = 'md' if kind == 'markdown' else kind
    try:
        project_id = _project_id(invoke, project_name)
        if not project_id:
            return 2
        if kind not in FORMATS:
            print('Formato no reconocido (html, md, json o pdf)', file=sys.stderr)
            return 2
        out = invoke('execution.status_report.export', {'days': days, 'notes': notes or '', 'format': kind},
                     project_id=project_id)
    except (CapabilityError, ValueError) as exc:
        print(getattr(exc, 'message', None) or str(exc), file=sys.stderr)
        return 2
    Path(destination).write_bytes(base64.b64decode(out['content_base64']))
    print(f'{RAG[out["rag"]]}: {out["headline"]}\nReporte: {destination}')
    return EXIT[out['rag']]
