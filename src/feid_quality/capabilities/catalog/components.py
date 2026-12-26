"""A component of the project (CR-6): register it, say what it exposes, classify it, link where it runs, keep its
catalog (operations, views, the imported contract), move it to another project — and read it with what other
modules know of it: its environments, the tests that use it, how mature they are and the features that depend on
it. The rules of the component live in `test_items`; this composes them with the environments (execution), the
tests and flows (materialization) and the features (projects)."""
from __future__ import annotations

from functools import partial
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed
from feid_quality.shared_kernel.http import HTTP_METHODS

from ..context import CapabilityContext
from ..descriptor import Capability
from . import environments as _environments
from .test_items import TestItemOut, _out as _item_out

TEST_ITEM = ArtifactType.TEST_ITEM.value
CONTRACT_ENVIRONMENT_AUTH = {'type': 'none', 'secret': '', 'env_var': '', 'header': 'X-API-Key'}


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ComponentRef(_Input):
    test_item_id: str = Field(..., max_length=36)


# --------------------------------------------------------------------------- what is read of a component

class EnvironmentView(BaseModel):
    id: str
    name: str
    base_url: str
    exposes_backend: bool
    exposes_frontend: bool
    kind_label: str


class Maturity(BaseModel):
    rag: str = Field(description='green | amber | red | grey (sin datos)')
    passed: int
    with_data: int
    total: int


class ComponentView(BaseModel):
    item: TestItemOut
    kind_label: str = Field(description='Backend, Frontend o Backend + Frontend')
    status: str
    base_url: str | None = Field(description='La URL base que declara su contrato, si se puede saber')
    tags: list[str] = Field(description='Las etiquetas que declaran sus operaciones')
    environments: list[EnvironmentView] = Field(description='Dónde corre: los ligados, y los que coinciden con la '
                                                            'URL de su contrato')
    maturity: Maturity
    test_count: int = Field(description='Pruebas del proyecto que lo usan')


def _environment_view(found: execution.Environment) -> EnvironmentView:
    flags = execution.environment_flags(found.attributes)
    return EnvironmentView(id=found.id, name=found.name, base_url=found.base_url, exposes_backend=flags[0],
                           exposes_frontend=flags[1], kind_label=execution.environment_kind_label(found.attributes))


def _environments_of(component: test_items.TestItem, known: list[execution.Environment]) -> list[EnvironmentView]:
    """The environments linked to it (importing its contract links the one it declares)."""
    by_id = {e.id: e for e in known}
    return [_environment_view(by_id[i]) for i in component.definition.get('environment_ids') or [] if i in by_id]


class _Project:
    """What the project knows around its components, read once per call."""

    def __init__(self, ctx: CapabilityContext) -> None:
        self.environments = execution.list_environments(ctx.connection, ctx.project_id)
        self.tests = materialization.list_implementations(ctx.connection, ctx.project_id)
        self.executions = execution.list_executions(ctx.connection, ctx.project_id)

    def tests_of(self, component_id: str) -> list[materialization.TestImplementation]:
        return [t for t in self.tests if (t.attributes or {}).get('module_id') == component_id]

    def view(self, component: test_items.TestItem) -> ComponentView:
        tests = self.tests_of(component.id)
        return ComponentView(
            item=_item_out(component), kind_label=test_items.component_kind_label(component.definition),
            status=component.definition.get('status') or 'development',
            base_url=test_items.module_base_url(component.definition),
            tags=test_items.component_tags(component.definition),
            environments=_environments_of(component, self.environments),
            maturity=Maturity(**execution.status_report.maturity(self.executions, [t.id for t in tests])),
            test_count=len(tests))


def refuse_if_used(ctx: CapabilityContext, component_id: str, action: str) -> None:
    used = [t for t in materialization.list_implementations(ctx.connection, ctx.project_id)
            if (t.attributes or {}).get('module_id') == component_id]
    if used:
        raise PreconditionFailed(f'No se puede {action}: {len(used)} prueba(s) usan este componente. '
                                 'Muévelas o bórralas primero.')


