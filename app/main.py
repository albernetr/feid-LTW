"""Local NiceGUI application. Run: python run.py"""
import os
from nicegui import app, ui
from . import core, logs, v2_bridge
from feid_quality.entrypoints.web.design_system.demos import assistant as _assistant_demo, layouts as _layouts_demo  # noqa: F401
from feid_quality.entrypoints.http_api import agents as _agents_api
from feid_quality.entrypoints.web import routes as _web_routes, session as _web_session

_web_session.configure(v2_bridge.invoke, data_folder=lambda: core.ROOT, background=v2_bridge.background_invoke)
_web_routes.register()

if core.migrate_legacy_data():
    logs.event('workspace.migrated', source=str(core.LEGACY_ROOT), target=str(core.ROOT))
v2_bridge.runtime()     # the database is opened now: what is wrong with it is said at once
_agents_api.register(app, v2_bridge.agent_invoke)


def start(host='127.0.0.1', port=None, show=True):
    """Binds to loopback by default; never expose this app to untrusted networks."""
    port = port or int(os.environ.get('LTW_PORT', 8080))
    logs.event('app.started', host=host, port=port)
    ui.run(title='Local Test Workspace', host=host, port=port, show=show, reload=False,
           storage_secret=os.environ.get('LTW_STORAGE_SECRET', 'local-workspace-only'))
