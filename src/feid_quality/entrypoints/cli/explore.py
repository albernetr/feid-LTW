"""The automatic exploration of a component's contract from the command line (CR-6):

    python run.py --explore --project NOMBRE --module NOMBRE [--environment NOMBRE] [--header 'Nombre: valor']
                  [--save] [--report salida.md]

Only reads (GET) are called. Without --environment it is the project's only one. --save keeps the tests it built in
the project (updated, not duplicated, on the next exploration). Exit code: 0 everything matches the contract, 1 some
reads need review, 2 wrong usage. It only calls capabilities (R4)."""
from __future__ import annotations

import sys
from pathlib import Path

from feid_quality.capabilities import CapabilityError

from .arguments import Invoke, project_id as _project_id, take

FLAG = '--explore'


def _named(items: list[dict], name: str) -> dict | None:
    return next((i for i in items if (i.get('name') or '').strip().lower() == name.strip().lower()), None)


def main(argv: list[str], invoke: Invoke) -> int:
    args = [a for a in argv if a != FLAG]
    project_name, component_name, environment_name = take(args, '--project'), take(args, '--module'), take(args, '--environment')
    report_path, save = take(args, '--report'), '--save' in args
    headers = {}
    while '--header' in args:
        name, _, value = (take(args, '--header') or '').partition(':')
        headers[name.strip()] = value.strip()
    if not project_name or not component_name:
        print('Indica --project NOMBRE y --module NOMBRE', file=sys.stderr)
        return 2
    try:
        pid = _project_id(invoke, project_name)
        if not pid:
            return 2
        components = [c['item'] for c in invoke('test_items.components.list', {}, project_id=pid)['components']]
        component = _named(components, component_name)
        if component is None:
            print(f'No existe el componente «{component_name}» en «{project_name}»', file=sys.stderr)
            return 2
        environments = invoke('execution.environments.list', {}, project_id=pid)['environments']
        environment = _named(environments, environment_name) if environment_name else (
            environments[0] if len(environments) == 1 else None)
        if environment is None:
            print('Indica --environment NOMBRE (hay más de un ambiente, o ninguno, en el proyecto)' if environments
                  else 'El proyecto no tiene ambientes', file=sys.stderr)
            return 2
        payload = {'test_item_id': component['id'], 'environment_id': environment['id'], 'headers': headers}
        plan = invoke('exploration.contract.plan', payload, project_id=pid)
        results = [invoke('exploration.contract.probe', {**payload, 'entry': entry}, project_id=pid)
                   for entry in plan['ready']]
        text = invoke('exploration.contract.report', {
            'test_item_id': component['id'], 'blocked': plan['blocked'],
            'results': [{key: r[key] for key in ('operation', 'classification', 'http_status', 'error')} for r in results]},
            project_id=pid)['markdown']
        print(text)
        if report_path:
            Path(report_path).write_text(text, encoding='utf-8')
        if save and results:
            saved = invoke('exploration.contract.save', {'test_item_id': component['id'], 'environment_id': environment['id'],
                                                         'tests': [r['test'] for r in results]}, project_id=pid)
            print(f'\n{saved["saved"]} caso(s) guardados en el proyecto.')
    except (CapabilityError, ValueError) as exc:
        print(getattr(exc, 'message', None) or str(exc), file=sys.stderr)
        return 2
    return 1 if any(r['classification'] != 'passed' for r in results) else 0