def _component(ctx: CapabilityContext, item_id: str) -> test_items.TestItem:
    found = test_items.get_item(ctx.connection, item_id)
    if found is None or found.project_id != ctx.project_id or found.kind is not test_items.TestItemKind.COMPONENT:
        raise NotFound('Componente inexistente', test_item_id=item_id)
    return found


class VocabularyOutput(BaseModel):
    status_labels: dict[str, str] = Field(description='{estado: etiqueta} del ciclo de vida de un componente')
    http_methods: list[str]
    max_contract_bytes: int
    maturity_labels: dict[str, str] = Field(description='{green|amber|red|grey: etiqueta} del semáforo')


def _vocabulary(ctx: CapabilityContext, data: _Input) -> VocabularyOutput:
    return VocabularyOutput(status_labels=test_items.COMPONENT_STATUS_LABELS, http_methods=list(HTTP_METHODS),
                            max_contract_bytes=test_items.MAX_SPEC_BYTES, maturity_labels=execution.status_report.RAG)


class ListOutput(BaseModel):
    components: list[ComponentView] = Field(description='Los más recientes primero')


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    project = _Project(ctx)
    return ListOutput(components=[project.view(c) for c in test_items.list_items(
        ctx.connection, ctx.project_id, test_items.TestItemKind.COMPONENT)])


class TestUse(BaseModel):
    __test__ = False
    id: str
    title: str
    method: str = Field(description='Vacío en una prueba de navegador')
    path: str


class FeatureUse(BaseModel):
    id: str
    name: str


class DetailOutput(ComponentView):
    tests: list[TestUse] = Field(description='Las pruebas del proyecto que lo usan')
    features: list[FeatureUse] = Field(description='Las funcionalidades que dependen de él: las de los flujos con '
                                                   'alguna de sus pruebas')
    project_environments: list[EnvironmentView] = Field(description='Todos los ambientes del proyecto, con lo que '
                                                                    'sirve cada uno (para ligarlos o elegir uno)')


def _get(ctx: CapabilityContext, data: ComponentRef) -> DetailOutput:
    found = _component(ctx, data.test_item_id)
    ctx.touch(TEST_ITEM, found.id, found.revision)
    project = _Project(ctx)
    tests = project.tests_of(found.id)
    ids = {t.id for t in tests}
    feature_ids = []
    for flow in materialization.list_workflows(ctx.connection, ctx.project_id):
        feature_id = (flow.attributes or {}).get('feature_id')
        if feature_id and feature_id not in feature_ids and any(s.implementation_id in ids for s in flow.steps):
            feature_ids.append(feature_id)
    features = [f for f in (projects.get_feature(ctx.connection, i) for i in feature_ids) if f is not None]
    uses = []
    for test in tests:
        case = materialization.case_of(materialization.implementation_data(test))
        uses.append(TestUse(id=test.id, title=test.title, method=str(case.get('method') or ''),
                            path=str(case.get('path') or case.get('url') or '')))
    return DetailOutput(**project.view(found).model_dump(), tests=uses,
                        features=[FeatureUse(id=f.id, name=f.name) for f in features],
                        project_environments=[_environment_view(e) for e in project.environments])


# --------------------------------------------------------------------------- what is written

class ComponentOutput(BaseModel):
    item: TestItemOut


def _done(ctx: CapabilityContext, found: test_items.TestItem) -> ComponentOutput:
    ctx.touch(TEST_ITEM, found.id, found.revision)
    return ComponentOutput(item=_item_out(found))


def _environment_ids(ctx: CapabilityContext, environment_ids) -> list[str]:
    ids = list(dict.fromkeys(environment_ids or []))
    known = {e.id for e in execution.list_environments(ctx.connection, ctx.project_id)}
    if any(i not in known for i in ids):
        raise InvalidValue('Un ambiente no existe o no pertenece al proyecto')
    return ids


