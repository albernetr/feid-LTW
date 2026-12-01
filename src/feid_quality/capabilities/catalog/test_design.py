"""Test design capabilities. The project travels as the pipeline's `project_id`; a specification of another
project is, for these capabilities, one that does not exist. What a specification verifies (a requirement and
some of its criteria) is a VERIFIES trace link with the version of each end."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType, Priority
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

SPECIFICATION = ArtifactType.TEST_SPECIFICATION.value
REQUIREMENT = ArtifactType.REQUIREMENT.value
CRITERION = ArtifactType.ACCEPTANCE_CRITERION.value
VERIFIES = traceability.LinkType.VERIFIES
DEFAULT_SCHEMA = 'test_case_istqb'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class StepIn(_Input):
    id: str | None = Field(None, max_length=36, description='Vacío para un paso nuevo')
    action: str = ''
    expected: str = ''
    data: dict[str, str] = Field(default_factory=dict, description='Datos de negocio del paso')
    mapping: dict[str, str] = Field(default_factory=dict, description='Dato de negocio -> ubicación técnica')


class StepOut(BaseModel):
    id: str
    position: int
    action: str
    expected: str
    data: dict
    mapping: dict


class Verifies(_Input):
    requirement_id: str | None = Field(None, max_length=36)
    criterion_ids: list[str] = Field(default_factory=list, description='Criterios de ese requisito')


class SpecificationOut(BaseModel):
    id: str
    project_id: str
    code: str | None
    title: str
    preconditions: str
    lifecycle_status: str
    version: int
    priority: str
    test_type: str
    feature_id: str | None
    schema_ref: str
    schema_version: int
    attributes: dict
    tags: list[str]
    steps: list[StepOut]
    requirement_id: str | None
    criterion_ids: list[str]
    source: str
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def verifies(connection, specification_id: str) -> tuple[str | None, list[str]]:
    """(the requirement it verifies, those of its criteria it covers)."""
    links = traceability.outgoing_links(connection, SPECIFICATION, specification_id, VERIFIES)
    requirement_id = next((l.target_id for l in links if l.target_type == REQUIREMENT), None)
    return requirement_id, [l.target_id for l in links if l.target_type == CRITERION]


def _out(ctx: CapabilityContext, s: test_design.TestSpecification) -> SpecificationOut:
    requirement_id, criterion_ids = verifies(ctx.connection, s.id)
    return SpecificationOut(
        id=s.id, project_id=s.project_id, code=s.code, title=s.title, preconditions=s.preconditions,
        lifecycle_status=s.lifecycle_status.value, version=s.version, priority=s.priority.value,
        test_type=s.test_type.value, feature_id=s.feature_id, schema_ref=s.schema_ref,
        schema_version=s.schema_version, attributes=s.attributes, tags=list(s.tags),
        steps=[StepOut(**st.snapshot()) for st in s.steps], requirement_id=requirement_id,
        criterion_ids=criterion_ids, source=s.source.value, created_by=s.created_by, created_at=s.created_at, updated_by=s.updated_by,
        updated_at=s.updated_at)


def _next_code(ctx: CapabilityContext):
    def next_code(artifact_type: ArtifactType) -> str | None:
        codes = projects.next_codes(ctx.connection, ctx.project_id, artifact_type)
        return codes[0] if codes else None
    return next_code


def _own(ctx: CapabilityContext, specification_id: str) -> test_design.TestSpecification:
    found = test_design.get_specification(ctx.connection, specification_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Caso de prueba inexistente', specification_id=specification_id)
    return found


def link_verifies(ctx: CapabilityContext, s: test_design.TestSpecification, what: Verifies) -> None:
    """The requirement of the same project the specification verifies, and those of its criteria it covers;
    anything else is dropped (as the v1 did with a criterion that no longer exists)."""
    targets = []
    requirement = requirements.get_requirement(ctx.connection, what.requirement_id) \
        if what.requirement_id else None
    if requirement is not None and requirement.project_id == s.project_id:
        targets.append((REQUIREMENT, requirement.id, requirement.version))
        own = {c.id for c in requirement.criteria}
        targets += [(CRITERION, cid, requirement.version) for cid in dict.fromkeys(what.criterion_ids) if cid in own]
    traceability.set_outgoing_links(ctx.connection, project_id=s.project_id, link_type=VERIFIES,
                                    source_type=SPECIFICATION, source_id=s.id, source_version=s.version,
                                    targets=targets, by=ctx.actor.id, at=utc_now())


def _versioned(ctx: CapabilityContext, before, after: test_design.TestSpecification, summary: str) -> None:
    if before is None or after.version != before.version:
        ctx.record_version(SPECIFICATION, after.id, after.version, after.snapshot(), summary)
    else:
        ctx.touch(SPECIFICATION, after.id, after.version)


# --------------------------------------------------------------------------- reads

class ListInput(_Input):
    requirement_id: str | None = Field(None, max_length=36, description='Solo los que verifican ese requisito')


class ListOutput(BaseModel):
    specifications: list[SpecificationOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = test_design.list_specifications(ctx.connection, ctx.project_id)
    if data.requirement_id:
        verifying = {l.source_id for l in traceability.incoming_links(ctx.connection, REQUIREMENT,
                                                                     data.requirement_id, VERIFIES)}
        found = [s for s in found if s.id in verifying]
    return ListOutput(specifications=[_out(ctx, s) for s in found])


class SpecificationRef(_Input):
    specification_id: str = Field(..., max_length=36)


def _get(ctx: CapabilityContext, data: SpecificationRef) -> SpecificationOut:
    found = _own(ctx, data.specification_id)
    ctx.touch(SPECIFICATION, found.id, found.version)
    return _out(ctx, found)


class VersionOut(BaseModel):
    version: int
    change_summary: str | None
    origin: str
    created_by: str
    created_at: dt.datetime


class HistoryOutput(BaseModel):
    versions: list[VersionOut]


def _history(ctx: CapabilityContext, data: SpecificationRef) -> HistoryOutput:
    found = _own(ctx, data.specification_id)
    ctx.touch(SPECIFICATION, found.id, found.version)
    versions = traceability.artifact_history(ctx.connection, SPECIFICATION, found.id)
    return HistoryOutput(versions=[VersionOut(version=v.version, change_summary=v.change_summary,
                                              origin=v.origin.value, created_by=v.created_by,
                                              created_at=v.created_at)
                                   for v in sorted(versions, key=lambda v: -v.version)])


# --------------------------------------------------------------------------- writes

class _Content(_Input):
    preconditions: str | None = None
    priority: Priority | None = None
    test_type: test_design.TestType | None = None
    feature_id: str | None = Field(None, max_length=36)
    attributes: dict | None = Field(None, description='Campos propios del esquema del caso de prueba')
    tags: list[str] | None = None
    steps: list[StepIn] | None = None
    verifies: Verifies | None = Field(None, description='El requisito y los criterios que verifica')


class CreateInput(_Content):
    title: str = Field(..., max_length=250)
    schema_ref: str = Field(DEFAULT_SCHEMA, max_length=128, description='Esquema con el que se captura')
    id: str | None = Field(None, max_length=36, description='Solo al importar: conserva el id de origen')
    source: test_design.Source = Field(test_design.Source.MANUAL, description='De dónde viene: se fija al crear')


def _create(ctx: CapabilityContext, data: CreateInput) -> SpecificationOut:
    if projects.get_project(ctx.connection, ctx.project_id) is None:
        raise NotFound('Proyecto inexistente', project_id=ctx.project_id)
    history = traceability.artifact_history(ctx.connection, SPECIFICATION, data.id) if data.id else []
    created = test_design.create_specification(
        ctx.connection, _next_code(ctx), project_id=ctx.project_id, title=data.title, by=ctx.actor.id,
        at=utc_now(), preconditions=data.preconditions or '', priority=data.priority or Priority.MEDIUM,
        test_type=data.test_type or test_design.TestType.FUNCTIONAL, feature_id=data.feature_id,
        schema=representation.resolve_schema(ctx.connection, ctx.project_id, data.schema_ref),
        attributes=data.attributes, tags=data.tags, steps=[s.model_dump() for s in data.steps or []],
        specification_id=data.id, version=history[-1].version + 1 if history else 1, source=data.source)
    if data.verifies:
        link_verifies(ctx, created, data.verifies)
    _versioned(ctx, None, created, 'Caso de prueba creado')
    ctx.emit('test_specification.created', SPECIFICATION, created.id, {'code': created.code, 'title': created.title})
    return _out(ctx, created)


class UpdateInput(_Content):
    specification_id: str = Field(..., max_length=36)
    title: str | None = Field(None, max_length=250)


def _update(ctx: CapabilityContext, data: UpdateInput) -> SpecificationOut:
    before = _own(ctx, data.specification_id)
    fields = data.model_dump(exclude_unset=True, exclude={'specification_id', 'verifies', 'steps'})
    if 'attributes' in fields:
        fields['schema'] = representation.resolve_schema(ctx.connection, ctx.project_id, before.schema_ref,
                                                         before.schema_version)
    if data.steps is not None:
        fields['steps'] = [s.model_dump() for s in data.steps]
    after = test_design.update_specification(ctx.connection, before.id, by=ctx.actor.id, at=utc_now(),
                                             may_change_approved=ctx.may_change_approved, **fields)
    if 'verifies' in data.model_fields_set:
        link_verifies(ctx, after, data.verifies or Verifies())
    _versioned(ctx, before, after, 'Caso de prueba actualizado')
    if after.version != before.version:
        ctx.emit('test_specification.updated', SPECIFICATION, after.id, {'version': after.version})
    return _out(ctx, after)


class TransitionInput(SpecificationRef):
    to: Literal['DRAFT', 'IN_REVIEW', 'ACTIVE', 'DEPRECATED']


def _transition(ctx: CapabilityContext, data: TransitionInput) -> SpecificationOut:
    before = _own(ctx, data.specification_id)
    after = test_design.transition_specification(ctx.connection, before.id, test_design.FREE_STATUSES[
        [s.value for s in test_design.FREE_STATUSES].index(data.to)], by=ctx.actor.id, at=utc_now(),
        may_change_approved=ctx.may_change_approved)
    _versioned(ctx, before, after, f'Estado: {data.to}')
    return _out(ctx, after)


def _approve(ctx: CapabilityContext, data: SpecificationRef) -> SpecificationOut:
    before = _own(ctx, data.specification_id)
    after = test_design.approve_specification(ctx.connection, before.id, by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, 'Caso de prueba aprobado')
    ctx.emit('test_specification.approved', SPECIFICATION, after.id, {'version': after.version})
    return _out(ctx, after)


def _archive(ctx: CapabilityContext, data: SpecificationRef) -> SpecificationOut:
    before = _own(ctx, data.specification_id)
    after = test_design.archive_specification(ctx.connection, before.id, by=ctx.actor.id, at=utc_now())
    _versioned(ctx, before, after, 'Caso de prueba archivado')
    ctx.emit('test_specification.archived', SPECIFICATION, after.id, {'version': after.version})
    return _out(ctx, after)


class DeleteOutput(BaseModel):
    id: str
    code: str | None
    title: str


def _delete(ctx: CapabilityContext, data: SpecificationRef) -> DeleteOutput:
    found = _own(ctx, data.specification_id)
    # its own implementation goes with it; one that implemented it stays, on its own
    removed, released = materialization.release_specification(ctx.connection, found.id, by=ctx.actor.id, at=utc_now())
    for implementation in removed:
        traceability.remove_links_of(ctx.connection, ArtifactType.TEST_IMPLEMENTATION.value, implementation.id)
    for implementation in released:
        ctx.record_version(ArtifactType.TEST_IMPLEMENTATION.value, implementation.id, implementation.version,
                           implementation.snapshot(), 'Su caso de prueba se eliminó: queda suelta')
    for workflow in materialization.release_workflows(ctx.connection, found.id, by=ctx.actor.id, at=utc_now()):
        traceability.remove_links_of(ctx.connection, ArtifactType.TEST_WORKFLOW.value, workflow.id)
        ctx.record_version(ArtifactType.TEST_WORKFLOW.value, workflow.id, workflow.version, workflow.snapshot(),
                           'Su caso de prueba se eliminó: queda suelto')
    test_design.delete_specification(ctx.connection, found.id)
    governance.forget_threads_about(ctx.connection, governance.ThreadSubject.TEST_SPECIFICATION, found.id)
    traceability.remove_links_of(ctx.connection, SPECIFICATION, found.id)
    ctx.touch(SPECIFICATION, found.id, found.version)
    ctx.emit('test_specification.deleted', SPECIFICATION, found.id, {'code': found.code, 'title': found.title})
    return DeleteOutput(id=found.id, code=found.code, title=found.title)


class CodesConfigureInput(_Input):
    prefix: str = Field(..., max_length=10)


class CodesOutput(BaseModel):
    prefix: str
    numbered: int


def _configure_codes(ctx: CapabilityContext, data: CodesConfigureInput) -> CodesOutput:
    counter, _ = projects.configure_codes(ctx.connection, ctx.project_id, ArtifactType.TEST_SPECIFICATION, data.prefix)
    changed = test_design.number_uncoded(ctx.connection, ctx.project_id, _next_code(ctx))
    ctx.touch(ArtifactType.PROJECT.value, ctx.project_id)
    return CodesOutput(prefix=counter.prefix, numbered=len(changed))


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('test_design.specifications.list', 'Lista los casos de prueba del proyecto (o los que verifican un '
               'requisito), con sus pasos.', EffectClass.READ, ListInput, ListOutput, _list, **_REF),
    Capability('test_design.specifications.get', 'Devuelve un caso de prueba con sus pasos y lo que verifica.',
               EffectClass.READ, SpecificationRef, SpecificationOut, _get, **_REF),
    Capability('test_design.specifications.history', 'Devuelve las versiones de un caso de prueba, de la más '
               'reciente a la primera.', EffectClass.READ, SpecificationRef, HistoryOutput, _history, **_REF),
    Capability('test_design.specifications.create', 'Crea un caso de prueba con su esquema (solo el título es '
               'obligatorio).', EffectClass.WRITE, CreateInput, SpecificationOut, _create,
               events=('test_specification.created',), **_REF),
    Capability('test_design.specifications.update', 'Cambia el contenido, pasos incluidos (agregar, editar, quitar, '
               'reordenar) y lo que verifica; sube la versión.', EffectClass.WRITE, UpdateInput, SpecificationOut,
               _update, events=('test_specification.updated',), **_REF),
    Capability('test_design.specifications.transition', 'Mueve el caso de prueba entre borrador, en revisión, '
               'activo y obsoleto.', EffectClass.WRITE, TransitionInput, SpecificationOut, _transition, **_REF),
    Capability('test_design.specifications.approve', 'Aprueba el caso de prueba.', EffectClass.APPROVE,
               SpecificationRef, SpecificationOut, _approve, events=('test_specification.approved',), **_REF),
    Capability('test_design.specifications.archive', 'Archiva el caso de prueba.', EffectClass.DESTRUCTIVE,
               SpecificationRef, SpecificationOut, _archive, events=('test_specification.archived',), **_REF),
    Capability('test_design.specifications.delete', 'Elimina el caso de prueba y sus pasos. Irreversible.',
               EffectClass.DESTRUCTIVE, SpecificationRef, DeleteOutput, _delete,
               events=('test_specification.deleted',), **_REF),
    Capability('test_design.codes.configure', 'Fija el prefijo de código de casos de prueba y numera los que '
               'existan sin código.', EffectClass.WRITE, CodesConfigureInput, CodesOutput, _configure_codes, **_REF),
]
