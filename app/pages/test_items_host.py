"""The v1 hosts Módulos y Componentes, which lives in `feid_quality.entrypoints.web.test_items` (CR-5/CR-6): it forwards each call the screens make
into a v1 engine, and registers their routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.test_items import host as _host

from .. import automation, core, explorer, reporting
from .common import frame, require_project, protected_page


class V1TestItemsHost:
    COMPONENT_STATUS_LABELS = core.COMPONENT_STATUS_LABELS
    GENERATED_TAG = explorer.GENERATED_TAG
    HTTP_METHODS = core.HTTP_METHODS
    MAX_SPEC_BYTES = core.MAX_SPEC_BYTES
    RAG = reporting.RAG

    @staticmethod
    def add_component_view(*args, **kwargs):
        return core.add_component_view(*args, **kwargs)

    @staticmethod
    def add_manual_operation(*args, **kwargs):
        return core.add_manual_operation(*args, **kwargs)

    @staticmethod
    def attach_contract(*args, **kwargs):
        return core.attach_contract(*args, **kwargs)

    @staticmethod
    def check_connectivity(*args, **kwargs):
        return core.check_connectivity(*args, **kwargs)

    @staticmethod
    def check_view(*args, **kwargs):
        return automation.check_view(*args, **kwargs)

    @staticmethod
    def component_environment(*args, **kwargs):
        return core.component_environment(*args, **kwargs)

    @staticmethod
    def component_environments(*args, **kwargs):
        return core.component_environments(*args, **kwargs)

    @staticmethod
    def component_features(*args, **kwargs):
        return core.component_features(*args, **kwargs)

    @staticmethod
    def component_flags(*args, **kwargs):
        return core.component_flags(*args, **kwargs)

    @staticmethod
    def component_kind_label(*args, **kwargs):
        return core.component_kind_label(*args, **kwargs)

    @staticmethod
    def component_maturity(*args, **kwargs):
        return reporting.component_maturity(*args, **kwargs)

    @staticmethod
    def component_module_group_ids(*args, **kwargs):
        return core.component_module_group_ids(*args, **kwargs)

    @staticmethod
    def component_tags(*args, **kwargs):
        return core.component_tags(*args, **kwargs)

    @staticmethod
    def contract_tags(*args, **kwargs):
        return core.contract_tags(*args, **kwargs)

    @staticmethod
    def create_component(*args, **kwargs):
        return core.create_component(*args, **kwargs)

    @staticmethod
    def create_module_group(*args, **kwargs):
        return core.create_module_group(*args, **kwargs)

    @staticmethod
    def delete(*args, **kwargs):
        return core.delete(*args, **kwargs)

    @staticmethod
    def delete_module_group(*args, **kwargs):
        return core.delete_module_group(*args, **kwargs)

    @staticmethod
    def discover(*args, **kwargs):
        return explorer.discover(*args, **kwargs)

    @staticmethod
    def discover_views(*args, **kwargs):
        return automation.discover_views(*args, **kwargs)

    @staticmethod
    def ensure_environment_for_module(*args, **kwargs):
        return core.ensure_environment_for_module(*args, **kwargs)

    @staticmethod
    def ensure_environment_for_url(*args, **kwargs):
        return core.ensure_environment_for_url(*args, **kwargs)

    @staticmethod
    def environment_flags(*args, **kwargs):
        return core.environment_flags(*args, **kwargs)

    @staticmethod
    def environment_kind_label(*args, **kwargs):
        return core.environment_kind_label(*args, **kwargs)

    @staticmethod
    def fetch_openapi(*args, **kwargs):
        return core.fetch_openapi(*args, **kwargs)

    @staticmethod
    def frame(*args, **kwargs):
        return frame(*args, **kwargs)

    @staticmethod
    def get(*args, **kwargs):
        return core.get(*args, **kwargs)

    @staticmethod
    def get_active_project_id(*args, **kwargs):
        return core.get_active_project_id(*args, **kwargs)

    @staticmethod
    def get_project(*args, **kwargs):
        return core.get_project(*args, **kwargs)

    @staticmethod
    def link_component_environment(*args, **kwargs):
        return core.link_component_environment(*args, **kwargs)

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
    def module_base_url(*args, **kwargs):
        return core.module_base_url(*args, **kwargs)

    @staticmethod
    def move_component_to_project(*args, **kwargs):
        return core.move_component_to_project(*args, **kwargs)

    @staticmethod
    def narrate(*args, **kwargs):
        return explorer.narrate(*args, **kwargs)

    @staticmethod
    def new_cancel_token(*args, **kwargs):
        return automation.new_cancel_token(*args, **kwargs)

    @staticmethod
    def remove_component_view(*args, **kwargs):
        return core.remove_component_view(*args, **kwargs)

    @staticmethod
    def remove_operation(*args, **kwargs):
        return core.remove_operation(*args, **kwargs)

    @staticmethod
    def remove_operations(*args, **kwargs):
        return core.remove_operations(*args, **kwargs)

    @staticmethod
    def require_project(*args, **kwargs):
        return require_project(*args, **kwargs)

    @staticmethod
    def run_plan(*args, **kwargs):
        return explorer.run_plan(*args, **kwargs)

    @staticmethod
    def save_generated_cases(*args, **kwargs):
        return explorer.save_generated_cases(*args, **kwargs)

    @staticmethod
    def set_component_classification(*args, **kwargs):
        return core.set_component_classification(*args, **kwargs)

    @staticmethod
    def set_component_environments(*args, **kwargs):
        return core.set_component_environments(*args, **kwargs)

    @staticmethod
    def update_component(*args, **kwargs):
        return core.update_component(*args, **kwargs)

    @staticmethod
    def update_module_group(*args, **kwargs):
        return core.update_module_group(*args, **kwargs)

    @staticmethod
    def update_operation(*args, **kwargs):
        return core.update_operation(*args, **kwargs)

    @staticmethod
    def validate_base_url(*args, **kwargs):
        return core.validate_base_url(*args, **kwargs)


_host.set_host(V1TestItemsHost())
from feid_quality.entrypoints.web.test_items import components, module_groups  # noqa: E402  (after the host: they read it at import)


protected_page('/module-groups')(module_groups.module_groups_list)
protected_page('/module-groups/edit')(module_groups.module_group_detail)
protected_page('/modules')(components.modules_list)
protected_page('/modules/edit')(components.module_detail)
