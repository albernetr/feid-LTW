"""Requirements capabilities. The project travels as the pipeline's `project_id`; a requirement of another
project is, for these capabilities, a requirement that does not exist."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus, Priority
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability

REQUIREMENT = ArtifactType.REQUIREMENT.value
DEPENDS_ON = traceability.LinkType.DEPENDS_ON


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CriterionIn(_Input):
    id: str | None = Field(None, max_length=36, description='Vacío para un criterio nuevo')
    text: str = ''
    given: str = ''
    when: str = ''
    then: str = ''
    legacy: dict | None = None


class CriterionOut(BaseModel):
    id: str
    code: str | None
    position: int
    text: str
    format: str
    attributes: dict


class RequirementOut(BaseModel):
    id: str
    project_id: str
    code: str | None
    title: str
    description: str
    lifecycle_status: str
    version: int
    requirement_type: str
    priority: str
    parent_id: str | None
    level: str | None
    feature_id: str | None
    schema_ref: str
    schema_version: int
    attributes: dict
    tags: list[str]
    external_refs: list[dict]
    criteria: list[CriterionOut]
    depends_on: list[str]
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def depends_on(connection, requirement_id: str) -> list[str]:
    return [l.target_id for l in traceability.outgoing_links(connection, REQUIREMENT, requirement_id, DEPENDS_ON)]


def _out(ctx: CapabilityContext, r: requirements.Requirement) -> RequirementOut:
    return RequirementOut(
        id=r.id, project_id=r.project_id, code=r.code, title=r.title, description=r.description,
        lifecycle_status=r.lifecycle_status.value, version=r.version, requirement_type=r.requirement_type.value,
        priority=r.priority.value, parent_id=r.parent_id, level=r.level, feature_id=r.feature_id,
        schema_ref=r.schema_ref, schema_version=r.schema_version, attributes=r.attributes, tags=list(r.tags),
        external_refs=list(r.external_refs),
        criteria=[CriterionOut(id=c.id, code=c.code, position=c.position, text=c.text, format=c.format.value,
                               attributes=c.attributes) for c in r.criteria],
        depends_on=depends_on(ctx.connection, r.id), created_by=r.created_by, created_at=r.created_at, updated_by=r.updated_by,
        updated_at=r.updated_at)


def _next_code(ctx: CapabilityContext):
    def next_code(artifact_type: ArtifactType) -> str | None:
        codes = projects.next_codes(ctx.connection, ctx.project_id, artifact_type)
        return codes[0] if codes else None
    return next_code


def _own(ctx: CapabilityContext, requirement_id: str) -> requirements.Requirement:
    found = requirements.get_requirement(ctx.connection, requirement_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Requisito inexistente', requirement_id=requirement_id)
    return found


def link_depends_on(ctx: CapabilityContext, r: requirements.Requirement, others: list[str]) -> None:
    """Other requirements of the same project this one depends on; never itself (unknown ids are dropped, as
    the v1 did)."""
    targets = []
    for other_id in others:
        other = requirements.get_requirement(ctx.connection, other_id)
        if other is not None and other.id != r.id and other.project_id == r.project_id:
            targets.append((REQUIREMENT, other.id, other.version))
    traceability.set_outgoing_links(ctx.connection, project_id=r.project_id, link_type=DEPENDS_ON,
                                    source_type=REQUIREMENT, source_id=r.id, source_version=r.version,
                                    targets=targets, by=ctx.actor.id, at=utc_now())


def _versioned(ctx: CapabilityContext, before, after: requirements.Requirement, summary: str) -> None:
    if before is None or after.version != before.version:
        ctx.record_version(REQUIREMENT, after.id, after.version, after.snapshot(), summary)
    else:
        ctx.touch(REQUIREMENT, after.id, after.version)


# --------------------------------------------------------------------------- reads

class ListOutput(BaseModel):
    requirements: list[RequirementOut]


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(requirements=[_out(ctx, r) for r in requirements.list_requirements(ctx.connection,
                                                                                          ctx.project_id)])


class RequirementRef(_Input):
    requirement_id: str = Field(..., max_length=36)


def _get(ctx: CapabilityContext, data: RequirementRef) -> RequirementOut:
    found = _own(ctx, data.requirement_id)
    ctx.touch(REQUIREMENT, found.id, found.version)
    return _out(ctx, found)


class VersionOut(BaseModel):
    version: int
    change_summary: str | None
    origin: str
    created_by: str
    created_at: dt.datetime


class HistoryOutput(BaseModel):
    versions: list[VersionOut]


def _history(ctx: CapabilityContext, data: RequirementRef) -> HistoryOutput:
    """Every recorded version, newest first (what changed, who, when, and whether a person, an agent or a
    migration did it)."""
    found = _own(ctx, data.requirement_id)
    ctx.touch(REQUIREMENT, found.id, found.version)
    versions = traceability.artifact_history(ctx.connection, REQUIREMENT, found.id)
    return HistoryOutput(versions=[VersionOut(version=v.version, change_summary=v.change_summary, origin=v.origin.value,
                                              created_by=v.created_by, created_at=v.created_at)
                                   for v in sorted(versions, key=lambda v: -v.version)])


# --------------------------------------------------------------------------- writes

class _Content(_Input):
    description: str | None = None
    priority: Priority | None = None
    requirement_type: requirements.RequirementType | None = None
    parent_id: str | None = None
    level: str | None = Field(None, max_length=128)
    feature_id: str | None = Field(None, max_length=36)
    attributes: dict | None = Field(None, description='Campos del esquema del requisito (p. ej. as_a, i_want…)')
    tags: list[str] | None = None
    external_refs: list[dict] | None = None
    criteria: list[CriterionIn] | None = None
    depends_on: list[str] | None = None


class CreateInput(_Content):
    title: str = Field(..., max_length=250)
    schema_ref: str = Field(representation.DEFAULT_REQUIREMENT_SCHEMA, max_length=128,
                            description='Clave del esquema; se usa su versión más reciente')
    id: str | None = Field(None, max_length=36, description='Solo al importar: conserva el id de origen')


def _create(ctx: CapabilityContext, data: CreateInput) -> RequirementOut:
    if projects.get_project(ctx.connection, ctx.project_id) is None:
        raise NotFound('Proyecto inexistente', project_id=ctx.project_id)
    history = traceability.artifact_history(ctx.connection, REQUIREMENT, data.id) if data.id else []
    created = requirements.create_requirement(
        ctx.connection, _next_code(ctx), project_id=ctx.project_id, title=data.title, by=ctx.actor.id,
        at=utc_now(), description=data.description or '', priority=data.priority or Priority.MEDIUM,
        requirement_type=data.requirement_type or requirements.RequirementType.FUNCTIONAL,
        parent_id=data.parent_id, level=data.level, feature_id=data.feature_id,
        schema=representation.resolve_schema(ctx.connection, ctx.project_id, data.schema_ref),
        attributes=data.attributes, tags=data.tags, external_refs=data.external_refs,
        criteria=[c.model_dump() for c in data.criteria or []], requirement_id=data.id,
        version=history[-1].version + 1 if history else 1)   # an id that comes back continues its history
    if data.depends_on:
        link_depends_on(ctx, created, data.depends_on)
    _versioned(ctx, None, created, 'Requisito creado')
    ctx.emit('requirement.created', REQUIREMENT, created.id, {'code': created.code, 'title': created.title})
    return _out(ctx, created)


class UpdateInput(_Content):
    requirement_id: str = Field(..., max_length=36)
    title: str | None = Field(None, max_length=250)


def _update(ctx: CapabilityContext, data: UpdateInput) -> RequirementOut:
    before = _own(ctx, data.requirement_id)
    given = data.model_dump(exclude_unset=True, exclude={'requirement_id', 'depends_on'})
    if 'criteria' in given:
        given['criteria'] = [c.model_dump() for c in data.criteria or []]
    schema = representation.resolve_schema(ctx.connection, ctx.project_id, before.schema_ref, before.schema_version)
    after = requirements.update_requirement(ctx.connection, _next_code(ctx), before.id, by=ctx.actor.id,
                                            at=utc_now(), may_change_approved=ctx.may_change_approved,
                                            schema=schema, **given)
    if data.depends_on is not None:
        link_depends_on(ctx, after, data.depends_on)
    _versioned(ctx, before, after, 'Requisito actualizado')
    if after.version != before.version:
        ctx.emit('requirement.updated', REQUIREMENT, after.id, {'version': after.version})
    return _out(ctx, after)


class TransitionInput(RequirementRef):
    to: Literal['DRAFT', 'IN_REVIEW', 'ACTIVE', 'DEPRECATED']


def _transition(ctx: CapabilityContext, data: TransitionInput) -> RequirementOut:
    before = _own(ctx, data.requirement_id)
    after = requirements.transition_requirement(ctx.connection, before.id, LifecycleStatus(data.to), by=ctx.actor.id,
                                                at=utc_now(), may_change_approved=ctx.may_change_approved)
    _versioned(ctx, before, after, f'Estado: {data.to}')
    return _out(ctx, after)


def _approve(ctx: CapabilityContext, data: RequirementRef) -> RequirementOut:
    before = _own(ctx, data.requirement_id)
    after = requirements.approve_requirement(ctx.connection, before.id, by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, 'Requisito aprobado')
    ctx.emit('requirement.approved', REQUIREMENT, after.id, {'version': after.version})
    return _out(ctx, after)


def _archive(ctx: CapabilityContext, data: RequirementRef) -> RequirementOut:
    before = _own(ctx, data.requirement_id)
    after = requirements.archive_requirement(ctx.connection, before.id, by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, 'Requisito archivado')
    ctx.emit('requirement.archived', REQUIREMENT, after.id)
    return _out(ctx, after)


class DeleteOutput(BaseModel):
    id: str
    code: str | None
    title: str


def _delete(ctx: CapabilityContext, data: RequirementRef) -> DeleteOutput:
    found = _own(ctx, data.requirement_id)
    dependents = traceability.incoming_links(ctx.connection, REQUIREMENT, found.id, DEPENDS_ON)
    if dependents:
        raise PreconditionFailed(f'No se puede eliminar: {len(dependents)} historia(s) dependen de esta. '
                                 'Quita la dependencia primero.')
    verifying = traceability.incoming_links(ctx.connection, REQUIREMENT, found.id, traceability.LinkType.VERIFIES)
    if verifying:
        raise PreconditionFailed(f'No se puede eliminar: tiene {len(verifying)} caso(s) de prueba ligado(s). '
                                 'Desvincúlalos primero.')
    requirements.delete_requirement(ctx.connection, found.id)
    governance.forget_threads_about(ctx.connection, governance.ThreadSubject.REQUIREMENT, found.id)
    traceability.remove_links_of(ctx.connection, REQUIREMENT, found.id)
    ctx.touch(REQUIREMENT, found.id, found.version)
    ctx.emit('requirement.deleted', REQUIREMENT, found.id, {'code': found.code, 'title': found.title})
    return DeleteOutput(id=found.id, code=found.code, title=found.title)


class CodesConfigureInput(_Input):
    artifact_type: Literal['REQUIREMENT', 'ACCEPTANCE_CRITERION']
    prefix: str = Field(..., max_length=10)


class CodesOutput(BaseModel):
    artifact_type: str
    prefix: str
    numbered: int


def _configure_codes(ctx: CapabilityContext, data: CodesConfigureInput) -> CodesOutput:
    """Sets the prefix (while unused) and numbers, oldest first, what exists without a code."""
    artifact_type = ArtifactType(data.artifact_type)
    counter, _ = projects.configure_codes(ctx.connection, ctx.project_id, artifact_type, data.prefix)
    changed = requirements.number_uncoded(ctx.connection, ctx.project_id, artifact_type, _next_code(ctx))
    ctx.touch(ArtifactType.PROJECT.value, ctx.project_id)
    return CodesOutput(artifact_type=artifact_type.value, prefix=counter.prefix, numbered=len(changed))


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('requirements.list', 'Lista los requisitos del proyecto, con criterios y dependencias.',
               EffectClass.READ, _Input, ListOutput, _list, **_REF),
    Capability('requirements.get', 'Devuelve un requisito con sus criterios y dependencias.', EffectClass.READ,
               RequirementRef, RequirementOut, _get, **_REF),
    Capability('requirements.history', 'Devuelve las versiones de un requisito, de la más reciente a la primera.',
               EffectClass.READ, RequirementRef, HistoryOutput, _history, **_REF),
    Capability('requirements.create', 'Crea un requisito con su esquema (solo el título es obligatorio).',
               EffectClass.WRITE, CreateInput, RequirementOut, _create, events=('requirement.created',), **_REF),
    Capability('requirements.update', 'Cambia el contenido, criterios incluidos (agregar, editar, quitar, '
               'reordenar); sube la versión.', EffectClass.WRITE, UpdateInput, RequirementOut, _update,
               events=('requirement.updated',), **_REF),
    Capability('requirements.transition', 'Mueve el requisito entre borrador, en revisión, activo y obsoleto.',
               EffectClass.WRITE, TransitionInput, RequirementOut, _transition, **_REF),
    Capability('requirements.approve', 'Aprueba el requisito.', EffectClass.APPROVE, RequirementRef,
               RequirementOut, _approve, events=('requirement.approved',), **_REF),
    Capability('requirements.archive', 'Archiva el requisito.', EffectClass.DESTRUCTIVE, RequirementRef,
               RequirementOut, _archive, events=('requirement.archived',), **_REF),
    Capability('requirements.delete', 'Elimina el requisito y sus criterios. Irreversible.', EffectClass.DESTRUCTIVE,
               RequirementRef, DeleteOutput, _delete, events=('requirement.deleted',), **_REF),
    Capability('requirements.codes.configure', 'Fija el prefijo de código de requisitos o criterios y numera lo '
               'que exista sin código.', EffectClass.WRITE, CodesConfigureInput, CodesOutput, _configure_codes,
               **_REF),
]