def _environment_for(ctx: CapabilityContext, base_url: str, name: str, *, auth: dict,
                     attributes: dict) -> tuple[execution.Environment, bool]:
    """The project's environment with that base URL, or a new one: (environment, created)."""
    wanted = base_url.rstrip('/')
    for found in execution.list_environments(ctx.connection, ctx.project_id):
        if (found.base_url or '').rstrip('/') == wanted:
            return found, False
    created = _environments._create(ctx, _environments.CreateInput(name=name, base_url=wanted, auth=auth,
                                                                   attributes=attributes))
    return execution.get_environment(ctx.connection, created.environment.id), True


class RegisterInput(_Input):
    name: str = Field(..., max_length=255)
    exposes_backend: bool = True
    exposes_frontend: bool = False
    environment_ids: list[str] = []
    module_ids: list[str] = []
    new_origin: str = Field('', max_length=2000, description='Una URL donde corre: registra (o reusa) su ambiente')


def _register(ctx: CapabilityContext, data: RegisterInput) -> ComponentOutput:
    environment_ids = _environment_ids(ctx, data.environment_ids)
    if data.new_origin.strip():
        try:
            origin, _path = execution.split_url(data.new_origin)
        except ValueError as exc:
            raise InvalidValue(str(exc)) from exc
        found, _created = _environment_for(ctx, origin, urlparse(origin).netloc, auth={'type': 'none'}, attributes={})
        if found.id not in environment_ids:
            environment_ids.append(found.id)
    return _done(ctx, test_items.register_component(
        ctx.connection, project_id=ctx.project_id, name=data.name, backend=data.exposes_backend,
        frontend=data.exposes_frontend, environment_ids=environment_ids, module_ids=data.module_ids,
        by=ctx.actor.id, at=utc_now()))


class IdentifyInput(ComponentRef):
    name: str = Field(..., max_length=255)
    exposes_backend: bool
    exposes_frontend: bool


def _identify(ctx: CapabilityContext, data: IdentifyInput) -> ComponentOutput:
    _component(ctx, data.test_item_id)
    return _done(ctx, test_items.identify_component(
        ctx.connection, data.test_item_id, project_id=ctx.project_id, name=data.name, backend=data.exposes_backend,
        frontend=data.exposes_frontend, by=ctx.actor.id, at=utc_now()))


class ClassifyInput(ComponentRef):
    module_ids: list[str] = []
    status: str | None = None


def _classify(ctx: CapabilityContext, data: ClassifyInput) -> ComponentOutput:
    _component(ctx, data.test_item_id)
    return _done(ctx, test_items.classify_component(
        ctx.connection, data.test_item_id, project_id=ctx.project_id, module_ids=data.module_ids, status=data.status,
        by=ctx.actor.id, at=utc_now()))


class EnvironmentsInput(ComponentRef):
    environment_ids: list[str] = []


def _link(ctx: CapabilityContext, data: EnvironmentsInput) -> ComponentOutput:
    _component(ctx, data.test_item_id)
    return _done(ctx, test_items.link_component_environments(
        ctx.connection, data.test_item_id, project_id=ctx.project_id,
        environment_ids=_environment_ids(ctx, data.environment_ids), by=ctx.actor.id, at=utc_now()))


class ContractEnvironment(BaseModel):
    id: str
    name: str
    base_url: str
    created: bool


class ContractEnvironmentOutput(BaseModel):
    item: TestItemOut
    environment: ContractEnvironment | None = Field(description='El ambiente de la URL que declara su contrato '
                                                                '(creado o reusado) y ya ligado; None si no se sabe')


