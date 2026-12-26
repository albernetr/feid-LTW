"""The threads of the AI assistant (CR-29): what each person has talked about with it on a requirement, a test case or a saved
conversation with a bot. Each one works only with their own."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.modules.governance.api import ThreadSubject
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

_READ = {ThreadSubject.REQUIREMENT: requirements.get_requirement, ThreadSubject.TEST_SPECIFICATION: test_design.get_specification,
         ThreadSubject.TEST_IMPLEMENTATION: materialization.get_implementation}
NAMES = {ThreadSubject.REQUIREMENT: 'Historia de usuario', ThreadSubject.TEST_SPECIFICATION: 'Caso de prueba',
         ThreadSubject.TEST_IMPLEMENTATION: 'Prueba o conversación'}


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ThreadRef(_Input):
    subject_type: ThreadSubject = Field(description='Sobre qué se habla')
    subject_id: str = Field(..., max_length=36)


class Turn(_Input):
    who: str = Field(description='user, assistant o note (lo ocurrido entre tanto)')
    text: str


class ThreadOutput(BaseModel):
    exists: bool
    turns: list[Turn]
    remembers: bool | None = Field(description='Si guarda los turnos nuevos; None si el hilo no existe')


def _output(found: governance.AssistantThread | None) -> ThreadOutput:
    return ThreadOutput(exists=found is not None, turns=[Turn(**t) for t in found.turns] if found else [],
                        remembers=found.remembers if found else None)


def _whose(ctx: CapabilityContext, data: ThreadRef) -> dict:
    """The actor's thread on that artifact, which has to be of the project."""
    subject = _READ[data.subject_type](ctx.connection, data.subject_id)
    if subject is None or subject.project_id != ctx.project_id:
        raise NotFound(f'{NAMES[data.subject_type]} inexistente', subject_id=data.subject_id)
    ctx.touch(data.subject_type.value, subject.id)
    return {'owner_id': ctx.actor.id, 'subject_type': data.subject_type, 'subject_id': subject.id}


def _get(ctx: CapabilityContext, data: ThreadRef) -> ThreadOutput:
    return _output(governance.find_thread(ctx.connection, **_whose(ctx, data)))


class AppendInput(ThreadRef):
    turns: list[Turn] = Field(min_length=1)
    remembers_by_default: bool = Field(True, description='Si un hilo que todavía no existe se empieza a guardar')


def _turns(turns: list[Turn]) -> list[dict]:
    return [t.model_dump() for t in turns]


def _append(ctx: CapabilityContext, data: AppendInput) -> ThreadOutput:
    return _output(governance.append_to_thread(
        ctx.connection, **_whose(ctx, data), project_id=ctx.project_id, turns=_turns(data.turns),
        remembers_by_default=data.remembers_by_default, at=utc_now()))


class RememberInput(ThreadRef):
    remembers: bool
    turns: list[Turn] | None = Field(None, description='La conversación hasta ahora; sin esto, lo guardado queda como está')


def _remember(ctx: CapabilityContext, data: RememberInput) -> ThreadOutput:
    return _output(governance.remember_thread(
        ctx.connection, **_whose(ctx, data), project_id=ctx.project_id, remembers=data.remembers,
        turns=None if data.turns is None else _turns(data.turns), at=utc_now()))


class TrimInput(ThreadRef):
    keep_last: int = Field(ge=0, description='Cuántos turnos quedan, los últimos; 0 los borra todos')


def _trim(ctx: CapabilityContext, data: TrimInput) -> ThreadOutput:
    return _output(governance.trim_thread(ctx.connection, **_whose(ctx, data), keep_last=data.keep_last, at=utc_now()))


class ThreadSummary(BaseModel):
    id: str
    subject_type: ThreadSubject
    subject_id: str
    kind: str = Field(description='Qué es, en palabras')
    subject: str = Field(description='Su código y su título')
    project: str
    remembers: bool
    turn_count: int
    updated_at: dt.datetime


class ListOutput(BaseModel):
    threads: list[ThreadSummary] = Field(description='Los propios; el último usado, primero')


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    names = {p.id: p.name for p in projects.list_projects(ctx.connection)}
    out = []
    for t in governance.threads_of(ctx.connection, ctx.actor.id):
        subject = _READ[t.subject_type](ctx.connection, t.subject_id)
        called = ' '.join(filter(None, (getattr(subject, 'code', None), getattr(subject, 'title', '')))) if subject else ''
        out.append(ThreadSummary(id=t.id, subject_type=t.subject_type, subject_id=t.subject_id, kind=NAMES[t.subject_type],
                                 subject=called, project=names.get(t.project_id, ''), remembers=t.remembers,
                                 turn_count=len(t.turns), updated_at=t.updated_at))
    return ListOutput(threads=out)


class ForgetInput(_Input):
    thread_id: str = Field(..., max_length=36)


class ForgottenOutput(BaseModel):
    forgotten: int


def _forget(ctx: CapabilityContext, data: ForgetInput) -> ForgottenOutput:
    gone = governance.forget_thread(ctx.connection, data.thread_id, owner_id=ctx.actor.id)
    ctx.touch(gone.subject_type.value, gone.subject_id)
    return ForgottenOutput(forgotten=1)


def _forget_all(ctx: CapabilityContext, data: _Input) -> ForgottenOutput:
    return ForgottenOutput(forgotten=governance.forget_threads_of(ctx.connection, ctx.actor.id))


CAPABILITIES = [
    Capability('governance.assistant_threads.get', 'Lo que una persona lleva hablado con el asistente sobre un artefacto.',
               EffectClass.READ, ThreadRef, ThreadOutput, _get, requires_project=True),
    Capability('governance.assistant_threads.append', 'Suma turnos al hilo propio (lo empieza la primera vez); uno que no '
               'recuerda queda como está.', EffectClass.WRITE, AppendInput, ThreadOutput, _append, requires_project=True),
    Capability('governance.assistant_threads.remember', 'Si el hilo propio guarda los turnos nuevos, y lo que tiene hasta '
               'ahora.', EffectClass.WRITE, RememberInput, ThreadOutput, _remember, requires_project=True),
    Capability('governance.assistant_threads.trim', 'Deja solo los últimos turnos del hilo propio. Irreversible.',
               EffectClass.DESTRUCTIVE, TrimInput, ThreadOutput, _trim, requires_project=True),
    Capability('governance.assistant_threads.list', 'Los hilos propios, en todos los proyectos.', EffectClass.READ, _Input,
               ListOutput, _list),
    Capability('governance.assistant_threads.forget', 'Borra un hilo propio. Irreversible.', EffectClass.DESTRUCTIVE,
               ForgetInput, ForgottenOutput, _forget),
    Capability('governance.assistant_threads.forget_all', 'Borra todos los hilos propios. Irreversible.',
               EffectClass.DESTRUCTIVE, _Input, ForgottenOutput, _forget_all),
]
