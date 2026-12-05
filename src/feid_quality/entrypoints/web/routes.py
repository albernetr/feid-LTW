"""The routes of the web: each screen registers its pages here, once, when the
application starts, and so do the files the web serves (the evidence of the history)."""
from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components.editors import set_file_saver
from feid_quality.entrypoints.web.defects import screen as defects
from feid_quality.entrypoints.web.execution import datasets, history, schedules
from feid_quality.entrypoints.web.execution.environments import screen as environments
from feid_quality.entrypoints.web.execution.summary import screen as summary
from feid_quality.entrypoints.web.exploration import observer
from feid_quality.entrypoints.web.governance import connectors, models, portable, storage, users
from feid_quality.entrypoints.web.materialization import workflows
from feid_quality.entrypoints.web.materialization.workbench import screen as workbench
from feid_quality.entrypoints.web.projects import features, screen as projects, sequences
from feid_quality.entrypoints.web.representation.designer import editor as designer
from feid_quality.entrypoints.web.representation import reports, spec_viewer
from feid_quality.entrypoints.web.requirements import screen as requirements
from feid_quality.entrypoints.web.shared import files
from feid_quality.entrypoints.web.shell import login
from feid_quality.entrypoints.web.shell.frame import STATIC_ROUTE
from feid_quality.entrypoints.web.shell.home import screen as home
from feid_quality.entrypoints.web.test_design import screen as specifications, suites
from feid_quality.entrypoints.web.test_items import components, module_groups
from feid_quality.platform.files import evidence_folder

EVIDENCE_ROUTE = '/evidence/{record_id}/{filename}'


def evidence_file(record_id: str, filename: str) -> FileResponse:
    """A screenshot, trace, video or report view of an entry of the history, only from inside the evidence folder
    and only if it belongs to that entry."""
    try:
        return FileResponse(evidence_folder.resolve(session.evidence_folder(), record_id, filename))
    except FileNotFoundError:
        raise HTTPException(404, 'Evidencia no disponible')
    except ValueError:
        raise HTTPException(400, 'Solicitud inválida')


STATIC_FOLDER = Path(__file__).resolve().parent / 'static'


def register() -> None:
    set_file_saver(files.store)
    app.add_static_files(STATIC_ROUTE, STATIC_FOLDER)
    app.get(EVIDENCE_ROUTE)(evidence_file)
    login.register()
    home.register()
    summary.register()
    projects.register()
    module_groups.register()
    components.register()
    environments.register()
    requirements.register()
    specifications.register()
    designer.register()
    features.register()
    workflows.register()
    suites.register()
    observer.register()
    schedules.register()
    sequences.register()
    datasets.register()
    connectors.register()
    history.register()
    defects.register()
    portable.register()
    models.register()
    storage.register()
    users.register()
    reports.register()
    spec_viewer.register()
    workbench.register()
