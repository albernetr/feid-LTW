"""Materialization capabilities: how a test is carried out.

- E6.2a: a test specification's own implementation, one technical step per test step.
- E6.2b (A′): an implementation on its own — a request saved from the workbench, a browser test, a conversation —
  that needs only a title and may IMPLEMENT a test specification whenever someone links it.

An implementation that IMPLEMENTS a specification points to the version it implements; when the specification
moves on, the implementation shows it is behind."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability

IMPLEMENTATION = ArtifactType.TEST_IMPLEMENTATION.value
SPECIFICATION = ArtifactType.TEST_SPECIFICATION.value
IMPLEMENTS = traceability.LinkType.IMPLEMENTS


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class StepOut(BaseModel):
    id: str
    position: int
    test_step_id: str | None
    kind: str
    technical: dict


class ImplementationOut(BaseModel):
    id: str
    project_id: str
    title: str
    specification_id: str | None
    specification_version: int | None
    standalone: bool = Field(description='No implementa ningún caso de prueba')
    own: bool = Field(description='Es la implementación propia de su caso de prueba (se edita desde él)')
    version: int
    kind: str
    automated: bool
    environment_id: str | None
    tags: list[str]
    settings: dict
    attributes: dict
    steps: list[StepOut]
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def _out(i: materialization.TestImplementation) -> ImplementationOut:
    return ImplementationOut(
        id=i.id, project_id=i.project_id, title=i.title, specification_id=i.specification_id,
        specification_version=i.specification_version, standalone=i.standalone, own=materialization.is_own(i),
        version=i.version, kind=i.kind.value, automated=i.automated, environment_id=i.environment_id,
        tags=list(i.tags), settings=i.settings, attributes=i.attributes,
        steps=[StepOut(**s.snapshot()) for s in i.steps], created_by=i.created_by, created_at=i.created_at,
        updated_by=i.updated_by, updated_at=i.updated_at)


def _specification(ctx: CapabilityContext, specification_id: str) -> test_design.TestSpecification:
    found = test_design.get_specification(ctx.connection, specification_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Caso de prueba inexistente', specification_id=specification_id)
    return found


def _implementation(ctx: CapabilityContext, implementation_id: str) -> materialization.TestImplementation:
    found = materialization.get_implementation(ctx.connection, implementation_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Implementación inexistente', implementation_id=implementation_id)
    return found


def _first_version(ctx: CapabilityContext, implementation_id: str) -> int:
    """An implementation that comes back (same id) continues its history."""
    history = traceability.artifact_history(ctx.connection, IMPLEMENTATION, implementation_id)
    return history[-1].version + 1 if history else 1


def link_specification(ctx: CapabilityContext, implementation: materialization.TestImplementation) -> None:
    targets = [(SPECIFICATION, implementation.specification_id, implementation.specification_version)] \
        if implementation.specification_id else []
    traceability.set_outgoing_links(ctx.connection, project_id=implementation.project_id, link_type=IMPLEMENTS,
                                    source_type=IMPLEMENTATION, source_id=implementation.id,
                                    source_version=implementation.version, targets=targets, by=ctx.actor.id,
                                    at=utc_now())


def _versioned(ctx: CapabilityContext, before, after, summary: str) -> None:
    if before is None or after.version != before.version:
        ctx.record_version(IMPLEMENTATION, after.id, after.version, after.snapshot(), summary)
        link_specification(ctx, after)
        ctx.emit('test_implementation.saved', IMPLEMENTATION, after.id, {'version': after.version})
    else:
        ctx.touch(IMPLEMENTATION, after.id, after.version)   # unchanged, or only a proof / exploration state


# --------------------------------------------------------------------------- reads

class SpecificationRef(_Input):
    specification_id: str = Field(..., max_length=36)


class ForSpecificationOutput(BaseModel):
    implementation: ImplementationOut | None = Field(description='Su implementación propia, paso a paso')
    implementing: list[ImplementationOut] = Field(description='Las implementaciones sueltas que lo implementan')
    specification_version: int = Field(description='La versión actual del caso de prueba')
    outdated: bool = Field(description='La implementación propia es de una versión anterior del caso de prueba')


def _for_specification(ctx: CapabilityContext, data: SpecificationRef) -> ForSpecificationOutput:
    specification = _specification(ctx, data.specification_id)
    found = materialization.implementations_of(ctx.connection, specification.id)
    own = next((i for i in found if materialization.is_own(i)), None)
    if own is not None:
        ctx.touch(IMPLEMENTATION, own.id, own.version)
    return ForSpecificationOutput(implementation=_out(own) if own else None,
                                  implementing=[_out(i) for i in found if i is not own],
                                  specification_version=specification.version,
                                  outdated=bool(own and own.specification_version < specification.version))


class ListInput(_Input):
    standalone: bool | None = Field(None, description='Solo las sueltas (true) o solo las que implementan un caso '
                                                      'de prueba (false)')
    kind: materialization.StepKind | None = None


class ListOutput(BaseModel):
    implementations: list[ImplementationOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = materialization.list_implementations(ctx.connection, ctx.project_id)
    if data.standalone is not None:
        found = [i for i in found if (not materialization.is_own(i)) == data.standalone]
    if data.kind is not None:
        found = [i for i in found if i.kind is data.kind]
    return ListOutput(implementations=[_out(i) for i in found])


class ImplementationRef(_Input):
    implementation_id: str = Field(..., max_length=36)


class GetOutput(BaseModel):
    implementation: ImplementationOut
    outdated: bool = Field(description='Implementa una versión anterior de su caso de prueba')


def _get(ctx: CapabilityContext, data: ImplementationRef) -> GetOutput:
    found = _implementation(ctx, data.implementation_id)
    outdated = False
    if found.specification_id:
        specification = test_design.get_specification(ctx.connection, found.specification_id)
        outdated = bool(specification and found.specification_version < specification.version)
    ctx.touch(IMPLEMENTATION, found.id, found.version)
    return GetOutput(implementation=_out(found), outdated=outdated)


# --------------------------------------------------------------------------- writes

class OwnStepIn(_Input):
    test_step_id: str = Field(..., max_length=36, description='El paso del caso de prueba que se ejecuta')
    kind: materialization.StepKind = materialization.StepKind.MANUAL
    technical: dict = Field(default_factory=dict, description='Petición HTTP o acción de navegador, con aserciones')


class SaveInput(SpecificationRef):
    steps: list[OwnStepIn] = Field(default_factory=list)


class SaveOutput(BaseModel):
    implementation: ImplementationOut | None


def _save(ctx: CapabilityContext, data: SaveInput) -> SaveOutput:
    """Creates, changes or removes (when nothing is left to carry out) the specification's own implementation."""
    specification = _specification(ctx, data.specification_id)
    implementation_id = materialization.implementation_id_for(specification.id)
    before, after = materialization.save_for_specification(
        ctx.connection, project_id=ctx.project_id, specification_id=specification.id,
        specification_version=specification.version, test_step_ids=[s.id for s in specification.steps],
        steps=[s.model_dump() for s in data.steps], by=ctx.actor.id, at=utc_now(),
        first_version=_first_version(ctx, implementation_id))
    if after is None:
        if before is not None:
            traceability.remove_links_of(ctx.connection, IMPLEMENTATION, before.id)
            ctx.touch(IMPLEMENTATION, before.id, before.version)
            ctx.emit('test_implementation.deleted', IMPLEMENTATION, before.id, {'specification_id': specification.id})
        return SaveOutput(implementation=None)
    _versioned(ctx, before, after, 'Implementación creada' if before is None else 'Implementación actualizada')
    return SaveOutput(implementation=_out(after))


