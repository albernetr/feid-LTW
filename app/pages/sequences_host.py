"""The v1 hosts `feid_quality.entrypoints.web.projects.sequences`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.projects import sequences_host as _host

from .. import core
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401
from feid_quality.entrypoints.web.shared import variable_hints


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1SequencesHost:
    DYNAMIC_VAR_HINTS = _v1(variable_hints.DYNAMIC_VAR_HINTS)
    current_sequence = _v1(core.current_sequence)
    delete = _v1(core.delete)
    frame = _v1(common.frame)
    list_named_sequences = _v1(core.list_named_sequences)
    reset_named_sequence = _v1(core.reset_named_sequence)
    set_sequence = _v1(core.set_sequence)


_host.set_host(V1SequencesHost())
from feid_quality.entrypoints.web.projects import sequences  # noqa: E402  (after the host: it may read it at import)

protected_page = common.protected_page
protected_page('/sequences')(sequences.sequences_page)
