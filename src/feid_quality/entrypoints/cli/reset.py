"""`run.py --reset-workspace --yes [--keep-evidence]`: the workspace starts from zero."""
from __future__ import annotations

import sys

from feid_quality.capabilities import CapabilityError

from .arguments import Invoke

FLAG = '--reset-workspace'


def main(argv: list[str], invoke: Invoke) -> int:
    if '--yes' not in argv:
        print('Esto borra TODO el workspace (proyectos, casos, historial…) y no se puede deshacer.\n'
              'Vuelve a ejecutar con --reset-workspace --yes para confirmar (agrega --keep-evidence para conservar capturas y '
              'trazas).', file=sys.stderr)
        return 2
    try:
        invoke('workspace.reset', {'confirmation': 'REINICIAR', 'keep_evidence': '--keep-evidence' in argv})
    except CapabilityError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    print('Workspace reiniciado.')
    return 0
