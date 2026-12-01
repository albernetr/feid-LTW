"""Governance capabilities: the audit trail, the AI assistant's memory, and the secrets (the issue trackers are
in `connectors`; the AI models, in `models`)."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability


class AuditListInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    capability_id: str | None = Field(None, description='Solo los eventos de esta capacidad')
    limit: int = Field(50, ge=1, le=500)


class AuditEventOut(BaseModel):
    id: str
    occurred_at: dt.datetime
    actor_id: str
    capability_id: str
    outcome: str
    correlation_id: str
    project_id: str | None
    artifact_type: str | None
    artifact_id: str | None
    artifact_version: int | None
    details: dict


class AuditListOutput(BaseModel):
    events: list[AuditEventOut]


def _list_audit(ctx: CapabilityContext, data: AuditListInput) -> AuditListOutput:
    events = governance.list_audit_events(ctx.connection, project_id=ctx.project_id,
                                          capability_id=data.capability_id, limit=data.limit)
    return AuditListOutput(events=[AuditEventOut(
        id=e.id, occurred_at=e.occurred_at, actor_id=e.actor_id, capability_id=e.capability_id,
        outcome=e.outcome.value, correlation_id=e.correlation_id, project_id=e.project_id,
        artifact_type=e.artifact_type, artifact_id=e.artifact_id, artifact_version=e.artifact_version,
        details=e.details) for e in events])


CAPABILITIES = [
    Capability(
        id='governance.audit.list',
        purpose='Lista los eventos de auditoría más recientes (del proyecto, si se indica uno).',
        effect=EffectClass.READ,
        input_model=AuditListInput,
        output_model=AuditListOutput,
        handler=_list_audit,
    ),
]


class _NoInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- who is who

class ActorsOutput(BaseModel):
    accounts: dict[str, str] = Field(description='{id: nombre} de las cuentas de la instalación')
    system: dict[str, str] = Field(description='{id: nombre} de lo que actúa sin ser una cuenta')


def _actors(ctx: CapabilityContext, data: _NoInput) -> ActorsOutput:
    return ActorsOutput(accounts=governance.actor_names(ctx.connection).accounts, system=governance.SYSTEM_ACTORS)


CAPABILITIES += [
    Capability('governance.actors.names', 'Cómo se llama quien hizo algo: las cuentas de la instalación y lo que actúa '
               'sin ser una (la programación automática, un agente).', EffectClass.READ, _NoInput, ActorsOutput,
               _actors),
]


# --------------------------------------------------------------------------- secrets (CR-7)
# Only their names are listed: a value goes to the operating system's credential store and no capability returns it.

class SecretsOutput(BaseModel):
    names: list[str]


def _list_secrets(ctx: CapabilityContext, data: _NoInput) -> SecretsOutput:
    return SecretsOutput(names=governance.secret_names(ctx.connection))


class SecretRef(_NoInput):
    name: str = Field(..., max_length=64)


class SecretInput(SecretRef):
    value: str = Field(..., repr=False, description='Va al almacén de credenciales del sistema, nunca a la base')


class SecretOutput(BaseModel):
    name: str


def _store_secret(ctx: CapabilityContext, data: SecretInput) -> SecretOutput:
    return SecretOutput(name=governance.store_secret(ctx.connection, data.name, data.value, by=ctx.actor.id,
                                                     at=utc_now()))


def _forget_secret(ctx: CapabilityContext, data: SecretRef) -> SecretOutput:
    governance.forget_secret(ctx.connection, data.name, by=ctx.actor.id, at=utc_now())
    return SecretOutput(name=data.name)


CAPABILITIES += [
    Capability('governance.secrets.list', 'Los nombres de los secretos guardados (nunca sus valores).',
               EffectClass.READ, _NoInput, SecretsOutput, _list_secrets),
    Capability('governance.secrets.store', 'Guarda un secreto en el almacén de credenciales del sistema.',
               EffectClass.WRITE, SecretInput, SecretOutput, _store_secret),
    Capability('governance.secrets.forget', 'Elimina un secreto del almacén de credenciales. Irreversible.',
               EffectClass.DESTRUCTIVE, SecretRef, SecretOutput, _forget_secret),
]


# --------------------------------------------------------------------------- the AI assistant's memory (CR-3)
# The threads of the assistant (one per conversation, story or test case it talks about), kept in the installation's
# data folder on the backend chosen for them, apart from the workspace's data.

class ThreadRef(BaseModel):
    model_config = ConfigDict(extra='forbid')
    thread_key: str = Field(..., max_length=255)


class ThreadOutput(BaseModel):
    exists: bool
    turns: list[dict]
    enabled: bool | None = Field(description='Si sigue guardando turnos nuevos; None si el hilo no existe')


def _thread(ctx: CapabilityContext, data: ThreadRef) -> ThreadOutput:
    found = governance.assistant_memory.thread(data.thread_key)
    return ThreadOutput(exists=found is not None, turns=found['turns'] if found else [],
                        enabled=found['enabled'] if found else None)


class ThreadSaveInput(ThreadRef):
    turns: list[dict]


class DoneOutput(BaseModel):
    done: bool = True


def _save_thread(ctx: CapabilityContext, data: ThreadSaveInput) -> DoneOutput:
    governance.assistant_memory.save(data.thread_key, data.turns)
    return DoneOutput()


class ThreadEnabledInput(ThreadRef):
    enabled: bool


def _thread_enabled(ctx: CapabilityContext, data: ThreadEnabledInput) -> DoneOutput:
    governance.assistant_memory.set_enabled(data.thread_key, data.enabled)
    return DoneOutput()


def _delete_thread(ctx: CapabilityContext, data: ThreadRef) -> DoneOutput:
    governance.assistant_memory.delete(data.thread_key)
    return DoneOutput()


class ThreadsOutput(BaseModel):
    threads: list[dict] = Field(description='[{id, enabled, turn_count, updated_at}]')
    backend: str = Field(description='json | sqlite: dónde se guardan')
    fixed_by_environment: bool = Field(description='Lo fija LTW_ASSISTANT_MEMORY_BACKEND')


def _threads(ctx: CapabilityContext, data: _NoInput) -> ThreadsOutput:
    return ThreadsOutput(threads=governance.assistant_memory.threads(), backend=governance.assistant_memory.backend(),
                         fixed_by_environment=governance.assistant_memory.fixed_by_environment)


def _clear_threads(ctx: CapabilityContext, data: _NoInput) -> DoneOutput:
    governance.assistant_memory.clear_all()
    return DoneOutput()


class BackendInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    backend: str = Field(..., pattern='^(json|sqlite)$')


def _memory_backend(ctx: CapabilityContext, data: BackendInput) -> ThreadsOutput:
    governance.assistant_memory.set_backend(data.backend)
    return _threads(ctx, _NoInput())


CAPABILITIES += [
    Capability('governance.assistant_memory.get', 'Los turnos guardados de un hilo del asistente de IA.',
               EffectClass.READ, ThreadRef, ThreadOutput, _thread),
    Capability('governance.assistant_memory.save', 'Reemplaza los turnos guardados de un hilo del asistente.',
               EffectClass.WRITE, ThreadSaveInput, DoneOutput, _save_thread),
    Capability('governance.assistant_memory.set_enabled', 'Si un hilo del asistente sigue guardando turnos nuevos.',
               EffectClass.WRITE, ThreadEnabledInput, DoneOutput, _thread_enabled),
    Capability('governance.assistant_memory.delete', 'Borra un hilo del asistente. Irreversible.',
               EffectClass.DESTRUCTIVE, ThreadRef, DoneOutput, _delete_thread),
    Capability('governance.assistant_memory.list', 'Los hilos guardados del asistente y dónde se guardan.',
               EffectClass.READ, _NoInput, ThreadsOutput, _threads),
    Capability('governance.assistant_memory.clear', 'Borra todos los hilos del asistente. Irreversible.',
               EffectClass.DESTRUCTIVE, _NoInput, DoneOutput, _clear_threads),
    Capability('governance.assistant_memory.backend', 'Elige dónde se guarda la memoria del asistente (archivos JSON '
               'o una base SQLite propia).', EffectClass.WRITE, BackendInput, ThreadsOutput, _memory_backend),
]