def _contract_environment(ctx: CapabilityContext, found: test_items.TestItem) -> ContractEnvironmentOutput:
    """Its contract's server as an environment of the project (a contract always describes a backend), linked."""
    base = test_items.module_base_url(found.definition)
    if not base:
        return ContractEnvironmentOutput(item=_item_out(found), environment=None)
    environment, created = _environment_for(ctx, base, found.name[:60], auth=dict(CONTRACT_ENVIRONMENT_AUTH),
                                            attributes={'is_backend': True, 'is_frontend': False})
    linked = list(found.definition.get('environment_ids') or [])
    if environment.id not in linked:
        found = test_items.link_component_environments(ctx.connection, found.id, project_id=ctx.project_id,
                                                       environment_ids=[*linked, environment.id], by=ctx.actor.id,
                                                       at=utc_now())
    ctx.touch(TEST_ITEM, found.id, found.revision)
    return ContractEnvironmentOutput(item=_item_out(found), environment=ContractEnvironment(
        id=environment.id, name=environment.name, base_url=environment.base_url, created=created))


def _environment_from_contract(ctx: CapabilityContext, data: ComponentRef) -> ContractEnvironmentOutput:
    found = _component(ctx, data.test_item_id)
    if not test_items.module_base_url(found.definition):
        raise PreconditionFailed('Su contrato no declara una URL absoluta para el servidor')
    return _contract_environment(ctx, found)


def _catalog(ctx: CapabilityContext, item_id: str, change) -> ComponentOutput:
    _component(ctx, item_id)
    return _done(ctx, test_items.change_component_catalog(ctx.connection, item_id, change, project_id=ctx.project_id,
                                                          by=ctx.actor.id, at=utc_now()))


class OperationInput(ComponentRef):
    method: str = Field(..., max_length=10)
    path: str = Field(..., max_length=2000)
    summary: str = Field('', max_length=2000)


def _add_operation(ctx: CapabilityContext, data: OperationInput) -> ComponentOutput:
    return _catalog(ctx, data.test_item_id, partial(test_items.with_operation, method=data.method, path=data.path,
                                                    summary=data.summary))


class OperationChange(OperationInput):
    index: int = Field(..., ge=0)


def _change_operation(ctx: CapabilityContext, data: OperationChange) -> ComponentOutput:
    return _catalog(ctx, data.test_item_id, partial(test_items.with_operation_changed, index=data.index,
                                                    method=data.method, path=data.path, summary=data.summary))


class OperationsOut(ComponentRef):
    indices: list[int] = Field(..., min_length=1)


def _remove_operations(ctx: CapabilityContext, data: OperationsOut) -> ComponentOutput:
    return _catalog(ctx, data.test_item_id, partial(test_items.without_operations, indices=data.indices))


class View(BaseModel):
    name: str = Field(..., max_length=255)
    path: str = Field('', max_length=2000)


class ViewsInput(ComponentRef):
    views: list[View] = Field(..., min_length=1)


def _add_views(ctx: CapabilityContext, data: ViewsInput) -> ComponentOutput:
    return _catalog(ctx, data.test_item_id, partial(test_items.with_views, views=[v.model_dump() for v in data.views]))


class ViewOut(ComponentRef):
    index: int = Field(..., ge=0)


def _remove_view(ctx: CapabilityContext, data: ViewOut) -> ComponentOutput:
    return _catalog(ctx, data.test_item_id, partial(test_items.without_view, index=data.index))


# --------------------------------------------------------------------------- its views, with a real browser

CRAWL_BATCH = 5   # pages walked per call: one browser start, and progress or a stop between calls


def _frontend_environment(ctx: CapabilityContext, component: test_items.TestItem,
                          environment_id: str) -> execution.Environment:
    """One of the environments where the component runs, marked as frontend."""
    known = execution.list_environments(ctx.connection, ctx.project_id)
    linked = {e.id for e in _environments_of(component, known)}
    found = next((e for e in known if e.id == environment_id), None)
    if found is None or found.id not in linked:
        raise NotFound('El componente no corre en ese ambiente', environment_id=environment_id)
    if not execution.environment_flags(found.attributes)[1]:
        raise InvalidValue(f'El ambiente «{found.name}» no está marcado como frontend')
    if not (found.base_url or '').strip():
        raise InvalidValue(f'El ambiente «{found.name}» no tiene URL base')
    return found


