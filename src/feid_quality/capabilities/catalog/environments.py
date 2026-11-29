"""Environment capabilities (CR-7): where the project's tests run — base URLs, variables and authentication (only
NAMES of secrets). Moved from the v1 as it was: whatever else the v1 record carried travels in `attributes`."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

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


def _out(e: execution.Environment) -> EnvironmentOut:
    return EnvironmentOut(**{k: getattr(e, k) for k in EnvironmentOut.model_fields})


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


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: EnvironmentRef) -> DeleteOutput:
    found = _own(ctx, data.environment_id)
    execution.delete_environment(ctx.connection, found.id)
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
    Capability('execution.environments.delete', 'Elimina un ambiente. Irreversible.', EffectClass.DESTRUCTIVE,
               EnvironmentRef, DeleteOutput, _delete, **_REF),
]
