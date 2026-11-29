"""The v1 hosts `feid_quality.entrypoints.web.governance.models`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.governance import models_host as _host

from .. import core, llm
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1ModelsHost:
    AUTH_STYLES = _v1(llm.AUTH_STYLES)
    LLMError = _v1(llm.LLMError)
    PRESETS = _v1(llm.PRESETS)
    PROFILE_FIELDS = _v1(llm.PROFILE_FIELDS)
    PROTOCOLS = _v1(llm.PROTOCOLS)
    activate_profile = _v1(llm.activate_profile)
    active_profile_id = _v1(llm.active_profile_id)
    delete_profile = _v1(llm.delete_profile)
    frame = _v1(common.frame)
    get_profile = _v1(llm.get_profile)
    is_local = _v1(llm.is_local)
    list_profiles = _v1(llm.list_profiles)
    profile_secret_name = _v1(llm.profile_secret_name)
    save_profile = _v1(llm.save_profile)
    secret_get = _v1(core.secret_get)
    team_config_card = _v1(common.team_config_card)
    test_connection = _v1(llm.test_connection)


_host.set_host(V1ModelsHost())
from feid_quality.entrypoints.web.governance import models  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/models')(models.models_list)
protected_page('/models/edit')(models.model_edit)
