"""The features (Funcionalidades) of a project (CR-12): register them, and read whether the flows that validate each
one pass. The rules of a feature live in `projects`; this composes them with what refers to it — flows and tests
(materialization), requirements and test specifications."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .specification_records import last_run_data, latest_decisive, runs_of

FEATURE = ArtifactType.FEATURE.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FeatureRef(_Input):
    feature_id: str = Field(..., max_length=36)


class FeatureOut(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    external_ref: str
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


class FeatureOutput(BaseModel):
    feature: FeatureOut


def _out(f: projects.Feature) -> FeatureOut:
    return FeatureOut(**{name: getattr(f, name) for name in FeatureOut.model_fields})


def _own(ctx: CapabilityContext, feature_id: str) -> projects.Feature:
    found = projects.get_feature(ctx.connection, feature_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Funcionalidad inexistente', feature_id=feature_id)
    return found


def _done(ctx: CapabilityContext, found: projects.Feature) -> FeatureOutput:
    ctx.touch(FEATURE, found.id, found.revision)
    return FeatureOutput(feature=_out(found))


class ListOutput(BaseModel):
    features: list[FeatureOut] = Field(description='Las más recientes primero')


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(features=[_out(f) for f in projects.list_features(ctx.connection, ctx.project_id)])


def _get(ctx: CapabilityContext, data: FeatureRef) -> FeatureOutput:
    return _done(ctx, _own(ctx, data.feature_id))


class CreateInput(_Input):
    id: str | None = Field(None, max_length=36)
    name: str = Field(..., max_length=255)
    description: str = ''
    external_ref: str = Field('', max_length=255, description='Lo que es en el gestor del equipo (p. ej. el ID del Feature)')


def _create(ctx: CapabilityContext, data: CreateInput) -> FeatureOutput:
    return _done(ctx, projects.create_feature(
        ctx.connection, project_id=ctx.project_id, feature_id=data.id, name=data.name, description=data.description,
        external_ref=data.external_ref, by=ctx.actor.id, at=utc_now()))


class UpdateInput(FeatureRef):
    name: str | None = Field(None, max_length=255)
    description: str | None = None
    external_ref: str | None = Field(None, max_length=255)


def _update(ctx: CapabilityContext, data: UpdateInput) -> FeatureOutput:
    given = {k: v for k, v in data.model_dump(exclude={'feature_id'}).items() if v is not None}
    return _done(ctx, projects.update_feature(ctx.connection, data.feature_id, project_id=ctx.project_id,
                                              by=ctx.actor.id, at=utc_now(), **given))


def _used_by(ctx: CapabilityContext, feature_id: str) -> str:
    tests = [t for t in materialization.list_implementations(ctx.connection, ctx.project_id) if not materialization.is_own(t)]
    uses = [
        (sum((w.attributes or {}).get('feature_id') == feature_id
             for w in materialization.list_workflows(ctx.connection, ctx.project_id)), 'flujo(s)'),
        (sum(r.feature_id == feature_id for r in requirements.list_requirements(ctx.connection, ctx.project_id)), 'requisito(s)'),
        (sum(s.feature_id == feature_id for s in test_design.list_specifications(ctx.connection, ctx.project_id)),
         'caso(s) de prueba'),
        (sum((t.attributes or {}).get('feature_id') == feature_id for t in tests), 'conversación(es)')]
    return ', '.join(f'{count} {label}' for count, label in uses if count)


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: FeatureRef) -> DeleteOutput:
    found = _own(ctx, data.feature_id)
    used = _used_by(ctx, found.id)
    if used:
        raise PreconditionFailed(f'No se puede eliminar: la usan {used}. Desvincúlalos primero.')
    projects.delete_feature(ctx.connection, found.id, project_id=ctx.project_id)
    ctx.touch(FEATURE, found.id)
    return DeleteOutput(id=found.id)


# --------------------------------------------------------------------------- whether it works today

class HealthInput(_Input):
    feature_id: str | None = Field(None, max_length=36, description='Solo esa; vacío: todas')


class FlowHealth(BaseModel):
    id: str
    name: str
    last_run: dict | None = Field(description='{id, status, started_at} de su última ejecución con resultado')


class FeatureHealth(BaseModel):
    feature_id: str
    flows: list[FlowHealth]
    passing: int
    total: int


class HealthOutput(BaseModel):
    features: list[FeatureHealth]


def _health(ctx: CapabilityContext, data: HealthInput) -> HealthOutput:
    """A feature is as healthy as the last decisive run of each flow that validates it."""
    features = [_own(ctx, data.feature_id)] if data.feature_id else projects.list_features(ctx.connection, ctx.project_id)
    last = latest_decisive(runs_of(ctx.connection, ctx.project_id, execution.TargetType.WORKFLOW))
    flows: dict[str, list[FlowHealth]] = {}
    for workflow in materialization.list_workflows(ctx.connection, ctx.project_id):
        feature_id = (workflow.attributes or {}).get('feature_id')
        if feature_id:
            flows.setdefault(feature_id, []).append(
                FlowHealth(id=workflow.id, name=workflow.title, last_run=last_run_data(last.get(workflow.id))))
    return HealthOutput(features=[
        FeatureHealth(feature_id=f.id, flows=flows.get(f.id, []), total=len(flows.get(f.id, [])),
                      passing=sum(bool(w.last_run) and w.last_run['status'] == 'passed' for w in flows.get(f.id, [])))
        for f in features])


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('projects.features.list', 'Lista las funcionalidades del proyecto.', EffectClass.READ, _Input, ListOutput,
               _list, **_REF),
    Capability('projects.features.get', 'Devuelve una funcionalidad.', EffectClass.READ, FeatureRef, FeatureOutput,
               _get, **_REF),
    Capability('projects.features.create', 'Registra una funcionalidad de negocio; su nombre es único en el proyecto.',
               EffectClass.WRITE, CreateInput, FeatureOutput, _create, **_REF),
    Capability('projects.features.update', 'Cambia una funcionalidad.', EffectClass.WRITE, UpdateInput, FeatureOutput,
               _update, **_REF),
    Capability('projects.features.delete', 'Elimina una funcionalidad que nada usa. Irreversible.',
               EffectClass.DESTRUCTIVE, FeatureRef, DeleteOutput, _delete, **_REF),
    Capability('projects.features.health', 'Los flujos que validan cada funcionalidad y cuántos pasan en su última '
               'ejecución.', EffectClass.READ, HealthInput, HealthOutput, _health, **_REF),
]