class StepIn(_Input):
    id: str | None = Field(None, max_length=36, description='El id de un paso que ya tenía, para conservarlo')
    test_step_id: str | None = Field(None, max_length=36, description='El paso del caso de prueba que ejecuta, si '
                                                                      'implementa uno')
    kind: materialization.StepKind = materialization.StepKind.HTTP
    technical: dict = Field(default_factory=dict, description='Petición HTTP, acción de navegador o turno de '
                                                              'conversación, con sus aserciones y extracciones')


class CreateInput(_Input):
    id: str | None = Field(None, max_length=36, description='Para conservar el id de un caso que llega de otro '
                                                            'lado (importación)')
    title: str = Field(..., max_length=250)
    steps: list[StepIn] = Field(default_factory=list)
    specification_id: str | None = Field(None, max_length=36, description='El caso de prueba que implementa')
    environment_id: str | None = Field(None, max_length=36, description='Dónde se ejecuta por defecto')
    tags: list[str] = Field(default_factory=list)
    settings: dict = Field(default_factory=dict, description='Cómo se ejecuta: tiempos de espera, grabación')
    attributes: dict = Field(default_factory=dict, description='Lo demás que lleva: origen, notas, pistas de código')


class WriteOutput(BaseModel):
    implementation: ImplementationOut


