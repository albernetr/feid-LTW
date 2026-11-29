"""The v1 hosts the executive summary, which lives in `feid_quality.entrypoints.web.execution.summary` (CR-2): it
hands in the observed interfaces (until CR-16 moves the observer), tells whether the scheduler runs and opens a
run's detail. Everything here disappears with `app/`."""
from contextlib import contextmanager

from feid_quality.entrypoints.web.execution.summary import host as summary_host, screen

from .. import automation, core, observer, v2_bridge
from .common import frame, protected_page, require_project, show_run
from .connectors_host import blocking


class V1SummaryHost:
    def invoke(self, capability_id, payload=None, *, project_id=None):
        return v2_bridge.invoke(capability_id, payload, project_id=project_id)

    def run_blocking(self, capability_id, payload=None, *, project_id=None):
        return blocking(capability_id, payload, project_id=project_id)

    def active_project_id(self):
        project_id = core.get_active_project_id()
        return project_id if project_id and core.get_project(project_id) else None

    @contextmanager
    def frame(self, title, route, **options):
        with frame(title, route, **options):
            yield

    def require_project(self):
        return require_project()

    def observed_modules(self, project_id):
        return observer.module_summaries(project_id)

    def scheduler_active(self):
        return automation.scheduler_active()

    def show_run(self, run_id):
        run = core.get('runs', run_id)
        if run is None:
            raise ValueError('Esa ejecución ya no está en el historial')
        show_run(run)


summary_host.set_host(V1SummaryHost())


@protected_page(screen.ROUTE)
def summary_route():
    screen.summary_page()
