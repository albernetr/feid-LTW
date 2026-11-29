"""The v1 hosts Proyectos, which lives in `feid_quality.entrypoints.web.projects` (CR-4): it forwards each call the screens make
into a v1 engine, and registers their routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.projects import host as _host

from .. import automation, core
from .common import fmt_time, frame, protected_page


class V1ProjectsHost:
    @staticmethod
    def adopt_unassigned(*args, **kwargs):
        return core.adopt_unassigned(*args, **kwargs)

    @staticmethod
    def component_kind_label(*args, **kwargs):
        return core.component_kind_label(*args, **kwargs)

    @staticmethod
    def create_project(*args, **kwargs):
        return core.create_project(*args, **kwargs)

    @staticmethod
    def delete_project(*args, **kwargs):
        return core.delete_project(*args, **kwargs)

    @staticmethod
    def delete_project_cascade(*args, **kwargs):
        return core.delete_project_cascade(*args, **kwargs)

    @staticmethod
    def describe_schedule(*args, **kwargs):
        return automation.describe_schedule(*args, **kwargs)

    @staticmethod
    def fmt_time(*args, **kwargs):
        return fmt_time(*args, **kwargs)

    @staticmethod
    def frame(*args, **kwargs):
        return frame(*args, **kwargs)

    @staticmethod
    def get_active_project_id(*args, **kwargs):
        return core.get_active_project_id(*args, **kwargs)

    @staticmethod
    def get_id_prefix(*args, **kwargs):
        return core.get_id_prefix(*args, **kwargs)

    @staticmethod
    def get_project(*args, **kwargs):
        return core.get_project(*args, **kwargs)

    @staticmethod
    def list_items(*args, **kwargs):
        return core.list_items(*args, **kwargs)

    @staticmethod
    def list_project_items(*args, **kwargs):
        return core.list_project_items(*args, **kwargs)

    @staticmethod
    def list_projects(*args, **kwargs):
        return core.list_projects(*args, **kwargs)

    @staticmethod
    def project_stats(*args, **kwargs):
        return core.project_stats(*args, **kwargs)

    @staticmethod
    def set_active_project(*args, **kwargs):
        return core.set_active_project(*args, **kwargs)

    @staticmethod
    def set_id_prefix(*args, **kwargs):
        return core.set_id_prefix(*args, **kwargs)

    @staticmethod
    def set_project_enabled(*args, **kwargs):
        return core.set_project_enabled(*args, **kwargs)

    @staticmethod
    def suite_steps(*args, **kwargs):
        return core.suite_steps(*args, **kwargs)

    @staticmethod
    def update_project(*args, **kwargs):
        return core.update_project(*args, **kwargs)


_host.set_host(V1ProjectsHost())
from feid_quality.entrypoints.web.projects import screen  # noqa: E402  (after the host: they read it at import)


protected_page('/projects')(screen.projects_list)
protected_page('/projects/edit')(screen.project_edit)
