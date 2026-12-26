"""The executive status report from the command line (CR-2):

    python run.py --status-report salida.html [--project NOMBRE] [--days N] [--notes TEXTO]

The extension decides the format (.html .md .json .pdf). Without --project it is the active project's. Exit code: 0
healthy (green or no data), 1 needs attention (amber or red), 2 wrong usage. It only calls capabilities (R4)."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

from feid_quality.capabilities import CapabilityError

from .arguments import Invoke, project_id as _project_id, take as _take

FLAG = '--status-report'
RAG = {'green': 'VERDE', 'amber': 'ÁMBAR', 'red': 'ROJO', 'grey': 'SIN DATOS'}
EXIT = {'green': 0, 'grey': 0, 'amber': 1, 'red': 1}
FORMATS = ('html', 'pdf', 'md', 'json')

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