class ViewCheckInput(ComponentRef):
    environment_id: str = Field(..., max_length=36)
    path: str = Field('', max_length=2000)


class ViewCheckOutput(BaseModel):
    url: str
    ok: bool
    status: int | None
    looks_missing: bool = Field(description='La página carga pero dice «no encontrado» (típico de una SPA)')
    title: str
    detail: str


def _check_view(ctx: CapabilityContext, data: ViewCheckInput) -> ViewCheckOutput:
    environment = _frontend_environment(ctx, _component(ctx, data.test_item_id), data.environment_id)
    url = execution.view_url(environment.base_url, data.path)
    return ViewCheckOutput(url=url, **execution.check_view(url))


class FoundView(BaseModel):
    path: str = Field(..., pattern=r'^/', max_length=2000)
    title: str = Field('', max_length=255)


class CrawlState(BaseModel):
    queue: list[str] = Field(description='Rutas por visitar')
    seen: list[str] = Field(description='Rutas ya encoladas o visitadas')
    found: list[FoundView] = Field(description='Las vistas que cargaron')


class DiscoverInput(ComponentRef):
    environment_id: str = Field(..., max_length=36)
    start_path: str = Field('', max_length=2000, description='Empieza ahí en vez de la raíz, p. ej. «/admin»')
    max_pages: int = Field(15, ge=1, le=200)
    state: CrawlState | None = Field(None, description='Lo que devolvió la llamada anterior; vacío para empezar')


class DiscoverOutput(BaseModel):
    state: CrawlState
    done: bool
    visited: int
    candidates: list[FoundView] = Field(description='Las vistas encontradas hasta ahora que el componente aún no '
                                                    'cataloga')


def _discover(ctx: CapabilityContext, data: DiscoverInput) -> DiscoverOutput:
    component = _component(ctx, data.test_item_id)
    environment = _frontend_environment(ctx, component, data.environment_id)
    if data.state is None:
        walk = execution.Crawl.starting(environment.base_url, data.start_path)
    else:
        if any(not p.startswith('/') for p in data.state.queue):
            raise InvalidValue('Estado de escaneo inválido: las rutas empiezan por «/»')
        walk = execution.Crawl(queue=list(data.state.queue), seen=list(data.state.seen),
                               found=[v.model_dump() for v in data.state.found])
    try:
        walk = execution.crawl_views(walk, environment.base_url, data.max_pages, CRAWL_BATCH)
    except Exception as exc:
        raise InvalidValue(f'No se pudo escanear «{environment.name}»: {exc}') from exc
    done = walk.done(data.max_pages)
    catalogued = {(v.get('path') or '').rstrip('/') for v in component.definition.get('views') or []}
    candidates = [FoundView(**v) for v in walk.found if v['path'].rstrip('/') not in catalogued]
    return DiscoverOutput(state=CrawlState(queue=walk.queue, seen=walk.seen, found=walk.found), done=done,
                          visited=len(walk.found), candidates=candidates)


class FetchInput(_Input):
    url: str = Field(..., min_length=1, max_length=2000,
                     description='El .json/.yaml, su página de Swagger UI / Redoc o un enlace de GitHub')


class FetchOutput(BaseModel):
    raw: str
    source_url: str
    tags: list[str] = Field(description='Las etiquetas que declaran sus operaciones')


def _fetch(ctx: CapabilityContext, data: FetchInput) -> FetchOutput:
    try:
        fetched = test_items.fetch_contract(data.url)
        tags = test_items.contract_tags(fetched['raw'])
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    return FetchOutput(raw=fetched['raw'], source_url=fetched['source_url'], tags=tags)


class ContractText(_Input):
    raw: str = Field(..., min_length=1, max_length=test_items.MAX_SPEC_BYTES)


class TagsOutput(BaseModel):
    tags: list[str]


def _tags(ctx: CapabilityContext, data: ContractText) -> TagsOutput:
    try:
        return TagsOutput(tags=test_items.contract_tags(data.raw))
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc


class AttachInput(ComponentRef):
    raw: str = Field(..., min_length=1, max_length=test_items.MAX_SPEC_BYTES)
    source_url: str | None = Field(None, max_length=2000)
    tags: list[str] = Field([], description='Solo las operaciones con alguna de estas etiquetas (vacío: todas)')


def _attach(ctx: CapabilityContext, data: AttachInput) -> ContractEnvironmentOutput:
    """The contract's catalog on the component and, when it declares where it is served, that environment."""
    _component(ctx, data.test_item_id)
    try:
        parsed = test_items.parse_openapi(data.raw)
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    found = test_items.change_component_catalog(
        ctx.connection, data.test_item_id,
        partial(test_items.with_contract, parsed=parsed, tags=data.tags or None, source_url=data.source_url),
        project_id=ctx.project_id, by=ctx.actor.id, at=utc_now())
    return _contract_environment(ctx, found)


class MoveInput(ComponentRef):
    project_id: str = Field(..., max_length=36, description='El proyecto al que pasa')


class MoveOutput(BaseModel):
    item: TestItemOut
    unlinked_environments: int
    unlinked_modules: int


def _move(ctx: CapabilityContext, data: MoveInput) -> MoveOutput:
    _component(ctx, data.test_item_id)
    if projects.get_project(ctx.connection, data.project_id) is None:
        raise NotFound('Proyecto inexistente', project_id=data.project_id)
    refuse_if_used(ctx, data.test_item_id, 'mover')
    found, cleared = test_items.move_component(ctx.connection, data.test_item_id, project_id=ctx.project_id,
                                               to_project_id=data.project_id, by=ctx.actor.id, at=utc_now())
    ctx.touch(TEST_ITEM, found.id, found.revision)
    return MoveOutput(item=_item_out(found), unlinked_environments=cleared['environments'],
                      unlinked_modules=cleared['modules'])


_REF = dict(requires_project=True)
_C = 'test_items.components'
class SuggestInput(_Input):
    method: str = Field(..., max_length=10)
    path: str = Field(..., max_length=4000, description='La ruta de la petición (/users/:id, /users/{{id}} o /users/7)')
    environment_id: str | None = Field(None, max_length=36)


class SuggestOutput(BaseModel):
    component_id: str | None
    name: str | None
    operation: str | None = Field(description='La operación del contrato que llama: «GET /users/{id}»')


def _suggest(ctx: CapabilityContext, data: SuggestInput) -> SuggestOutput:
    """The component a request belongs to, by the operation it calls (Q-024): never by its host."""
    components = test_items.list_items(ctx.connection, ctx.project_id, test_items.TestItemKind.COMPONENT)
    found = test_items.component_for(components, data.method, data.path, data.environment_id)
    if found is None:
        return SuggestOutput(component_id=None, name=None, operation=None)
    component, operation = found
    return SuggestOutput(component_id=component.id, name=component.name,
                         operation=f'{operation.get("method", "").upper()} {operation.get("path", "")}')