def _test_step_ids(ctx: CapabilityContext, specification_id: str | None) -> tuple[int | None, list[str] | None]:
    if not specification_id:
        return None, None
    specification = _specification(ctx, specification_id)
    return specification.version, [s.id for s in specification.steps]


def _create(ctx: CapabilityContext, data: CreateInput) -> WriteOutput:
    version, test_step_ids = _test_step_ids(ctx, data.specification_id)
    if data.id and data.specification_id and data.id == materialization.implementation_id_for(data.specification_id):
        raise InvalidValue('Ese id es el de la implementación propia del caso de prueba')
    created = materialization.create_implementation(
        ctx.connection, project_id=ctx.project_id, implementation_id=data.id, title=data.title,
        steps=[s.model_dump() for s in data.steps], specification_id=data.specification_id,
        specification_version=version, test_step_ids=test_step_ids, environment_id=data.environment_id,
        tags=data.tags, settings=data.settings, attributes=data.attributes, by=ctx.actor.id, at=utc_now(),
        first_version=_first_version(ctx, data.id) if data.id else 1)
    _versioned(ctx, None, created, 'Implementación creada')
    return WriteOutput(implementation=_out(created))


class UpdateInput(ImplementationRef):
    title: str | None = Field(None, max_length=250)
    steps: list[StepIn] | None = None
    specification_id: str | None = Field(None, max_length=36, description='El caso de prueba que implementa; null '
                                                                          'para que vuelva a quedar suelta')
    environment_id: str | None = Field(None, max_length=36)
    tags: list[str] | None = None
    settings: dict | None = None
    attributes: dict | None = None


def _update(ctx: CapabilityContext, data: UpdateInput) -> WriteOutput:
    """Only what was given changes (an absent field stays; `specification_id: null` unlinks)."""
    _implementation(ctx, data.implementation_id)
    given = data.model_fields_set
    fields = {key: getattr(data, key) for key in ('title', 'environment_id', 'tags', 'settings', 'attributes')
              if key in given}
    current = materialization.get_implementation(ctx.connection, data.implementation_id)
    specification_id = data.specification_id if 'specification_id' in given else current.specification_id
    version, test_step_ids = _test_step_ids(ctx, specification_id)
    if 'specification_id' in given:
        fields['specification'] = (specification_id, version) if specification_id else None
    elif specification_id and 'steps' in given:
        fields['specification'] = (specification_id, version)   # rewriting the steps implements the current one
    if 'steps' in given:
        fields['steps'] = [s.model_dump() for s in data.steps or []]
    before, after = materialization.update_implementation(ctx.connection, data.implementation_id,
                                                          test_step_ids=test_step_ids, by=ctx.actor.id, at=utc_now(),
                                                          **fields)
    _versioned(ctx, before, after, 'Implementación actualizada')
    return WriteOutput(implementation=_out(after))


