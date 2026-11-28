"""The v1 hosts «Integraciones», which lives in `feid_quality.entrypoints.web.governance.connectors` (E6.4b): it
stores secrets in the system credential store and runs the capabilities that talk to a tracker outside the event
loop, as the person using the screen. Replaces the v1 integrations page. Everything here disappears with `app/`."""
from contextlib import contextmanager

from feid_quality.entrypoints.web.governance import connectors as screen

from .. import core, v2_bridge
from .common import frame, protected_page


def blocking(capability_id, payload=None, *, project_id=None):
    """A capability to run in a thread: the person is taken now (a thread has no session)."""
    actor = v2_bridge.current_actor()
    return lambda: v2_bridge.invoke(capability_id, payload, project_id=project_id, actor=actor)


class V1ConnectorsHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        project_id = core.get_active_project_id()
        return project_id if project_id and core.get_project(project_id) else None

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def secret_names(self):
        return core.secret_names()

    def set_secret(self, name, value):
        core.secret_set(name, value)

    def run_blocking(self, capability_id, payload=None, *, project_id=None):
        return blocking(capability_id, payload, project_id=project_id)


screen.set_host(V1ConnectorsHost())


@protected_page(screen.ROUTE)
def integrations_route():
    screen.integrations_page()


@protected_page(f'{screen.ROUTE}/edit')
def integration_edit_route(id: str = ''):
    """The old editor of one integration: the connectors are edited in the page itself now."""
    from nicegui import ui
    ui.navigate.to(screen.ROUTE)
