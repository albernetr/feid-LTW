"""Environment capabilities (CR-7): where the project's tests run — base URLs, variables, authentication (only NAMES
of secrets), how its token is obtained and how its browser tests start signed in. `configure` applies the rules of
what a person configures; `create`/`update` keep a record as it comes (imports, migrations). How a session is
captured or kept open is in `environment_sessions`."""
from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .requests import environment_record as _environment_record, _Ports

ENVIRONMENT = ArtifactType.ENVIRONMENT.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class EnvironmentOut(BaseModel):
    id: str
    project_id: str
    name: str
    base_url: str
    ui_base_url: str
    variables: dict
    auth: dict
    attributes: dict
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    kind_label: str = Field(description='Backend, Frontend o Backend + Frontend')


def _out(e: execution.Environment) -> EnvironmentOut:
    return EnvironmentOut(**{k: getattr(e, k) for k in EnvironmentOut.model_fields if k != 'kind_label'},
                          kind_label=execution.environment_kind_label(e.attributes))


def _own(ctx: CapabilityContext, environment_id: str) -> execution.Environment:
    found = execution.get_environment(ctx.connection, environment_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Ambiente inexistente', environment_id=environment_id)
    return found


class ListInput(_Input):
    pass


class ListOutput(BaseModel):
    environments: list[EnvironmentOut] = Field(description='Los más recientes primero')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    return ListOutput(environments=[_out(e) for e in execution.list_environments(ctx.connection, ctx.project_id)])


class EnvironmentRef(_Input):
    environment_id: str = Field(..., max_length=36)


class EnvironmentOutput(BaseModel):
    environment: EnvironmentOut


def _get(ctx: CapabilityContext, data: EnvironmentRef) -> EnvironmentOutput:
    found = _own(ctx, data.environment_id)
    ctx.touch(ENVIRONMENT, found.id, found.revision)
    return EnvironmentOutput(environment=_out(found))


class CreateInput(_Input):
    id: str | None = Field(None, max_length=36)
    name: str = Field(..., max_length=255)
    base_url: str = Field('', max_length=2000)
    ui_base_url: str = Field('', max_length=2000)
    variables: dict = {}
    auth: dict = Field({}, description='Tipo, nombre del secreto, encabezado, renovación: nunca valores')
    attributes: dict = {}


def _create(ctx: CapabilityContext, data: CreateInput) -> EnvironmentOutput:
    found = execution.create_environment(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                         **data.model_dump())
    ctx.touch(ENVIRONMENT, found.id, found.revision)
    return EnvironmentOutput(environment=_out(found))


class UpdateInput(_Input):
    environment_id: str = Field(..., max_length=36)
    name: str | None = Field(None, max_length=255)
    base_url: str | None = Field(None, max_length=2000)
    ui_base_url: str | None = Field(None, max_length=2000)
    variables: dict | None = None
    auth: dict | None = None
    attributes: dict | None = None


def _update(ctx: CapabilityContext, data: UpdateInput) -> EnvironmentOutput:
    current = _own(ctx, data.environment_id)
    values = {k: getattr(data, k) for k in data.model_fields_set - {'environment_id'}}
    found = execution.update_environment(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(), **values)
    ctx.touch(ENVIRONMENT, found.id, found.revision)
    return EnvironmentOutput(environment=_out(found))


# --------------------------------------------------------------------------- what a person configures of one

class TokenSourceModel(_Input):
    mode: Literal['http', 'command'] = 'http'
    method: str = Field('POST', max_length=16)
    url: str = Field('', max_length=4000)
    headers: dict = {}
    body: Any = None
    token_path: str = Field('$.access_token', max_length=500)
    expires_path: str = Field('', max_length=500)
    command: str = Field('', max_length=4000, description='Se ejecuta en esta máquina')
    timeout: float | None = Field(None, gt=0, le=600)
    target_secret: str = Field('', max_length=64, description='NOMBRE del secreto; vacío = el de la autenticación')
    enabled: bool = Field(True, description='Además, sola: si falta, expira o el servicio responde 401')


class ConfigurationModel(_Input):
    name: str = Field(..., max_length=255)
    base_url: str = Field('', max_length=2000)
    ui_base_url: str = Field('', max_length=2000)
    trusted_hosts: list[str] = []
    is_backend: bool = True
    is_frontend: bool = True
    auth_type: Literal['none', 'bearer', 'api_key', 'basic', 'oauth2'] = 'none'
    secret: str = Field('', max_length=64, description='NOMBRE del secreto, nunca su valor')
    env_var: str = Field('', max_length=255)
    header: str = Field('X-API-Key', max_length=255)
    token: TokenSourceModel | None = None
    auth_details: dict = Field({}, description='Lo demás de su autenticación: in (header|query) de una API Key; username '
                                               'de Basic; grant, token_url, client_id, client_secret (NOMBRE), scope, '
                                               'client_auth de OAuth 2.0')
    variables: dict = {}
    connection: dict = Field({}, description='Certificado de cliente (mTLS) y proxy: client_cert, client_key, '
                                             'client_cert_password, proxy_password (NOMBRES de secretos), proxy_url, '
                                             'proxy_username')
    session_mode: Literal['captured', 'live', 'mcp'] = 'captured'
    live_port: int = Field(execution.DEFAULT_LIVE_PORT, ge=1024, le=65535)
    bridge_port: int = Field(execution.DEFAULT_BRIDGE_PORT, ge=1024, le=65535)
    bridge_profile: str = Field('', max_length=255)


class FormInput(_Input):
    environment_id: str | None = Field(None, max_length=36, description='Vacío: uno nuevo')


class FormOutput(BaseModel):
    configuration: dict = Field(description='Lo que recibe execution.environments.configure, con sus valores por defecto')
    session_saved_at: str | None = Field(description='Cuándo se capturó su sesión para pruebas UI')


def _form(ctx: CapabilityContext, data: FormInput) -> FormOutput:
    saved_at = None
    configured = execution.EnvironmentConfiguration(name='QA')
    if data.environment_id:
        found = _own(ctx, data.environment_id)
        ctx.touch(ENVIRONMENT, found.id, found.revision)
        configured, saved_at = execution.configured(found), found.attributes.get(execution.SESSION_SAVED_AT)
    return FormOutput(configuration={**dataclasses.asdict(configured),
                                     'token': dataclasses.asdict(configured.token or execution.TokenSource())},
                      session_saved_at=saved_at)


class ConfigureInput(_Input):
    environment_id: str | None = Field(None, max_length=36, description='Vacío: registra uno nuevo')
    configuration: ConfigurationModel


def _token_source(data: TokenSourceModel | None) -> execution.TokenSource | None:
    return execution.TokenSource(**data.model_dump()) if data else None


def _configure(ctx: CapabilityContext, data: ConfigureInput) -> EnvironmentOutput:
    current = _own(ctx, data.environment_id) if data.environment_id else None
    wanted = data.configuration.model_dump()
    wanted.update(token=_token_source(data.configuration.token), trusted_hosts=tuple(wanted['trusted_hosts']))
    others = [e for e in execution.list_environments(ctx.connection, ctx.project_id)
              if current is None or e.id != current.id]
    fields = execution.configuration(execution.EnvironmentConfiguration(**wanted), others, current)
    return _update(ctx, UpdateInput(environment_id=current.id, **fields)) if current else _create(
        ctx, CreateInput(**fields))


class ObtainTokenInput(EnvironmentRef):
    token: TokenSourceModel | None = Field(None, description='Cómo se obtiene, si cambia: queda guardado en el '
                                                             'ambiente. Vacío: como ya está configurado')
    variables: dict = Field({}, description='Se suman a las del ambiente')


class ObtainTokenOutput(BaseModel):
    ends_with: str | None = Field(description='Los últimos 4 caracteres, para reconocerlo (si es más largo que eso)')


def _obtain_token(ctx: CapabilityContext, data: ObtainTokenInput) -> ObtainTokenOutput:
    found = _own(ctx, data.environment_id)
    environment = _environment_record(ctx.connection, found.id)
    if data.token is not None:
        source = execution.token_source(_token_source(data.token), environment['auth'].get('type', ''))
        if source is None:
            raise InvalidValue('Configura cómo se obtiene antes de probarlo.')
        environment['auth']['refresh'] = source
    token = _Ports(ctx).refresh(environment, data.variables)
    ctx.touch(ENVIRONMENT, found.id)
    return ObtainTokenOutput(ends_with=token[-4:] if len(token) > 4 else None)


# --------------------------------------------------------------------------- deleting one

class DeleteOutput(BaseModel):
    id: str


def forget_on_this_machine(ctx: CapabilityContext, environment_id: str) -> None:
    """What an environment leaves outside the database: its captured session and its live browser's profile."""
    governance.forget_secret(ctx.connection, execution.ui_session_secret_name(environment_id), by=ctx.actor.id,
                             at=utc_now())
    execution.forget_live_profile(environment_id)


def _in_use(ctx: CapabilityContext, environment_id: str) -> str:
    """What runs on it, as a phrase; '' when nothing does."""
    workflows, own_steps = 0, 0
    for workflow in materialization.list_workflows(ctx.connection, ctx.project_id):
        steps = sum(1 for s in workflow.steps if s.environment_id == environment_id)
        workflows += bool(steps or workflow.environment_id == environment_id)
        own_steps += steps
    suites = sum(1 for s in test_design.list_suites(ctx.connection, ctx.project_id)
                 if s.environment_id == environment_id)
    used = []
    if workflows:
        used.append(f'{workflows} flujo(s)' + (f' ({own_steps} paso(s) con ambiente propio)' if own_steps else ''))
    if suites:
        used.append(f'{suites} suite(s)')
    return ' y '.join(used)


def _delete(ctx: CapabilityContext, data: EnvironmentRef) -> DeleteOutput:
    found = _own(ctx, data.environment_id)
    used = _in_use(ctx, found.id)
    if used:
        raise PreconditionFailed(f'No se puede eliminar: lo usan {used}')
    execution.delete_environment(ctx.connection, found.id)
    forget_on_this_machine(ctx, found.id)
    ctx.touch(ENVIRONMENT, found.id)
    return DeleteOutput(id=found.id)


class ConnectivityOutput(BaseModel):
    url: str
    ok: bool
    steps: list[dict] = Field(description='[{name, ok, ms, detail}]: DNS, TCP, TLS, HTTP')


def _connectivity(ctx: CapabilityContext, data: EnvironmentRef) -> ConnectivityOutput:
    """Whether the environment's base URL answers: DNS, TCP, TLS and HTTP, step by step."""
    found = _own(ctx, data.environment_id)
    if not (found.base_url or '').strip():
        raise InvalidValue('El ambiente no tiene URL base')
    return ConnectivityOutput(**execution.check_connectivity(found.base_url))


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.environments.connectivity', 'Prueba si la URL base de un ambiente responde: DNS, TCP, TLS '
               'y HTTP, paso a paso.', EffectClass.EXECUTE, EnvironmentRef, ConnectivityOutput, _connectivity, **_REF),
    Capability('execution.environments.list', 'Lista los ambientes del proyecto, los más recientes primero.',
               EffectClass.READ, ListInput, ListOutput, _list, **_REF),
    Capability('execution.environments.get', 'Devuelve un ambiente.', EffectClass.READ, EnvironmentRef,
               EnvironmentOutput, _get, **_REF),
    Capability('execution.environments.create', 'Registra un ambiente: URL base, variables y autenticación (solo '
               'nombres de secretos).', EffectClass.WRITE, CreateInput, EnvironmentOutput, _create, **_REF),
    Capability('execution.environments.update', 'Cambia un ambiente.', EffectClass.WRITE, UpdateInput,
               EnvironmentOutput, _update, **_REF),
    Capability('execution.environments.form', 'Lo configurado de un ambiente para editarlo, o lo que propone uno '
               'nuevo.', EffectClass.READ, FormInput, FormOutput, _form, **_REF),
    Capability('execution.environments.configure', 'Registra o cambia un ambiente con sus reglas: dónde responde, qué '
               'sirve, cómo se autentica y obtiene su token, y cómo arrancan sus pruebas UI.', EffectClass.WRITE,
               ConfigureInput, EnvironmentOutput, _configure, **_REF),
    Capability('execution.environments.obtain_token', 'Obtiene ahora el token (o la clave) de un ambiente y lo guarda '
               'en su secreto; nunca devuelve su valor.', EffectClass.EXECUTE, ObtainTokenInput, ObtainTokenOutput,
               _obtain_token, **_REF),
    Capability('execution.environments.delete', 'Elimina un ambiente que ningún flujo ni suite usa, con su sesión '
               'capturada y el perfil de su navegador en vivo. Irreversible.', EffectClass.DESTRUCTIVE,
               EnvironmentRef, DeleteOutput, _delete, **_REF),
]
