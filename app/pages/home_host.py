"""The v1 hosts Inicio, which lives in `feid_quality.entrypoints.web.shell.home` (CR-1): it counts the components and
environments that still live in the v1, tells whether the scheduler is running and opens an execution's detail.
Everything here disappears with `app/`."""
from contextlib import contextmanager

from feid_quality.entrypoints.web.shell.home import host as home_host, screen

from .. import automation, core, v2_bridge
from .common import frame, protected_page, show_run


class V1HomeHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        project_id = core.get_active_project_id()
        return project_id if project_id and core.get_project(project_id) else None

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def legacy_counts(self, project_id):
        return {t: len(core.list_project_items(t, project_id)) for t in ('modules', 'environments')}

    def scheduler_active(self):
        return automation.scheduler_active()

    def data_folder(self):
        return str(core.ROOT)

    def show_execution(self, execution_id):
        run = core.get('runs', execution_id)
        if run is None:
            raise ValueError('Esa ejecución ya no está en el historial')
        show_run(run)


home_host.set_host(V1HomeHost())


@protected_page(screen.ROUTE)
def home_route():
    screen.home_page()