class DeleteOutput(BaseModel):
    id: str
    title: str


def _delete(ctx: CapabilityContext, data: ImplementationRef) -> DeleteOutput:
    found = _implementation(ctx, data.implementation_id)
    if materialization.is_own(found):
        raise InvalidValue('La implementación propia de un caso de prueba se quita desde el caso de prueba')
    users = [f'el flujo «{w.title}»' for w in materialization.list_workflows(ctx.connection, found.project_id)
             if any(s.implementation_id == found.id for s in w.steps)]
    users += [f'la suite «{s.title}»' for s in test_design.list_suites(ctx.connection, found.project_id)
              if any(m.member_id == found.id for m in s.members)]
    if users:      # they would fail when they run, without saying why
        raise PreconditionFailed(f'No se puede eliminar «{found.title}»: la usan {", ".join(users)}')
    materialization.delete_implementation(ctx.connection, found.id)
    exploration.delete_conversation_of(ctx.connection, found.id)
    governance.forget_threads_about(ctx.connection, governance.ThreadSubject.TEST_IMPLEMENTATION, found.id)
    traceability.remove_links_of(ctx.connection, IMPLEMENTATION, found.id)
    ctx.touch(IMPLEMENTATION, found.id, found.version)
    ctx.emit('test_implementation.deleted', IMPLEMENTATION, found.id, {'title': found.title})
    return DeleteOutput(id=found.id, title=found.title)


# --------------------------------------------------------------------------- a conversation's session

class SessionInput(_Input):
    implementation_id: str = Field(..., max_length=36)
    chat_session: dict = Field(description='{thread_id, messages, suite_id}: la transcripción para retomarla')


def _keep_session(ctx: CapabilityContext, data: SessionInput) -> WriteOutput:
    """The transcript of a saved conversation, kept to resume it as it was. It is not a change of the test: no new
    version."""
    current = _implementation(ctx, data.implementation_id)
    return _update(ctx, UpdateInput(implementation_id=current.id,
                                    attributes={**current.attributes, 'chat_session': data.chat_session}))


# --------------------------------------------------------------------------- browser-test steps

class _NoInput(_Input):
    pass


class VocabularyOutput(BaseModel):
    actions: dict[str, dict] = Field(description='{acción: {label, needs}} de los pasos de una prueba de navegador')
    locator_kinds: list[str]


def _vocabulary(ctx: CapabilityContext, data: _NoInput) -> VocabularyOutput:
    return VocabularyOutput(actions=materialization.STEP_ACTIONS, locator_kinds=list(materialization.LOCATOR_KINDS))


class AssertionVocabularyOutput(BaseModel):
    types: dict[str, dict] = Field(description='{tipo: {label, fields}} de las reglas de una respuesta')
    json_types: list[str]


def _assertion_vocabulary(ctx: CapabilityContext, data: _NoInput) -> AssertionVocabularyOutput:
    return AssertionVocabularyOutput(types=materialization.ASSERTION_TYPES, json_types=list(materialization.JSON_TYPES))


class EnrichmentVocabularyOutput(BaseModel):
    actions: dict[str, str] = Field(description='{acción: etiqueta} de una regla de enriquecimiento')
    targets: dict[str, str] = Field(description='{destino: etiqueta}: qué parte del request cambia')
    source_types: dict[str, str] = Field(description='{origen: etiqueta}: de dónde sale el valor')


def _enrichment_vocabulary(ctx: CapabilityContext, data: _NoInput) -> EnrichmentVocabularyOutput:
    return EnrichmentVocabularyOutput(actions=materialization.ENRICH_ACTIONS, targets=materialization.ENRICH_TARGETS,
                                      source_types=materialization.SOURCE_TYPES)


