"""`python run.py`: the web application, the scheduler or one of the commands."""
from __future__ import annotations

import os
import sys

from feid_quality.entrypoints.cli import agents, explore, reset, status_report, storage
from feid_quality.platform.config.data_dir import feid_quality_data_dir
from feid_quality.shared_kernel.errors import DomainError

from .installation import Installation, throwaway_agent

HELP = """Uso: python run.py [comando]

  (sin comando)                                     la aplicación, en http://127.0.0.1:8080
  --scheduler                                       el programador (uno por instalación)
  --run | --validate spec.json | --schema           el protocolo de agentes (AGENTS.md)
  --status-report reporte.html [--project N] [--days 14]   el reporte ejecutivo de estado
  --explore --project N --module N [--environment N] [--save]   explora el contrato de un componente, solo lecturas
  --reset-workspace --yes [--keep-evidence]         empieza de cero (irreversible)
  --check-storage                                   qué base está en uso y si conecta
  --prepare-storage --yes                           crea o actualiza la base de Azure SQL para esta versión
"""


def _speak_utf8() -> None:
    """What is piped (to a file, a CI, another agent) is UTF-8, whatever the console of this machine speaks."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and not os.environ.get('PYTHONIOENCODING'):
            stream.reconfigure(encoding='utf-8')


def _run(argv: list[str], installation: Installation) -> int:
    def given(*flags: str) -> bool:
        return any(flag in argv for flag in flags)

    if given('--help', '-h'):
        print(HELP)
        return 0
    if given('--check-storage', '--prepare-storage'):
        return storage.main(argv, installation.storage)
    if given(status_report.FLAG):
        return status_report.main(argv, installation.local)
    if given(explore.FLAG):
        return explore.main(argv, installation.local)
    if given(reset.FLAG):
        return reset.main(argv, installation.local)
    if given(*agents.FLAGS):
        return agents.main(argv, installation.agent, throwaway_agent)
    if given('--scheduler'):
        from feid_quality.entrypoints.cli import scheduler
        from .scheduler import any_due, scheduler_lock
        return scheduler.main(installation.scheduler, scheduler_lock(installation.folder), any_due(installation.runtime))
    from . import web      # it brings the web server: only for the application
    web.start(installation)
    return 0


def main(argv: list[str]) -> int:
    _speak_utf8()
    try:
        return _run(argv, Installation(feid_quality_data_dir()))
    except DomainError as exc:     # what is wrong with the database, before anything starts
        print(f'No se pudo abrir la base de datos: {exc.message}\n'
              'Comprueba la conexión con «python run.py --check-storage», o arranca con la base local poniendo la '
              'variable de entorno LTW_BACKEND=sqlite.', file=sys.stderr)
        return 1
