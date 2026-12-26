"""The web application of an installation."""
from __future__ import annotations

import os

from nicegui import app, ui

from feid_quality.entrypoints.http_api import agents as agents_api
from feid_quality.entrypoints.web import routes, session
from feid_quality.modules.execution import api as execution

from .installation import Installation

HOST, PORT = '127.0.0.1', 8080     # this machine only: never exposed to a network
TITLE = 'Local Test Workspace'


def register(installation: Installation) -> None:
    """Its routes. The database is opened now: what is wrong with it is said at once."""
    runtime = installation.runtime

    def invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        return installation.as_(installation.person(session.signed_in_id()))(capability_id, payload, project_id=project_id)

    def in_background(capability_id: str, payload: dict | None = None, *, project_id: str | None = None):
        call = installation.as_(installation.person(session.signed_in_id()))
        return lambda later=None: call(capability_id, payload if later is None else later, project_id=project_id)

    session.configure(invoke, data_folder=lambda: installation.folder, background=in_background)
    routes.register()
    agents_api.register(app, installation.agent)
    execution.log_event('app.opened', backend=runtime.engine.dialect.name)


def start(installation: Installation) -> None:
    register(installation)
    port = int(os.environ.get('LTW_PORT') or PORT)
    execution.log_event('app.started', host=HOST, port=port)
    ui.run(title=TITLE, host=HOST, port=port, show=os.environ.get('LTW_SHOW', '1') != '0', reload=False, language='es',
           storage_secret=os.environ.get('LTW_STORAGE_SECRET', 'local-workspace-only'))