CAPABILITIES = [
    Capability('test_items.components.suggest', 'El componente de una petición por la operación de su contrato que '
               'llama (método y ruta), primero entre los que corren en su ambiente; ninguno si no es inequívoco.',
               EffectClass.READ, SuggestInput, SuggestOutput, _suggest, requires_project=True),
    Capability(f'{_C}.vocabulary', 'Los estados de un componente, los métodos HTTP de una operación, el tamaño máximo '
               'de un contrato y las etiquetas del semáforo de madurez.', EffectClass.READ, _Input, VocabularyOutput,
               _vocabulary),
    Capability(f'{_C}.list', 'Los componentes del proyecto con dónde corren, cuántas pruebas los usan y su madurez.',
               EffectClass.READ, _Input, ListOutput, _list, **_REF),
    Capability(f'{_C}.get', 'Un componente con dónde corre, las pruebas que lo usan, su madurez y las '
               'funcionalidades que dependen de él.', EffectClass.READ, ComponentRef, DetailOutput, _get, **_REF),
    Capability(f'{_C}.register', 'Registra un componente: nombre, lo que expone, dónde corre y sus módulos (el '
               'contrato, si tiene, se importa después).', EffectClass.WRITE, RegisterInput, ComponentOutput,
               _register, **_REF),
    Capability(f'{_C}.identify', 'Cambia el nombre de un componente y lo que expone.', EffectClass.WRITE,
               IdentifyInput, ComponentOutput, _identify, **_REF),
    Capability(f'{_C}.classify', 'Fija los módulos de un componente y su estado de ciclo de vida.', EffectClass.WRITE,
               ClassifyInput, ComponentOutput, _classify, **_REF),
    Capability(f'{_C}.link_environments', 'Fija en qué ambientes del proyecto corre un componente.',
               EffectClass.WRITE, EnvironmentsInput, ComponentOutput, _link, **_REF),
    Capability(f'{_C}.environment_from_contract', 'Registra (o reusa) el ambiente de la URL que declara el contrato '
               'de un componente y lo liga.', EffectClass.WRITE, ComponentRef, ContractEnvironmentOutput,
               _environment_from_contract, **_REF),
    Capability(f'{_C}.operations.add', 'Cataloga a mano un endpoint de un componente que expone backend.',
               EffectClass.WRITE, OperationInput, ComponentOutput, _add_operation, **_REF),
    Capability(f'{_C}.operations.update', 'Cambia una operación del catálogo de un componente.', EffectClass.WRITE,
               OperationChange, ComponentOutput, _change_operation, **_REF),
    Capability(f'{_C}.operations.remove', 'Quita operaciones del catálogo de un componente (las del contrato vuelven '
               'si se reimporta).', EffectClass.WRITE, OperationsOut, ComponentOutput, _remove_operations, **_REF),
    Capability(f'{_C}.views.add', 'Cataloga vistas (pantallas) de un componente que expone frontend.',
               EffectClass.WRITE, ViewsInput, ComponentOutput, _add_views, **_REF),
    Capability(f'{_C}.views.remove', 'Quita una vista del catálogo de un componente.', EffectClass.WRITE, ViewOut,
               ComponentOutput, _remove_view, **_REF),
    Capability(f'{_C}.views.check', 'Carga una vista del componente en uno de sus ambientes frontend con un navegador '
               'real y dice si está (una SPA puede responder 200 y mostrar «no encontrado»).', EffectClass.EXECUTE,
               ViewCheckInput, ViewCheckOutput, _check_view, **_REF),
    Capability(f'{_C}.views.discover', 'Busca vistas siguiendo los enlaces ya renderizados de un ambiente frontend del '
               'componente, por tandas: cada llamada recibe el estado de la anterior y dice cuáles de las encontradas '
               'no están catalogadas. No guarda nada.', EffectClass.EXECUTE, DiscoverInput, DiscoverOutput, _discover,
               **_REF),
    Capability(f'{_C}.contract.fetch', 'Descarga un contrato OpenAPI desde su enlace, su página de Swagger UI / '
               'Redoc o GitHub, sin guardar nada; dice sus etiquetas.', EffectClass.READ, FetchInput, FetchOutput,
               _fetch),
    Capability(f'{_C}.contract.tags', 'Las etiquetas que declara un contrato OpenAPI, para elegir cuáles importar.',
               EffectClass.READ, ContractText, TagsOutput, _tags),
    Capability(f'{_C}.contract.attach', 'Importa un contrato OpenAPI en un componente (todo, o solo algunas '
               'etiquetas) y liga el ambiente de su servidor.', EffectClass.WRITE, AttachInput,
               ContractEnvironmentOutput, _attach, **_REF),
    Capability(f'{_C}.move', 'Pasa un componente a otro proyecto; se desligan sus ambientes y módulos. Bloqueado si '
               'alguna prueba lo usa.', EffectClass.WRITE, MoveInput, MoveOutput, _move, **_REF),
]
