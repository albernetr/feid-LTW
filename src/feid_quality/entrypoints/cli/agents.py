"""`run.py --run`, `--validate` and `--schema`: the agents' protocol from the command line (AGENTS.md, CR-28). File in, file
out, and an exit code."""
from __future__ import annotations

import json
import sys
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Callable

from feid_quality.entrypoints.agents import protocol

from .arguments import Invoke, take

FLAGS = ('--run', '--validate', '--schema')
PASSED, FAILED, INVALID = 0, 1, 2
HELP = """Uso:
  python run.py --validate spec.json                 valida (sale 0 si es válida, 2 si no)
  python run.py --run spec.json [opciones]           importa y ejecuta; sale 0 si todo pasa, 1 si hay fallos, 2 si la spec es inválida
  python run.py --schema                             imprime el JSON Schema de ltw.spec/1
Opciones de --run:
  --report out.json     informe ltw.report/1 (con un ltw.failure/1 por fallo)     --md out.md      briefs de fallos en Markdown
  --junit out.xml       JUnit XML para CI                                          --base-url URL   reemplaza la URL de todos los ambientes
  --only-failed r.json  re-ejecuta solo lo que falló en un informe anterior        --persist        guarda en el workspace compartido (si no, base temporal)
  --project NOMBRE      proyecto destino con --persist (por defecto «Agente»)
"""


class _Unreadable(Exception):
    pass


def _read(path: str):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except OSError as exc:
        raise _Unreadable(f'No se pudo leer {path}: {exc}') from exc
    except ValueError as exc:
        raise _Unreadable(f'{path} no es JSON válido: {exc}') from exc


def _write(path: str | None, text: str) -> None:
    if path:
        Path(path).write_text(text, encoding='utf-8')


def _print(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main(argv: list[str], shared: Invoke, throwaway: Callable[[], AbstractContextManager[Invoke]]) -> int:
    """`shared`: a capability of the installation, as the agent; `throwaway()`: of one that leaves no trace."""
    args = list(argv)
    try:
        if '--schema' in args:
            with throwaway() as invoke:
                _print(protocol.schema(invoke))
            return PASSED
        checked, path = take(args, '--validate'), take(args, '--run')
        if not checked and not path:
            print(HELP)
            return INVALID
        if checked:
            return _validate(_read(checked), throwaway)
        return _run(path, args, shared, throwaway)
    except _Unreadable as exc:
        print(exc, file=sys.stderr)
        return INVALID


def _validate(spec, throwaway) -> int:
    with throwaway() as invoke:
        result = protocol.validate(invoke, spec)
    _print(result)
    return PASSED if result['valid'] else INVALID


def _run(path: str, args: list[str], shared: Invoke, throwaway) -> int:
    report_path, md_path, junit_path = take(args, '--report'), take(args, '--md'), take(args, '--junit')
    base_url, previous, project = take(args, '--base-url'), take(args, '--only-failed'), take(args, '--project')
    spec = _read(path)
    only = None
    if previous:
        only = [f['case']['name'] for f in _read(previous).get('failures', [])]
        if not only:
            print('El informe anterior no tiene fallos: no hay nada que volver a ejecutar.')
            return PASSED
    options = {'project': project, 'base_url': base_url, 'only': only,
               'rerun_command': f'python run.py --run {path}' + (f' --base-url {base_url}' if base_url else '')}
    try:
        if '--persist' in args:
            report = protocol.run(shared, spec, **options)
        else:
            with throwaway() as invoke:
                report = protocol.run(invoke, spec, **options)
    except protocol.Rejected as exc:
        print(json.dumps({'valid': False, 'errors': exc.errors}, indent=2, ensure_ascii=False), file=sys.stderr)
        return INVALID
    _write(report_path, json.dumps(report, indent=2, ensure_ascii=False))
    _write(md_path, '\n\n---\n\n'.join(f['brief_markdown'] for f in report['failures']) or '# Sin fallos\n')
    _write(junit_path, protocol.junit(report))
    s = report['summary']
    print(f'{s["status"].upper()}: {s["passed"]} pasaron, {s["failed"]} fallaron, {s["error"]} con error ({s["total"]} en total, '
          f'{s["duration_ms"]} ms)')
    for failure in report['failures']:
        print(f'  ✗ {failure["title"]}  [{failure["diagnosis"]["category"]}]')
    return PASSED if s['status'] == 'passed' else FAILED
