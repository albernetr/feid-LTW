"""Local NiceGUI application. Run: python run.py"""
import os
from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, ui
from . import core, logs
from feid_quality.entrypoints.web.design_system.demos import assistant as _assistant_demo, layouts as _layouts_demo  # noqa: F401
from feid_quality.entrypoints.web import routes as _web_routes
from .pages import widgets_host, chat_page_host, observer_page_host, workbench_host, defects_host, summary_host, home_host, test_items_host, environments_host, features_host, suites_host, suite_groups_host, schedules_host, runs_host, portable_host, llm_models_host, sequences_host, datasets_host, connectors_host, login_host, users_host, storage_settings_host, requirements_host, test_design_host, spec_viewer_host, reports_host, report_designer  # noqa: F401  (registers routes)

_web_routes.register()

if core.migrate_legacy_data():
    logs.event('workspace.migrated', source=str(core.LEGACY_ROOT), target=str(core.ROOT))
core.initialize()
from . import agent  # noqa: E402
agent.register_api(app)


@app.get('/evidence/{run_id}/{filename}')
def evidence(run_id: str, filename: str):
    """Serves a screenshot/trace only if it is inside the evidence directory and belongs to the run."""
    try:
        return FileResponse(core.evidence_path(run_id, filename))
    except FileNotFoundError:
        raise HTTPException(404, 'Evidencia no disponible')
    except ValueError:
        raise HTTPException(400, 'Solicitud inválida')


def start(host='127.0.0.1', port=None, show=True):
    """Binds to loopback by default; never expose this app to untrusted networks."""
    port = port or int(os.environ.get('LTW_PORT', 8080))
    logs.event('app.started', host=host, port=port)
    ui.run(title='Local Test Workspace', host=host, port=port, show=show, reload=False,
           storage_secret=os.environ.get('LTW_STORAGE_SECRET', 'local-workspace-only'))
