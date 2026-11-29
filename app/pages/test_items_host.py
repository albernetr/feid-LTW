"""The v1 hosts Componentes, which lives in `feid_quality.entrypoints.web.test_items` (CR-6): it forwards what the
screen still asks of a v1 engine (checking and detecting a frontend's views with a browser, the automatic
exploration of a contract), and registers its routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.test_items import host as _host

from .. import automation, core, explorer
from .common import protected_page


class V1TestItemsHost:
    GENERATED_TAG = explorer.GENERATED_TAG

    @staticmethod
    def check_view(*args, **kwargs):
        return automation.check_view(*args, **kwargs)

    @staticmethod
    def discover(*args, **kwargs):
        return explorer.discover(*args, **kwargs)

    @staticmethod
    def discover_views(*args, **kwargs):
        return automation.discover_views(*args, **kwargs)

    @staticmethod
    def get(*args, **kwargs):
        return core.get(*args, **kwargs)

    @staticmethod
    def get_project(*args, **kwargs):
        return core.get_project(*args, **kwargs)

    @staticmethod
    def narrate(*args, **kwargs):
        return explorer.narrate(*args, **kwargs)

    @staticmethod
    def new_cancel_token(*args, **kwargs):
        return automation.new_cancel_token(*args, **kwargs)

    @staticmethod
    def run_plan(*args, **kwargs):
        return explorer.run_plan(*args, **kwargs)

    @staticmethod
    def save_generated_cases(*args, **kwargs):
        return explorer.save_generated_cases(*args, **kwargs)


_host.set_host(V1TestItemsHost())
from feid_quality.entrypoints.web.test_items import components  # noqa: E402  (after the host: they read it at import)


protected_page('/modules')(components.modules_list)
protected_page('/modules/edit')(components.module_detail)
