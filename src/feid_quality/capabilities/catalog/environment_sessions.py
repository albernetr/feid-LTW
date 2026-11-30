"""How the browser tests of an environment start signed in (CR-7), for logins no test can do on its own (SSO, MFA): a
session captured by hand once, a live browser left open with the environment's own profile, or the person's own
Chrome through the Playwright MCP bridge. All of them happen on the machine that runs LTW."""
from __future__ import annotations

import json

from pydantic import BaseModel, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .environments import ENVIRONMENT, EnvironmentOutput, EnvironmentRef, _Input, _out, _own


def _done(call, *args):
    """The window or process of the machine could not do it: what it said, for the person."""
    try:
        return call(*args)
    except ValueError as exc:
        raise PreconditionFailed(str(exc)) from exc


class SignInInput(EnvironmentRef):
    url: str = Field(..., max_length=4000, description='Dónde se inicia sesión')


def _set_session(ctx: CapabilityContext, environment_id: str, saved_at: str | None) -> EnvironmentOutput:
    current = _own(ctx, environment_id)   # read now: capturing takes minutes and it may have changed meanwhile
    attributes = {k: v for k, v in current.attributes.items() if k != execution.SESSION_SAVED_AT}
    if saved_at:
        attributes[execution.SESSION_SAVED_AT] = saved_at
    found = execution.update_environment(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(),
                                         attributes=attributes)
    ctx.touch(ENVIRONMENT, found.id, found.revision)
    return EnvironmentOutput(environment=_out(found))


def _capture(ctx: CapabilityContext, data: SignInInput) -> EnvironmentOutput:
    """Blocks until the person signs in and closes the window."""
    found = _own(ctx, data.environment_id)
    execution.check_base_url(data.url)
    state = _done(execution.capture_session, data.url)
    result = _set_session(ctx, found.id, utc_now().isoformat())
    governance.store_secret(ctx.connection, execution.ui_session_secret_name(found.id),
                            json.dumps(state, ensure_ascii=False), by=ctx.actor.id, at=utc_now())
    return result


def _clear(ctx: CapabilityContext, data: EnvironmentRef) -> EnvironmentOutput:
    found = _own(ctx, data.environment_id)
    governance.forget_secret(ctx.connection, execution.ui_session_secret_name(found.id), by=ctx.actor.id, at=utc_now())
    return _set_session(ctx, found.id, None)


class LivePort(_Input):
    port: int = Field(execution.DEFAULT_LIVE_PORT, ge=1024, le=65535)


class BridgePort(_Input):
    port: int = Field(execution.DEFAULT_BRIDGE_PORT, ge=1024, le=65535)


class PortOutput(BaseModel):
    port: int
    running: bool


def _live_status(ctx: CapabilityContext, data: LivePort) -> PortOutput:
    return PortOutput(port=data.port, running=execution.live_browser_running(data.port))


class LiveOpenInput(SignInInput):
    port: int = Field(execution.DEFAULT_LIVE_PORT, ge=1024, le=65535)


def _live_open(ctx: CapabilityContext, data: LiveOpenInput) -> PortOutput:
    found = _own(ctx, data.environment_id)
    execution.check_base_url(data.url)
    _done(execution.open_live_browser, found.id, data.url, data.port)
    return PortOutput(port=data.port, running=True)


def _live_close(ctx: CapabilityContext, data: LivePort) -> PortOutput:
    _done(execution.close_live_browser, data.port)
    return PortOutput(port=data.port, running=False)


def _bridge_status(ctx: CapabilityContext, data: BridgePort) -> PortOutput:
    return PortOutput(port=data.port, running=execution.bridge_running(data.port))


class BridgeOpenInput(BridgePort):
    profile: str = Field('', max_length=255, description='El perfil de Chrome; vacío = el último que la usó')


def _bridge_open(ctx: CapabilityContext, data: BridgeOpenInput) -> PortOutput:
    _done(execution.open_bridge, data.port, data.profile.strip() or None)
    return PortOutput(port=data.port, running=True)


def _bridge_close(ctx: CapabilityContext, data: BridgePort) -> PortOutput:
    _done(execution.close_bridge, data.port)
    return PortOutput(port=data.port, running=False)


CAPABILITIES = [
    Capability('execution.environments.session.capture', 'Guarda la sesión que la persona inicia a mano en una ventana '
               'de su escritorio, para que las pruebas UI del ambiente arranquen con ella; espera a que la cierre.',
               EffectClass.EXECUTE, SignInInput, EnvironmentOutput, _capture, requires_project=True),
    Capability('execution.environments.session.clear', 'Borra la sesión capturada de un ambiente. Irreversible.',
               EffectClass.DESTRUCTIVE, EnvironmentRef, EnvironmentOutput, _clear, requires_project=True),
    Capability('execution.live_browser.status', 'Si hay un navegador en vivo abierto en un puerto de esta máquina.',
               EffectClass.READ, LivePort, PortOutput, _live_status),
    Capability('execution.live_browser.open', 'Abre el navegador en vivo de un ambiente en esta máquina, con su propio '
               'perfil, y lo deja abierto.', EffectClass.EXECUTE, LiveOpenInput, PortOutput, _live_open,
               requires_project=True),
    Capability('execution.live_browser.close', 'Cierra el navegador en vivo de un puerto.', EffectClass.EXECUTE,
               LivePort, PortOutput, _live_close),
    Capability('execution.chrome_bridge.status', 'Si hay un puente MCP abierto en un puerto de esta máquina.',
               EffectClass.READ, BridgePort, PortOutput, _bridge_status),
    Capability('execution.chrome_bridge.open', 'Abre el puente MCP hacia el Chrome de la persona.',
               EffectClass.EXECUTE, BridgeOpenInput, PortOutput, _bridge_open),
    Capability('execution.chrome_bridge.close', 'Cierra el puente MCP que abrió esta instalación en un puerto.',
               EffectClass.EXECUTE, BridgePort, PortOutput, _bridge_close),
]