class CodegenInput(_Input):
    script: str = Field(..., max_length=500_000, description='Script Python de Playwright Codegen (no se ejecuta)')


class StepsOutput(BaseModel):
    steps: list[dict]
    unsupported: list[dict] = Field(description='[{line, code, reason}] lo que no se pudo traducir')


def _from_codegen(ctx: CapabilityContext, data: CodegenInput) -> StepsOutput:
    try:
        return StepsOutput(**materialization.steps_from_codegen(data.script))
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc


_REF = dict(requires_project=True)
_EVENTS = ('test_implementation.saved', 'test_implementation.deleted')
CAPABILITIES = [
    Capability('materialization.implementations.for_specification', 'Devuelve la implementación propia de un caso '
               'de prueba (cómo se ejecuta cada paso), si quedó atrás de su versión, y las implementaciones sueltas '
               'que lo implementan.', EffectClass.READ, SpecificationRef, ForSpecificationOutput, _for_specification,
               **_REF),
    Capability('materialization.implementations.list', 'Lista las implementaciones del proyecto (todas, solo las '
               'sueltas o solo las que implementan un caso de prueba; por tipo).', EffectClass.READ, ListInput,
               ListOutput, _list, **_REF),
    Capability('materialization.implementations.get', 'Devuelve una implementación y si quedó atrás de su caso de '
               'prueba.', EffectClass.READ, ImplementationRef, GetOutput, _get, **_REF),
    Capability('materialization.implementations.save_for_specification', 'Fija cómo se ejecuta cada paso de un caso '
               'de prueba; sin nada que ejecutar, la implementación propia desaparece.', EffectClass.WRITE,
               SaveInput, SaveOutput, _save, events=_EVENTS, **_REF),
    Capability('materialization.implementations.create', 'Crea una implementación suelta (una petición, una prueba '
               'de navegador o una conversación); basta con el nombre.', EffectClass.WRITE, CreateInput, WriteOutput,
               _create, events=_EVENTS, **_REF),
    Capability('materialization.implementations.update', 'Cambia una implementación suelta: nombre, pasos, ambiente, '
               'etiquetas, opciones, o el caso de prueba que implementa.', EffectClass.WRITE, UpdateInput,
               WriteOutput, _update, events=_EVENTS, **_REF),
    Capability('materialization.implementations.delete', 'Elimina una implementación suelta.', EffectClass.WRITE,
               ImplementationRef, DeleteOutput, _delete, events=_EVENTS, **_REF),
    Capability('materialization.implementations.keep_session', 'Guarda la transcripción de una conversación guardada '
               'para retomarla (no crea una versión nueva).', EffectClass.WRITE, SessionInput, WriteOutput,
               _keep_session, events=_EVENTS, **_REF),
    Capability('materialization.ui_steps.vocabulary', 'Las acciones y los localizadores de los pasos de una prueba de '
               'navegador.', EffectClass.READ, _NoInput, VocabularyOutput, _vocabulary),
    Capability('materialization.assertions.vocabulary', 'Los tipos de regla con que se prueba una respuesta y los '
               'tipos JSON que una regla puede esperar.', EffectClass.READ, _NoInput, AssertionVocabularyOutput,
               _assertion_vocabulary),
    Capability('materialization.workflows.enrichment_vocabulary', 'Las acciones, destinos y orígenes de las reglas '
               'que alimentan un paso de un flujo con datos de pasos anteriores.', EffectClass.READ, _NoInput,
               EnrichmentVocabularyOutput, _enrichment_vocabulary),
    Capability('materialization.ui_steps.from_codegen', 'Traduce un script de Playwright Codegen a pasos de una prueba '
               'de navegador, sin ejecutarlo; informa lo que no se pudo traducir.', EffectClass.READ, CodegenInput,
               StepsOutput, _from_codegen),
]
