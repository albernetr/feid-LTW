"""The v1 hosts Ambientes, which lives in `feid_quality.entrypoints.web.execution.environments` (CR-7): it forwards each call the screens make
into a v1 engine, and registers their routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.execution.environments import host as _host

from .. import core
from feid_quality.modules.execution.infrastructure import recorder
from feid_quality.platform.mcp import bridge as mcp_bridge
from .common import fmt_time, frame, require_project, protected_page


class V1EnvironmentsHost:
    DEFAULT_LIVE_PORT = recorder.DEFAULT_LIVE_PORT
    DEFAULT_MCP_PORT = mcp_bridge.DEFAULT_MCP_PORT

    @staticmethod
    def capture_session(*args, **kwargs):
        return recorder.capture_session(*args, **kwargs)

    @staticmethod
    def clear_ui_session(*args, **kwargs):
        return core.clear_ui_session(*args, **kwargs)

    @staticmethod
    def close_live_browser(*args, **kwargs):
        return recorder.close_live_browser(*args, **kwargs)

    @staticmethod
    def close_mcp_bridge(*args, **kwargs):
        return mcp_bridge.close_mcp_bridge(*args, **kwargs)

    @staticmethod
    def delete(*args, **kwargs):
        return core.delete(*args, **kwargs)

    @staticmethod
    def delete_live_profile(*args, **kwargs):
        return recorder.delete_live_profile(*args, **kwargs)

    @staticmethod
    def environment_flags(*args, **kwargs):
        return core.environment_flags(*args, **kwargs)

    @staticmethod
    def environment_kind_label(*args, **kwargs):
        return core.environment_kind_label(*args, **kwargs)

    @staticmethod
    def fmt_time(*args, **kwargs):
        return fmt_time(*args, **kwargs)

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
    def launch_live_browser(*args, **kwargs):
        return recorder.launch_live_browser(*args, **kwargs)

    @staticmethod
    def launch_mcp_bridge(*args, **kwargs):
        return mcp_bridge.launch_mcp_bridge(*args, **kwargs)

    @staticmethod
    def list_items(*args, **kwargs):
        return core.list_items(*args, **kwargs)

    @staticmethod
    def list_project_items(*args, **kwargs):
        return core.list_project_items(*args, **kwargs)

    @staticmethod
    def live_browser_running(*args, **kwargs):
        return recorder.live_browser_running(*args, **kwargs)

    @staticmethod
    def mcp_server_running(*args, **kwargs):
        return mcp_bridge.mcp_server_running(*args, **kwargs)

    @staticmethod
    def refresh_token(*args, **kwargs):
        return core.refresh_token(*args, **kwargs)

    @staticmethod
    def require_project(*args, **kwargs):
        return require_project(*args, **kwargs)

    @staticmethod
    def save(*args, **kwargs):
        return core.save(*args, **kwargs)

    @staticmethod
    def save_ui_session(*args, **kwargs):
        return core.save_ui_session(*args, **kwargs)

    @staticmethod
    def secret_delete(*args, **kwargs):
        return core.secret_delete(*args, **kwargs)

    @staticmethod
    def secret_names(*args, **kwargs):
        return core.secret_names(*args, **kwargs)

    @staticmethod
    def secret_set(*args, **kwargs):
        return core.secret_set(*args, **kwargs)

    @staticmethod
    def suite_steps(*args, **kwargs):
        return core.suite_steps(*args, **kwargs)

    @staticmethod
    def ui_session_secret_name(*args, **kwargs):
        return core.ui_session_secret_name(*args, **kwargs)

    @staticmethod
    def validate_base_url(*args, **kwargs):
        return core.validate_base_url(*args, **kwargs)

    @staticmethod
    def validate_hostname(*args, **kwargs):
        return core.validate_hostname(*args, **kwargs)


_host.set_host(V1EnvironmentsHost())
from feid_quality.entrypoints.web.execution.environments import screen  # noqa: E402  (after the host: they read it at import)


protected_page('/environments')(screen.environments_list)
protected_page('/environments/edit')(screen.environment_edit)
