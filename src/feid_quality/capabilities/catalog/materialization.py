"""Materialization capabilities (E6.2a): the implementation of a test specification — how each of its steps is
carried out. An implementation IMPLEMENTS a version of its specification; when the specification moves on, the
implementation shows it is behind."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

IMPLEMENTATION = ArtifactType.TEST_IMPLEMENTATION.value
SPECIFICATION = ArtifactType.TEST_SPECIFICATION.value
IMPLEMENTS = traceability.LinkType.IMPLEMENTS


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class StepIn(_Input):
    test_step_id: str = Field(..., max_length=36, description='El paso del caso de prueba que se ejecuta')
    kind: materialization.StepKind = materialization.StepKind.MANUAL
    technical: dict = Field(default_factory=dict, description='Petición HTTP o acción de navegador, con aserciones')


class StepOut(BaseModel):
    id: str
    position: int
    test_step_id: str
    kind: str
    technical: dict


class ImplementationOut(BaseModel):
    id: str
    project_id: str
    specification_id: str
    specification_version: int
    version: int
    kind: str
    automated: bool
    linked_case_id: str | None
    steps: list[StepOut]
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def _out(i: materialization.TestImplementation) -> ImplementationOut:
    return ImplementationOut(
        id=i.id, project_id=i.project_id, specification_id=i.specification_id,
        specification_version=i.specification_version, version=i.version, kind=i.kind.value, automated=i.automated,
        linked_case_id=i.linked_case_id, steps=[StepOut(**s.snapshot()) for s in i.steps], created_by=i.created_by,
        created_at=i.created_at, updated_by=i.updated_by, updated_at=i.updated_at)


def _specification(ctx: CapabilityContext, specification_id: str) -> test_design.TestSpecification:
    found = test_design.get_specification(ctx.connection, specification_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Caso de prueba inexistente', specification_id=specification_id)
    return found


# --------------------------------------------------------------------------- reads

class SpecificationRef(_Input):
    specification_id: str = Field(..., max_length=36)


class ForSpecificationOutput(BaseModel):
    implementation: ImplementationOut | None
    specification_version: int = Field(description='La versión actual del caso de prueba')
    outdated: bool = Field(description='La implementación es de una versión anterior del caso de prueba')


def _for_specification(ctx: CapabilityContext, data: SpecificationRef) -> ForSpecificationOutput:
    specification = _specification(ctx, data.specification_id)
    found = materialization.get_implementation(ctx.connection, materialization.implementation_id_for(specification.id))
    if found is not None:
        ctx.touch(IMPLEMENTATION, found.id, found.version)
    return ForSpecificationOutput(implementation=_out(found) if found else None,
                                  specification_version=specification.version,
                                  outdated=bool(found and found.specification_version < specification.version))


class ListOutput(BaseModel):
    implementations: list[ImplementationOut]


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(implementations=[_out(i) for i in materialization.list_implementations(ctx.connection,
                                                                                               ctx.project_id)])


# --------------------------------------------------------------------------- writes

class SaveInput(SpecificationRef):
    steps: list[StepIn] = Field(default_factory=list)
    linked_case_id: str | None = Field(None, max_length=36, description='Un caso ejecutable de la v1 (hasta E6.2b)')


class SaveOutput(BaseModel):
    implementation: ImplementationOut | None


def _save(ctx: CapabilityContext, data: SaveInput) -> SaveOutput:
    """Creates, changes or removes (when nothing is left to carry out) the specification's own implementation."""
    specification = _specification(ctx, data.specification_id)
    # an implementation that comes back (same stable id) continues its history
    history = traceability.artifact_history(ctx.connection, IMPLEMENTATION,
                                            materialization.implementation_id_for(specification.id))
    before, after = materialization.save_for_specification(
        ctx.connection, project_id=ctx.project_id, specification_id=specification.id,
        specification_version=specification.version, test_step_ids=[s.id for s in specification.steps],
        steps=[s.model_dump() for s in data.steps], linked_case_id=data.linked_case_id, by=ctx.actor.id,
        at=utc_now(), first_version=history[-1].version + 1 if history else 1)
    if after is None:
        if before is not None:
            traceability.remove_links_of(ctx.connection, IMPLEMENTATION, before.id)
            ctx.touch(IMPLEMENTATION, before.id, before.version)
            ctx.emit('test_implementation.deleted', IMPLEMENTATION, before.id, {'specification_id': specification.id})
        return SaveOutput(implementation=None)
    if before is None or after.version != before.version:
        ctx.record_version(IMPLEMENTATION, after.id, after.version, after.snapshot(),
                           'Implementación creada' if before is None else 'Implementación actualizada')
        traceability.set_outgoing_links(ctx.connection, project_id=after.project_id, link_type=IMPLEMENTS,
                                        source_type=IMPLEMENTATION, source_id=after.id, source_version=after.version,
                                        targets=[(SPECIFICATION, specification.id, specification.version)],
                                        by=ctx.actor.id, at=utc_now())
        ctx.emit('test_implementation.saved', IMPLEMENTATION, after.id, {'version': after.version})
    else:
        ctx.touch(IMPLEMENTATION, after.id, after.version)   # unchanged, or only a new proof of a trial run
    return SaveOutput(implementation=_out(after))


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('materialization.implementations.for_specification', 'Devuelve la implementación de un caso de '
               'prueba (cómo se ejecuta cada paso) y si quedó atrás de su versión.', EffectClass.READ,
               SpecificationRef, ForSpecificationOutput, _for_specification, **_REF),
    Capability('materialization.implementations.list', 'Lista las implementaciones del proyecto.', EffectClass.READ,
               _Input, ListOutput, _list, **_REF),
    Capability('materialization.implementations.save_for_specification', 'Fija cómo se ejecuta cada paso de un caso '
               'de prueba (y el caso ejecutable ligado); sin nada que ejecutar, la implementación desaparece.',
               EffectClass.WRITE, SaveInput, SaveOutput, _save,
               events=('test_implementation.saved', 'test_implementation.deleted'), **_REF),
]
