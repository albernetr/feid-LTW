"""What the command-line entry points share: reading a flag and finding the project it names."""
from __future__ import annotations

import sys
from typing import Callable

Invoke = Callable[..., dict]


def take(args: list[str], flag: str, default=None):
    """The value after `flag` (removing both from `args`), or `default` when the flag is not there."""
    if flag in args:
        index = args.index(flag)
        value = args[index + 1] if index + 1 < len(args) else default
        del args[index:index + 2]
        return value
    return default


def project_id(invoke: Invoke, name: str | None) -> str | None:
    """The project named (ignoring capitalization) or, without a name, the active one; None after saying why."""
    if not name:
        found = invoke('projects.active.get')['project_id']
        if not found:
            print('No hay un proyecto activo: indica --project NOMBRE', file=sys.stderr)
        return found
    projects = invoke('projects.list')['projects']
    match = next((p for p in projects if p['name'].strip().lower() == name.strip().lower()), None)
    if match is None:
        print(f'No existe el proyecto «{name}». Disponibles: ' + ', '.join(p['name'] for p in projects), file=sys.stderr)
        return None
    return match['id']
