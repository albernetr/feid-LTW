"""The v1 hosts `feid_quality.entrypoints.web.exploration.chat`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.exploration import chat_host as _host

from .. import assistant_memory, llm
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1ChatHost:
    LLMError = _v1(llm.LLMError)
    assistant_reply = _v1(llm.assistant_reply)
    get_adapter = _v1(assistant_memory.get_adapter)
    judge_conversation = _v1(llm.judge_conversation)
    status = _v1(llm.status)
    suggest_next_turn = _v1(llm.suggest_next_turn)


_host.set_host(V1ChatHost())
from feid_quality.entrypoints.web.exploration import chat  # noqa: E402  (after the host: it may read it at import)

