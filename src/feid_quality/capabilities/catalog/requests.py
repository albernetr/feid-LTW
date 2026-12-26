"""Sending one request from the workbench (CR-3): a draft is a try (nothing is recorded in the run history; the
workbench keeps it in the person's exploration); a saved test of the project, unchanged, is an execution of that
test and counts. Either way the answer comes with the execution, so its detail and evidence read the same."""
from __future__ import annotations

import datetime as dt
import json
import threading
import uuid
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.http.client import http_client
from feid_quality.platform.persistence.engine import short_transaction
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound, PreconditionFailed
from feid_quality.shared_kernel.model_text import clip, json_object

from ..context import CapabilityContext
from ..descriptor import Capability
from . import attachments
from .execution import ExecutionModel, execution_from_model
from .history import FailureReportPorts



class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RequestIn(_Model):
    name: str = Field('', max_length=255)
    method: str = Field('GET', max_length=16)
    url: str = Field('', max_length=4000, description='Una URL completa, o una ruta del ambiente elegido')
    scheme: str = Field('https', pattern='^https?$', description='El protocolo de un host escrito sin él')
    environment_id: str | None = Field(None, max_length=36)
    headers: dict = {}
    query: dict = {}
    body: str = Field('', description='JSON (o vacío); el texto, con body_mode text o xml')
    body_mode: str = Field('json', pattern='^(json|text|xml|form|multipart|graphql|none)$',
                           description='Tipo de cuerpo; json por omisión')
    body_form: dict = Field({}, description='Campos de un formulario (body_mode form)')
    body_parts: list = Field([], description='Partes de multipart: {name, value} o {name, attachment_id}')
    graphql: dict = Field({}, description='{query, variables (texto JSON)} con body_mode graphql')
    variables: dict = {}
    assertions: list = []
    extract: list = []
    timeout: float = Field(20, gt=0, le=600)
    follow_redirects: bool = Field(False, description='Seguir las redirecciones (cada salto queda registrado); por omisión no')
    verify_tls: bool = Field(True, description='Verificar el certificado del servidor (por omisión sí; apagarlo queda registrado)')
    path_params: dict = Field({}, description='Valor de cada segmento :nombre de la ruta (/users/:id)')
    disabled: dict = Field({}, description='Filas apagadas que se conservan sin enviarse: {headers|query|variables: {nombre: valor}}')
    descriptions: dict = Field({}, description='Para qué sirve cada header, query o variable: {headers|query|variables: {nombre: texto}}')
    auth: dict = Field({}, description='Su autenticación (AuthSpec): vacío o {type: inherit} hereda la del ambiente; '
                                       'solo nombres de secretos, nunca valores')
    chat: dict | None = None


class SendInput(_Model):
    request: RequestIn
    implementation_id: str | None = Field(None, max_length=36, description='La prueba guardada que se ejecuta (cuenta)')
    collection_id: str | None = Field(None, max_length=36, description='La colección del elemento que se envía: sus '
                                                                      'variables valen (ambiente < colección < petición)')


class SendOutput(BaseModel):
    result: dict = Field(description='{status, http_status, duration_ms, error, headers, body, size, assertions}')
    key: str = Field(description='Método + URL absoluta que identifica la petición')
    resolved_url: str | None
    project_id: str | None = Field(description='El proyecto donde queda la exploración (o ninguno)')
    counted: bool = Field(description='Si fue la ejecución de una prueba guardada (entra al historial)')
    execution: ExecutionModel


def environment_record(connection, environment_id: str | None) -> dict | None:
    found = execution.get_environment(connection, environment_id) if environment_id else None
    if found is None:
        return None
    return {**found.attributes, 'id': found.id, 'name': found.name, 'project_id': found.project_id,
            'base_url': found.base_url, 'ui_base_url': found.ui_base_url, 'variables': dict(found.variables),
            'auth': dict(found.auth)}


class _Ports:
    """What sending reads and writes outside execution: secrets, the sequences, the datasets, the token."""

    def __init__(self, ctx: CapabilityContext) -> None:
        self._ctx = ctx

    # dynamic values
    def take_sequence(self, name: str, project_id: str | None) -> str:
        """Taken for good, whatever comes of the send: nothing stays locked while the answer is awaited."""
        with short_transaction(self._ctx.connection) as connection:
            return projects.take_sequence(connection, project_id or self._ctx.project_id, name,
                                          by=self._ctx.actor.id, at=utc_now())

    def random_row(self, name: str, project_id: str | None) -> dict | None:
        project_id = project_id or self._ctx.project_id
        found = execution.find_dataset(self._ctx.connection, project_id, name) if project_id else None
        row = execution.random_dataset_row(self._ctx.connection, found)
        return row.values if row else None

    # the token
    def read_secret(self, name: str) -> str | None:
        return governance.read_secret(name)

    def write_secret(self, name: str, value: str) -> None:
        governance.store_secret(self._ctx.connection, name, value, by=self._ctx.actor.id, at=utc_now())

    def request(self, method, url, *, headers, body, timeout):
        return execution.token_request(method, url, headers=headers, body=body, timeout=timeout)

    def run_command(self, command, *, timeout):
        return execution.token_command(command, timeout=timeout)

    def refresh(self, environment: dict, values: dict) -> str:
        """Obtains the environment's token and keeps what is known of it; the token itself goes to its secret."""
        auth = environment.get('auth') or {}
        values = {**self._builtin(), **(environment.get('variables') or {}), **values}
        wanted = auth.get('refresh') or {}
        values.update(execution.dynamic_values([wanted.get(k) for k in ('url', 'headers', 'body')], values,
                                               lambda name: self._dynamic(name, environment.get('project_id'))))
        refreshed = execution.refresh_token(auth, values, self, _now())
        if environment.get('id') and execution.get_environment(self._ctx.connection, environment['id']) is not None:
            execution.update_environment(self._ctx.connection, environment['id'], by=self._ctx.actor.id, at=utc_now(),
                                         auth=refreshed.auth)
        environment['auth'] = refreshed.auth
        return refreshed.token

    @staticmethod
    def _builtin() -> dict:
        return execution.builtin_values(_now(), lambda: str(uuid.uuid4()))

    def _dynamic(self, name: str, project_id: str | None):
        return execution.resolve_dynamic(name, project_id, self)

    def http(self, cookies: bool = False) -> execution.HttpPorts:
        """`cookies`: a send of the bench, that keeps its person's cookies between one and the next (WB-14)."""
        return execution.HttpPorts(
            transport=execution.HttpxTransport(lambda **kwargs: http_client(**kwargs)),
            resolve_secret=governance.read_secret,
            builtin_variables=self._builtin, resolve_dynamic=self._dynamic,
            needs_refresh=lambda environment: execution.token_needs_refresh(environment.get('auth') or {},
                                                                           governance.read_secret, _now()),
            refresh=self.refresh, oauth2_token=OAUTH2.token, attachment=attachments.resolver(self._ctx.connection),
            max_request_bytes=int(attachments.limits(self._ctx.connection).request_mb * materialization.MB),
            cookies=COOKIES.of(self._ctx.actor.id) if cookies else None)


OAUTH2 = execution.OAuth2Tokens(execution.token_post_form)   # this process's tokens, only in memory


class _CookieJars:
    """The bench's cookies (WB-14): by person and by environment (or origin), only in memory — like the OAuth 2.0
    tokens, they last while the application is open and never reach the database or the disk."""

    def __init__(self) -> None:
        self._jars: dict[tuple[str, str], list[dict]] = {}
        self._lock = threading.Lock()

    def of(self, actor_id: str) -> '_PersonJars':
        return _PersonJars(self, actor_id)

    def get(self, actor_id: str, key: str) -> list[dict]:
        with self._lock:
            return [dict(c) for c in self._jars.get((actor_id, key), [])]

    def put(self, actor_id: str, key: str, cookies: list[dict]) -> None:
        with self._lock:
            if cookies:
                self._jars[(actor_id, key)] = [dict(c) for c in cookies]
            else:
                self._jars.pop((actor_id, key), None)


class _PersonJars:
    def __init__(self, jars: _CookieJars, actor_id: str) -> None:
        self._jars, self._actor = jars, actor_id

    def get(self, key: str) -> list[dict]:
        return self._jars.get(self._actor, key)

    def put(self, key: str, cookies: list[dict]) -> None:
        self._jars.put(self._actor, key, cookies)


COOKIES = _CookieJars()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _history_project(connection, environment: dict | None, active_id: str | None) -> str | None:
    project_id = (environment or {}).get('project_id') or active_id
    return project_id if project_id and projects.get_project(connection, project_id) else None


UI_SETTINGS = ('timeout_ms', 'record_video', 'record_step_screenshots')


def ui_ports() -> execution.UiPorts:
    return execution.UiPorts(
        driver_for=lambda mode: execution.ui_driver(mode, lambda environment_id: execution.ui_session(
            governance.read_secret, environment_id)),
        resolve_secret=governance.read_secret, validate_steps=materialization.ui_steps_problems)


def run_once(ctx: CapabilityContext, kind: str, spec: dict, environment: dict, snapshot: dict, *,
             saved: materialization.TestImplementation | None = None, project_id: str | None = None,
             executed_by: str | None = None, variables: dict | None = None, context: dict | None = None,
             enrich: list | None = None, meta: dict | None = None,
             unchecked_passes: bool = False, collection_variables: dict | None = None,
             cookies: bool = False) -> tuple[dict, ExecutionModel]:
    """One run of a request (`kind` api: `spec` is its technical part) or of a browser test (ui: `spec` holds its
    steps and settings) against an environment, by its engine. Answers the run as the engines describe it (secrets
    scrubbed) and as an execution; recording it is the caller's decision. `saved`: the test of the project it is
    an execution of. `variables`/`context`/`enrich`/`meta`: what a flow adds to a step. `unchecked_passes`: an
    answer without any rule to check passes (a conversation turn) instead of failing for lack of evidence."""
    item = {'id': str(uuid.uuid4()), 'case_id': saved.id if saved else None, 'case_name': snapshot.get('name', ''),
            'type': kind, 'started_at': utc_now().isoformat(), 'environment_id': environment['id'],
            'project_id': project_id, 'case_snapshot': snapshot, 'executed_by': executed_by, **(meta or {})}
    if kind == 'ui':
        item['steps'] = []
        settings = {key: spec[key] for key in UI_SETTINGS if key in spec}
        outcome = execution.run_ui(item['id'], spec.get('steps', []), environment, settings, ui_ports(),
                                   variables=variables)
    else:
        outcome = execution.run_http(spec, environment, _Ports(ctx).http(cookies), variables=variables, context=context,
                                     enrich=enrich, project_id=project_id, collection_variables=collection_variables)
    item.update(outcome.fields)
    if unchecked_passes and item.get('status') == 'failed' and not item.get('assertions'):
        item['status'] = 'passed'
    item = execution.scrub(item, outcome.secrets_used)
    item['finished_at'] = utc_now().isoformat()
    execution.log_event('run.finished', run_id=item['id'], case=item['case_name'], status=item['status'], type=kind,
                        persisted=saved is not None)
    payload = execution.execution_payload(
        item, implementation_version=saved.version if saved else None,
        specification_id=saved.specification_id if saved else None,
        specification_version=saved.specification_version if saved else None)
    return item, ExecutionModel(**payload)


def run_saved(ctx: CapabilityContext, saved: materialization.TestImplementation, environment: dict,
              trigger: execution.RunTrigger) -> execution.TestExecution:
    """One execution of a saved test, on its own, that enters the history and counts."""
    case = materialization.case_of(materialization.implementation_data(saved))
    _, model = run_once(ctx, 'ui' if case.get('type') == 'ui' else 'api', case, environment, case, saved=saved,
                        project_id=saved.project_id, executed_by=ctx.actor.id)
    found = execution_from_model(ctx, model)
    return execution.record_execution(ctx.connection, found, execution.standalone_run(found, trigger))


def _collection_variables(ctx: CapabilityContext, collection_id: str | None) -> dict:
    """The variables of a collection the person sees (between the environment's and the request's own)."""
    if not collection_id:
        return {}
    found = exploration.get_collection(ctx.connection, collection_id, ctx.actor.id, ctx.project_id)
    return dict((found.attributes or {}).get('variables') or {})


def _send(ctx: CapabilityContext, data: SendInput) -> SendOutput:
    request = data.request.model_dump()
    chosen = environment_record(ctx.connection, request['environment_id'])
    environment, path = execution.resolve_target(request['url'], request['scheme'], chosen)
    technical = execution.technical_of(request, path)
    key = execution.request_key(technical['method'], environment, technical['path'])   # always the draft's
    snapshot = {'name': request['name'] or f'{technical["method"]} {technical["path"]}', 'type': 'api', **technical}
    saved = None
    if data.implementation_id:
        saved = materialization.get_implementation(ctx.connection, data.implementation_id)
        if saved is None or saved.project_id != ctx.project_id or materialization.is_own(saved) or not saved.steps:
            raise NotFound('La prueba guardada ya no existe en el proyecto', implementation_id=data.implementation_id)
        if chosen is None:          # the environment chosen is where it runs; none: its own
            environment = environment_record(ctx.connection, saved.environment_id) or environment
        elif chosen.get('project_id') != saved.project_id:
            raise InvalidValue('Una ejecución que cuenta corre en un ambiente del proyecto de la prueba')
        snapshot = materialization.case_of(materialization.implementation_data(saved))
        technical = saved.steps[0].technical
    project_id = snapshot.get('project_id') or (saved.project_id if saved else None)
    shared = _collection_variables(ctx, data.collection_id) if saved is None else {}
    item, model = run_once(ctx, 'api', technical, environment, snapshot, saved=saved, project_id=project_id,
                           executed_by=ctx.actor.id if saved else None, collection_variables=shared, cookies=True)
    if saved is not None:   # an execution of the saved test: it enters the run history and counts
        found = execution_from_model(ctx, model)
        execution.record_execution(ctx.connection, found, execution.standalone_run(found, execution.RunTrigger.MANUAL))
    return SendOutput(result=execution.result_of(item, exploration.MAX_BODY_STORED),
                      key=key,
                      resolved_url=(item.get('request') or {}).get('url'),
                      project_id=_history_project(ctx.connection, chosen, ctx.project_id), counted=saved is not None,
                      execution=model)


class PlaceholdersInput(_Model):
    request: RequestIn
    collection_id: str | None = Field(None, max_length=36, description='La colección del elemento: sus variables valen')


class PlaceholdersOutput(BaseModel):
    names: list[str] = Field([], description='Las {{variables}} que usa y alguien tiene que dar, en orden (sin secretos, '
                                             'referencias a pasos ni las que se calculan solas)')
    defined: list[str] = Field([], description='{{variables}} usadas que tienen valor (en la petición o en su ambiente)')
    automatic: list[str] = Field([], description='Las que se calculan solas en cada envío')
    missing: list[str] = Field([], description='Las que no tienen valor')
    path_parameters: list[str] = Field([], description='Los segmentos :nombre de la ruta, en orden')
    problem: str | None = Field(None, description='Por qué todavía no se puede decir (una petición incompleta)')


def _placeholders(ctx: CapabilityContext, data: PlaceholdersInput) -> PlaceholdersOutput:
    request = data.request.model_dump()
    try:
        environment, path = execution.resolve_target(request['url'], request['scheme'],
                                                     environment_record(ctx.connection, request['environment_id']))
        technical = execution.technical_of(request, path)
    except InvalidValue as exc:   # an incomplete draft: nothing to say yet
        return PlaceholdersOutput(problem=str(exc))
    ports, owner = _Ports(ctx), environment.get('project_id')
    found = execution.placeholders(technical, environment,
                                   lambda name: execution.resolve_dynamic(name, owner, ports) is not None,
                                   _collection_variables(ctx, data.collection_id))
    return PlaceholdersOutput(names=sorted(found['defined'] + found['missing']),
                              path_parameters=execution.path_parameters(technical['path']), **found)


# --------------------------------------------------------------------------- running a browser test

class BrowserTestIn(_Model):
    name: str = Field('', max_length=255)
    steps: list[dict] = []
    environment_id: str = Field(..., max_length=36, description='Donde corre la prueba')
    timeout_ms: int | None = Field(None, gt=0, le=600_000)
    record_video: bool | None = None
    record_step_screenshots: bool | None = None


class RunUiInput(_Model):
    test: BrowserTestIn
    implementation_id: str | None = Field(None, max_length=36, description='La prueba guardada que se ejecuta (cuenta)')


class RunUiOutput(BaseModel):
    result: dict = Field(description='{status, error, duration_ms, steps: [{index, action, passed}]}')
    project_id: str | None = Field(description='El proyecto donde queda la exploración (o ninguno)')
    counted: bool
    execution: ExecutionModel


def _run_ui(ctx: CapabilityContext, data: RunUiInput) -> RunUiOutput:
    """A browser test once: a draft is a try; a saved test, unchanged, counts. Its browser and evidence are those
    of its environment's session mode."""
    test = data.test
    environment = environment_record(ctx.connection, test.environment_id)
    if environment is None:
        raise NotFound('Elige el ambiente donde se ejecuta la prueba', environment_id=test.environment_id)
    problems = materialization.ui_steps_problems(test.steps)
    saved = None
    if data.implementation_id:
        saved = materialization.get_implementation(ctx.connection, data.implementation_id)
        if saved is None or saved.project_id != ctx.project_id or materialization.is_own(saved):
            raise NotFound('La prueba guardada ya no existe en el proyecto', implementation_id=data.implementation_id)
        if environment.get('project_id') != saved.project_id:
            raise InvalidValue('Una ejecución que cuenta corre en un ambiente del proyecto de la prueba')
        case = materialization.case_of(materialization.implementation_data(saved))
    else:
        if problems:
            raise InvalidValue('\n'.join(problems))
        case = {'id': None, 'project_id': environment.get('project_id') or ctx.project_id, 'type': 'ui',
                'name': test.name, 'steps': list(test.steps),
                **{k: getattr(test, k) for k in UI_SETTINGS if getattr(test, k) is not None}}
    item, model = run_once(ctx, 'ui', case, environment, case, saved=saved, project_id=case.get('project_id'),
                           executed_by=ctx.actor.id)
    if saved is not None:
        found = execution_from_model(ctx, model)
        execution.record_execution(ctx.connection, found, execution.standalone_run(found, execution.RunTrigger.MANUAL))
    try:
        duration = round((dt.datetime.fromisoformat(item['finished_at'])
                          - dt.datetime.fromisoformat(item['started_at'])).total_seconds() * 1000)
    except (KeyError, TypeError, ValueError):
        duration = None
    result = {'status': item.get('status'), 'error': item.get('error'), 'duration_ms': duration,
              'steps': [{k: s.get(k) for k in ('index', 'action', 'passed')} for s in item.get('steps') or []]}
    return RunUiOutput(result=result, project_id=_history_project(ctx.connection, environment, ctx.project_id),
                       counted=saved is not None, execution=model)


# --------------------------------------------------------------------------- the response tools

class RequestRef(_Model):
    request: RequestIn


def _target(ctx: CapabilityContext, request: RequestIn) -> tuple[dict, dict]:
    data = request.model_dump()
    environment, path = execution.resolve_target(data['url'], data['scheme'], environment_record(ctx.connection, data['environment_id']))
    return environment, execution.technical_of(data, path)


class CodeInput(RequestRef):
    language: str = Field('curl', pattern='^(curl|python|javascript|csharp|java|powershell|go)$')
    collection_id: str | None = Field(None, max_length=36, description='La colección del elemento: sus variables valen')


class CodeOutput(BaseModel):
    code: str
    language: str
    label: str
    highlight: str = Field(description='El lenguaje para resaltar el código')
    languages: dict = Field(description='Los lenguajes que se generan: clave → nombre')


def _code(ctx: CapabilityContext, data: CodeInput) -> CodeOutput:
    """The request as code, as the bench would send it: its variables known, its authentication, no secret value
    (each one is read from an environment variable)."""
    environment, technical = _target(ctx, data.request)
    auth, _ = execution.effective_auth(technical, environment)
    values = {**(environment.get('variables') or {}), **_collection_variables(ctx, data.collection_id),
              **(technical.get('variables') or {})}
    code = execution.request_code(technical, environment['base_url'], auth, values, data.language)
    return CodeOutput(code=code, language=data.language, label=execution.CODE_LANGUAGES[data.language],
                      highlight=execution.CODE_HIGHLIGHT[data.language], languages=execution.CODE_LANGUAGES)


class CookieScope(_Model):
    environment_id: str | None = Field(None, max_length=36, description='El ambiente; vacío: el origen de `url`')
    url: str = Field('', max_length=4000, description='Una URL completa, cuando no hay ambiente')


class CookieModel(_Model):
    name: str = Field(..., min_length=1, max_length=255)
    value: str = Field('', max_length=8000)
    domain: str = Field('', max_length=255, description='Vacío: el host del ambiente o de la URL')
    path: str = Field('/', max_length=1000)
    expires: int | None = None
    secure: bool = False


class CookiesOutput(BaseModel):
    key: str
    label: str = Field(description='De quién son: el ambiente o el origen')
    host: str
    cookies: list[dict]


class CookiesInput(CookieScope):
    cookies: list[CookieModel] = Field(description='Todas las cookies de ese ambiente u origen; [] las borra')


def _cookie_scope(ctx: CapabilityContext, data: CookieScope) -> tuple[str, str, str]:
    """(key, label, host) of the jar."""
    if data.environment_id:
        environment = environment_record(ctx.connection, data.environment_id)
        if environment is None:
            raise NotFound('Ambiente inexistente', environment_id=data.environment_id)
        return execution.cookie_key(environment), f'Ambiente «{environment["name"]}»', \
            urlsplit(environment['base_url']).hostname or ''
    if not data.url.startswith(('http://', 'https://')):
        raise InvalidValue('Elige un ambiente o escribe una URL completa')
    parts = urlsplit(data.url)
    origin = f'{parts.scheme}://{parts.netloc}'
    return execution.cookie_key({'base_url': origin}), origin, parts.hostname or ''


def _cookies(ctx: CapabilityContext, data: CookieScope) -> CookiesOutput:
    key, label, host = _cookie_scope(ctx, data)
    return CookiesOutput(key=key, label=label, host=host, cookies=COOKIES.get(ctx.actor.id, key))


def _put_cookies(ctx: CapabilityContext, data: CookiesInput) -> CookiesOutput:
    key, label, host = _cookie_scope(ctx, data)
    names = [c.name for c in data.cookies]
    if len(set(names)) != len(names):
        raise InvalidValue('Hay dos cookies con el mismo nombre')
    COOKIES.put(ctx.actor.id, key, [{**c.model_dump(), 'domain': c.domain.strip() or host} for c in data.cookies])
    return CookiesOutput(key=key, label=label, host=host, cookies=COOKIES.get(ctx.actor.id, key))


class ConnectivityOutput(BaseModel):
    url: str
    ok: bool
    steps: list[dict] = Field(description='[{name, ok, ms, detail}]: DNS, TCP, TLS, HTTP')


def _connectivity(ctx: CapabilityContext, data: RequestRef) -> ConnectivityOutput:
    environment, technical = _target(ctx, data.request)
    return ConnectivityOutput(**execution.check_connectivity(environment['base_url'].rstrip('/') + technical['path']))


class QueryInput(_Model):
    body: str = Field('', description='El cuerpo de la respuesta (JSON)')
    path: str = Field(..., max_length=500, description='Ruta JSON, p. ej. $.items[0].name o $.items[*].id')


class QueryOutput(BaseModel):
    found: bool = Field(description='Si la ruta existe en el cuerpo')
    value: object = Field(None, description='Lo que hay en la ruta (una lista si la ruta tiene [*])')
    problem: str | None = Field(None, description='Por qué no se encontró: el cuerpo no es JSON o la ruta no existe')


def _query(ctx: CapabilityContext, data: QueryInput) -> QueryOutput:
    """The part of an answer at a JSON path: the workbench's filter of the response (the same paths as the rules)."""
    try:
        parsed = json.loads(data.body)
    except (TypeError, ValueError):
        return QueryOutput(found=False, problem='La respuesta no es JSON')
    try:
        return QueryOutput(found=True, value=execution.extract_path(parsed, data.path))
    except execution.PathError:
        return QueryOutput(found=False, problem=f'No hay nada en {data.path}')


class InspectInput(_Model):
    body: str = Field('', description='El cuerpo de la respuesta')
    rules: list[dict] = Field([], description='Las reglas evaluadas, para describirlas')
    previous_body: str | None = Field(None, description='Una respuesta anterior de la misma petición, para el diff')


class InspectOutput(BaseModel):
    paths: list = Field(description='[[ruta, vista previa]] de lo que trae el JSON')
    volatile: list[str] = Field(description='Rutas cuyo valor suele cambiar entre llamadas (fechas, ids, tokens)')
    descriptions: list[str] = Field(description='Una frase por regla, en el orden recibido')
    differences: list[str] | None = Field(description='Con respuesta anterior: qué cambió; sin ella, None')


def _inspect(ctx: CapabilityContext, data: InspectInput) -> InspectOutput:
    """What the workbench shows about an answer, worked out once when it arrives."""
    try:
        parsed = json.loads(data.body)
    except (TypeError, ValueError):
        parsed, is_json = None, False
    else:
        is_json = True
    ports = FailureReportPorts(ctx.connection)
    return InspectOutput(
        paths=materialization.json_paths(parsed) if is_json else [],
        volatile=materialization.suggest_volatile_paths(parsed) if is_json else [],
        descriptions=[execution.describe_rule(rule, ports) for rule in data.rules],
        differences=None if data.previous_body is None else execution.body_differences(data.previous_body, data.body))


class SnapshotInput(_Model):
    http_status: int
    body: str = ''
    mode: str = Field('exact', pattern='^(exact|structure|status)$')
    ignore: list[str] = []


class SnapshotOutput(BaseModel):
    assertions: list[dict]


def _snapshot(ctx: CapabilityContext, data: SnapshotInput) -> SnapshotOutput:
    """The checks that a request answers as it did now: its code, and its body exactly, its structure or nothing."""
    try:
        return SnapshotOutput(assertions=materialization.snapshot_assertions(data.http_status, data.body, data.mode,
                                                                              data.ignore))
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc


class ProposeRulesInput(_Model):
    method: str = Field('GET', max_length=16)
    path: str = Field('', max_length=4000, description='La ruta o URL de la petición, como la ve quien la prueba')
    request_body: str = Field('', max_length=200_000, description='Lo que se envió, si algo')
    answer: dict = Field(..., description='{http_status, duration_ms, headers, body} de la respuesta observada')
    existing: list[dict] = Field([], max_length=100, description='Las reglas que la petición ya tiene')
    volatile: list[str] = Field([], max_length=100, description='Rutas JSON cuyo valor cambia entre llamadas')
    documentation: str = Field('', max_length=20000, description='Lo que se escribió de la prueba')
    send: bool = Field(False, description='false: solo lo que se enviaría (para mostrarlo antes); true: preguntarle')


class RuleProposal(BaseModel):
    rule: dict
    reason: str
    holds: bool = Field(description='Si la regla se cumple en la respuesta de la que se partió')
    actual: object = Field(None, description='Lo que se encontró, cuando la regla no se cumple')
    description: str = Field(description='La regla dicha en palabras')


class ProposeRulesOutput(BaseModel):
    system: str
    user: str = Field(description='Lo que sale de esta máquina, con los secretos ya quitados')
    proposals: list[RuleProposal] | None = Field(description='Las que se cumplen primero; None si no se le preguntó')
    dropped: list[str] = Field([], description='Lo que el modelo escribió y no es una regla válida (o ya estaba)')


def _propose_rules(ctx: CapabilityContext, data: ProposeRulesInput) -> ProposeRulesOutput:
    """Checks the AI model suggests for a request, from the answer it got. Each one is validated like a rule typed by
    hand and tried against that same answer; a person picks which to add. Nothing is changed here."""
    answer = data.answer
    sensitive = {name.lower() for name in execution.SENSITIVE_HEADERS}
    shown = {'http_status': answer.get('http_status'), 'duration_ms': answer.get('duration_ms'),
             'body': answer.get('body') or '',
             'headers': {k: v for k, v in (answer.get('headers') or {}).items() if str(k).lower() not in sensitive}}
    system, user = materialization.rule_proposal_messages(
        {'method': data.method, 'path': data.path, 'body': data.request_body}, shown, data.existing, data.volatile,
        data.documentation)
    user = governance.redact_secrets(ctx.connection, user)
    if not data.send:
        return ProposeRulesOutput(system=system, user=user, proposals=None)
    proposals, dropped = [], []
    for _ in range(2):                                    # the second round repairs an answer that is not a rule list
        try:
            raw = governance.ask_model(ctx.connection, system, user)
        except governance.ModelUnavailable as exc:
            raise PreconditionFailed(str(exc)) from exc
        try:
            proposals, dropped = materialization.read_rule_proposals(json_object(raw), data.existing)
            break
        except ValueError as exc:
            problem = str(exc)
            user = clip(user.split('\n\nTu respuesta anterior')[0] + '\n\nTu respuesta anterior no servía '
                        f'({problem}); devuelve solo el objeto JSON {{"rules": [...]}}.')
    else:
        raise PreconditionFailed(f'El modelo no devolvió reglas que se puedan leer: {problem}')
    checked = execution.check_rules(int(answer.get('http_status') or 0), shown['headers'], shown['body'],
                                    float(answer.get('duration_ms') or 0), [p['rule'] for p in proposals])
    ports = FailureReportPorts(ctx.connection)
    found = [RuleProposal(rule=p['rule'], reason=p['reason'], holds=c['passed'],
                          actual=None if c['passed'] else c['actual'],
                          description=execution.describe_rule(p['rule'], ports))
             for p, c in zip(proposals, checked)]
    return ProposeRulesOutput(system=system, user=user, proposals=sorted(found, key=lambda p: not p.holds),
                              dropped=dropped)


class AnswerBriefInput(_Model):
    request: RequestIn
    answer: dict = Field(..., description='{http_status, duration_ms, headers, body, assertions, error} de la respuesta')


class AnswerBriefOutput(BaseModel):
    failure: dict = Field(description='ltw.failure/1 de una respuesta del historial (kind exploration)')


def _answer_brief(ctx: CapabilityContext, data: AnswerBriefInput) -> AnswerBriefOutput:
    """Why an answer kept in the person's history failed, for a defect: there is no execution behind it."""
    request = data.request.model_dump()
    try:
        environment, technical = _target(ctx, data.request)
        sent = {'method': technical['method'], 'url': environment['base_url'].rstrip('/') + technical['path'],
                'headers': technical['headers'], 'query': technical['query'], 'body': technical['body']}
    except InvalidValue:
        sent = {'method': request['method'], 'url': request['url']}
    return AnswerBriefOutput(failure=execution.answer_brief(request['name'], sent, data.answer, request['assertions'],
                                                            FailureReportPorts(ctx.connection), utc_now().isoformat()))


# --------------------------------------------------------------------------- a conversation turn

class TurnInput(_Model):
    request: RequestIn = Field(description='La conversación: su petición base, con el mapeo del chat en `chat`')
    message: str = Field(..., min_length=1, max_length=20000)
    thread_id: str = Field('', max_length=1000, description='El hilo que trae la conversación (vacío: la primera)')


class TurnOutput(BaseModel):
    run: dict = Field(description='El turno como lo describen los motores (request, response, status…)')
    execution: ExecutionModel = Field(description='El turno como ejecución, para su detalle (no se guarda)')
    sent_body: object = Field(description='El body que viajó, con sus {{variables}} resueltas')
    reply: str | None
    thread_id: str | None = Field(description='El hilo que devolvió el bot; None si no vino')
    thread_warning: str | None
    options: list[str]
    problem: str | None = Field(description='Por qué no hubo respuesta del bot (sin conexión, o no es JSON)')


def _turn(ctx: CapabilityContext, data: TurnInput) -> TurnOutput:
    """A live turn is exploration: nothing enters the run history. A turn without rules that got an answer passes."""
    chat = data.request.chat or {}
    if not chat:
        raise InvalidValue('Completa el mapeo del chat en «Parámetros» (panel derecho) y guárdalo antes de conversar')
    environment, technical = _target(ctx, data.request)
    technical['body'] = execution.conversation_body(technical['body'], chat, data.message, data.thread_id)
    technical.pop('chat', None)
    snapshot = {'name': data.request.name or f'{technical["method"]} {technical["path"]}', 'type': 'api', **technical}
    item, model = run_once(ctx, 'api', technical, environment, snapshot,
                           project_id=_history_project(ctx.connection, environment, ctx.project_id),
                           meta={'case_name': f'Chat: {data.message[:60]}'}, unchecked_passes=True)
    sent = (item.get('request') or {}).get('body', technical['body'])
    if item['status'] == 'error':
        return TurnOutput(run=item, execution=model, sent_body=sent, reply=None, thread_id=None, thread_warning=None,
                          options=[], problem=item.get('error') or 'Error de conexión')
    answer = execution.conversation_answer((item.get('response') or {}).get('body', ''), chat, item.get('http_status'))
    return TurnOutput(run=item, execution=model, sent_body=sent, **answer)


class SaveTurnInput(_Model):
    request: RequestIn = Field(description='La conversación (su petición base y el mapeo del chat)')
    message: str = Field(..., min_length=1, max_length=20000)
    http_status: int = Field(200, description='El código que obtuvo ese turno (lo que su prueba comprueba)')
    turn_number: int = Field(..., ge=1)
    workflow_id: str | None = Field(None, max_length=36, description='El flujo de esta conversación, si ya tiene uno')
    workflow_title: str = Field('Conversación de prueba', max_length=250)


class SaveTurnOutput(BaseModel):
    implementation_id: str
    workflow_id: str
    workflow_title: str


def _save_turn(ctx: CapabilityContext, data: SaveTurnInput) -> SaveTurnOutput:
    """A turn becomes a test of the project and a step of the conversation's flow, its thread carried from the
    step before; the flow is made with the first turn saved."""
    from . import materialization as implementations
    from . import workflows
    chat = data.request.chat or {}
    if not chat:
        raise InvalidValue('Completa el mapeo del chat en «Parámetros» antes de guardar un turno')
    environment, technical = _target(ctx, data.request)
    technical.pop('chat', None)
    technical['body'] = execution.saved_turn_body(technical['body'], chat, data.message)
    technical['assertions'] = execution.saved_turn_checks(chat, data.http_status)
    environment_id = project_environment(ctx, environment)
    test = implementations._create(ctx, implementations.CreateInput(
        title=f'Turno {data.turn_number}: {data.message[:40]}', steps=[{'kind': 'HTTP', 'technical': technical}],
        environment_id=environment_id)).implementation
    current = materialization.get_workflow(ctx.connection, data.workflow_id) if data.workflow_id else None
    if current is not None and current.project_id != ctx.project_id:
        current = None
    steps = [{'id': s.id, 'alias': s.alias, 'implementation_id': s.implementation_id, 'environment_id': s.environment_id,
              'enrich': list(s.enrich)} for s in sorted(current.steps, key=lambda s: s.position)] if current else []
    steps.append({'alias': f'turno{data.turn_number}', 'implementation_id': test.id,
                  'enrich': execution.thread_from(steps[-1]['alias'], chat) if steps else []})
    values = {'title': data.workflow_title.strip() or 'Conversación de prueba', 'environment_id': environment_id,
              'steps': steps, 'attributes': {**(current.attributes if current else {}), 'chat': chat}}
    if current is None:
        flow = workflows._create(ctx, workflows.CreateInput(**values)).workflow
    else:
        flow = workflows._update(ctx, workflows.UpdateInput(workflow_id=current.id, **values)).workflow
    return SaveTurnOutput(implementation_id=test.id, workflow_id=flow.id, workflow_title=flow.title)


class MessagesInput(_Model):
    workflow_id: str = Field(..., max_length=36)
    chat: dict | None = Field(None, description='El mapeo a usar si el flujo no guardó el suyo')


class MessagesOutput(BaseModel):
    messages: list[str] = Field(description='El mensaje de cada paso, en orden')
    chat: dict | None = Field(description='El mapeo con que se leyeron')


def _messages(ctx: CapabilityContext, data: MessagesInput) -> MessagesOutput:
    """The messages of a flow saved from a conversation, to send them again: read with the flow's own mapping (the
    one given, for flows saved before it was kept)."""
    flow = materialization.get_workflow(ctx.connection, data.workflow_id)
    if flow is None or flow.project_id != ctx.project_id:
        raise NotFound('El flujo ya no existe', workflow_id=data.workflow_id)
    chat = flow.attributes.get('chat') or data.chat or {}
    path = chat.get('message_path')
    messages = []
    for step in sorted(flow.steps, key=lambda s: s.position) if path else []:
        test = materialization.get_implementation(ctx.connection, step.implementation_id)
        body = (test.steps[0].technical.get('body') if test and test.steps else None) or {}
        try:
            value = execution.extract_path(body, path)
        except execution.PathError:
            continue
        if isinstance(value, str) and value:
            messages.append(value)
    return MessagesOutput(messages=messages, chat=chat or None)


# --------------------------------------------------------------------------- the AI model on a conversation

class Turn(BaseModel):
    model_config = ConfigDict(extra='allow')
    who: str
    text: str = ''
    options: list[str] = []


class JudgeInput(_Model):
    messages: list[Turn]
    criterion: str = Field('', max_length=20000, description='Contra qué evaluarla (vacío: se infiere)')
    mode: str = Field('final', pattern='^(final|ongoing)$', description='final: de punta a punta; ongoing: hasta aquí')


class JudgeOutput(BaseModel):
    passed: bool
    reasoning: str


class SuggestInput(_Model):
    messages: list[Turn]
    instruction: str = Field('', max_length=20000)
    data_goals: list[str] = []


class SuggestOutput(BaseModel):
    text: str
    option: str | None
    done: bool
    collected: dict


class AssistantInput(_Model):
    conversation: list[Turn] = Field(description='La conversación con el bot')
    assistant: list[dict] = Field([], description='La charla con el asistente hasta ahora ({who, text})')
    text: str = Field(..., min_length=1, max_length=20000)
    ai_run_active: bool = False


class AssistantOutput(BaseModel):
    reply: str
    action: str = Field(description='chat | note | continue')
    autopilot: bool
    instruction: str


def _ask(ctx: CapabilityContext, messages: tuple[str, str], read):
    """One round trip to the connected model, the secrets kept out; refused when it cannot be used or its answer
    is not what was asked (never an invented answer)."""
    system, user = messages
    try:
        return read(governance.ask_model(ctx.connection, system, governance.redact_secrets(ctx.connection, user)))
    except (governance.ModelUnavailable, execution.UnusableVerdict) as exc:
        raise PreconditionFailed(str(exc)) from exc


def _turns(turns: list[Turn]) -> list[dict]:
    return [t.model_dump() for t in turns]


def _judge(ctx: CapabilityContext, data: JudgeInput) -> JudgeOutput:
    try:
        messages = execution.conversation_verdict_messages(_turns(data.messages), data.criterion, data.mode)
    except execution.UnusableVerdict as exc:
        raise PreconditionFailed(str(exc)) from exc
    answer = _ask(ctx, messages, execution.read_conversation_verdict)
    return JudgeOutput(passed=answer['pass'], reasoning=answer['reasoning'])


def _suggest(ctx: CapabilityContext, data: SuggestInput) -> SuggestOutput:
    messages = execution.turn_messages(_turns(data.messages), data.instruction, data.data_goals)
    return SuggestOutput(**_ask(ctx, messages, execution.read_turn))


def _assistant(ctx: CapabilityContext, data: AssistantInput) -> AssistantOutput:
    messages = execution.assistant_messages(_turns(data.conversation), data.assistant, data.text, data.ai_run_active)
    return AssistantOutput(**_ask(ctx, messages, execution.read_assistant))


# --------------------------------------------------------------------------- what the bench saves

CHAT_MAPPING = ('message_path', 'thread_request_path', 'thread_response_path', 'reply_path')


class ConversationIn(_Model):
    hu_text: str | None = None
    feature_id: str | None = Field(None, max_length=36)
    context_data: object = None


class UiTestIn(BrowserTestIn):
    environment_id: str | None = Field(None, max_length=36, description='Dónde corre por defecto (opcional)')


class PartsInput(_Model):
    kind: str = Field(..., pattern='^(api|ui|chat)$')
    request: RequestIn | None = Field(None, description='Una petición o una conversación')
    test: UiTestIn | None = Field(None, description='Una prueba de navegador (su ambiente es opcional)')
    conversation: ConversationIn | None = Field(None, description='Lo que una conversación guarda además')


class PartsOutput(BaseModel):
    title: str
    steps: list[dict]
    environment_id: str | None
    settings: dict = {}
    attributes: dict = {}


def project_environment(ctx: CapabilityContext, environment: dict) -> str:
    """Where a saved request runs: its environment when it is of the project; else the project's one with the same
    base URL, made (a copy of it, or a new one for that origin) when there is none."""
    if environment.get('id') != execution.TRANSIENT_ID and environment.get('project_id') == ctx.project_id:
        return environment['id']
    base = environment['base_url'].rstrip('/')
    for found in execution.list_environments(ctx.connection, ctx.project_id):
        if found.base_url.rstrip('/') == base:
            return found.id
    if environment.get('id') == execution.TRANSIENT_ID:
        values = {'name': urlsplit(base).netloc, 'base_url': base, 'auth': {'type': 'none'}, 'variables': {}}
    else:
        values = {'name': environment['name'], 'base_url': environment['base_url'],
                  'ui_base_url': environment.get('ui_base_url') or '', 'variables': dict(environment.get('variables') or {}),
                  'auth': dict(environment.get('auth') or {}),
                  'attributes': {k: v for k, v in environment.items()
                                 if k not in ('id', 'name', 'project_id', 'base_url', 'ui_base_url', 'variables', 'auth')}}
    return execution.create_environment(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                        **values).id


def _parts(ctx: CapabilityContext, data: PartsInput) -> PartsOutput:
    """A bench tab as what `materialization.implementations.create/update` take. Nothing is saved but, when it has
    none, the project's environment for the request's address."""
    if data.kind == 'ui':
        test = data.test
        if test is None or not test.name.strip():
            raise InvalidValue('Ponle un nombre a la prueba UI antes de guardarla')
        problems = materialization.ui_steps_problems(test.steps)
        if problems:
            raise InvalidValue('\n'.join(problems))
        return PartsOutput(title=test.name.strip(), steps=[{'kind': 'UI', 'technical': dict(step)} for step in test.steps
                                                           if isinstance(step, dict)],
                           environment_id=test.environment_id or None,
                           settings={'timeout_ms': int(test.timeout_ms or 10000), 'record_video': bool(test.record_video),
                                     'record_step_screenshots': bool(test.record_step_screenshots)})
    if data.request is None:
        raise InvalidValue('Falta la petición')
    request = data.request.model_dump()
    environment, path = execution.resolve_target(request['url'], request['scheme'],
                                                 environment_record(ctx.connection, request['environment_id']))
    technical = execution.technical_of(request, path)
    chat = technical.pop('chat', None)
    attributes = {}
    title = request['name'].strip() or f'{technical["method"]} {technical["path"]}'
    if data.kind == 'chat':
        chat = chat or {}
        if any(not (chat.get(k) or '').strip() for k in CHAT_MAPPING):
            raise InvalidValue('Completa el mapeo del chat en «Parámetros» antes de guardar la conversación')
        if not request['name'].strip():
            raise InvalidValue('Ponle un nombre a la conversación antes de guardarla')
        technical['chat'] = chat
        attributes = {'chat_template': True, **(data.conversation or ConversationIn()).model_dump()}
    return PartsOutput(title=title, steps=[{'kind': 'CONVERSATION' if data.kind == 'chat' else 'HTTP',
                                            'technical': technical}],
                       environment_id=project_environment(ctx, environment), attributes=attributes)


class SampleInput(_Model):
    component_id: str = Field(..., max_length=36)
    method: str = Field(..., max_length=16)
    path: str = Field(..., max_length=4000)


class SampleOutput(BaseModel):
    found: bool = Field(description='Si el contrato del componente declara esa operación')
    query: dict = {}
    body: object = None


def _sample(ctx: CapabilityContext, data: SampleInput) -> SampleOutput:
    """What the contract declares for an operation, as a request to start from (its query and body sampled)."""
    item = test_items.get_item(ctx.connection, data.component_id)
    operations = (item.definition.get('operations') or []) if item is not None else []
    operation = next((op for op in operations if op.get('method') == data.method.upper() and op.get('path') == data.path),
                     None)
    if operation is None:
        return SampleOutput(found=False)
    sample = materialization.sample_request_for_operation(operation)
    return SampleOutput(found=True, query=sample['query'], body=sample['body'])


class ContractRuleInput(_Model):
    request: RequestIn
    component_id: str | None = Field(None, max_length=36, description='El componente de la prueba; vacío: los del '
                                                                      'proyecto activo')


class ContractRuleOutput(BaseModel):
    rule: dict | None = Field(None, description='Una aserción json_schema con lo que el contrato declara para la '
                                                'respuesta 2xx de la operación')
    operation: str | None = Field(None, description='La operación del contrato (método + ruta) que corresponde')
    component: str | None = None
    problem: str | None = Field(None, description='Por qué no hay regla, en palabras para una persona')


def _contract_rule(ctx: CapabilityContext, data: ContractRuleInput) -> ContractRuleOutput:
    """The rule that checks a request's answer against its contract: the operation of the component (or of any
    component of the project) whose method and templated path match the request, and its 2xx response schema."""
    environment, technical = _target(ctx, data.request)
    components = _contract_components(ctx, data.component_id)
    if components is None:
        return ContractRuleOutput(problem='Elige el componente de la prueba o un proyecto activo con contratos')
    path = '/' + technical['path'].lstrip('/')
    paths = {path, urlsplit(environment.get('base_url') or '').path.rstrip('/') + path}
    found = _declared_operation(components, technical['method'], paths)
    if found is not None:
        component, operation = found
        name = f'{operation["method"]} {operation["path"]}'
        codes = sorted(str(c) for c in operation.get('responses') or {} if str(c).startswith('2'))
        schema = test_items.operation_response_schema(operation, codes[0]) if codes else None
        if not schema:
            return ContractRuleOutput(operation=name, component=component.name,
                                      problem=f'El contrato de «{component.name}» declara {name}, pero no un schema '
                                              'para su respuesta 2xx')
        return ContractRuleOutput(rule={'type': 'json_schema', 'schema': schema}, operation=name,
                                  component=component.name)
    operation = f'{technical["method"].upper()} {path}'
    if data.component_id and components:
        return ContractRuleOutput(problem=f'El contrato de «{components[0].name}» no declara {operation}')
    return ContractRuleOutput(problem=f'Ningún contrato del proyecto declara {operation}')


def _contract_components(ctx: CapabilityContext, component_id: str | None):
    """The component whose contract to look in, or the project's components; None when there is neither."""
    if component_id:
        found = test_items.get_item(ctx.connection, component_id)
        return [found] if found is not None else []
    if ctx.project_id:
        return test_items.list_items(ctx.connection, ctx.project_id, test_items.TestItemKind.COMPONENT)
    return None


def _declared_operation(components, method: str, paths: set[str]):
    """(component, operation) of the first contract that declares this method on a path (templated or not)."""
    for component in components:
        for operation in component.definition.get('operations') or []:
            if operation.get('method') == method.upper() \
                    and any(exploration.template_regex(operation.get('path', '')).match(p) for p in paths):
                return component, operation
    return None


# --------------------------------------------------------------------------- proposing cases for an operation (AI-6)

class ProposeCasesInput(_Model):
    component_id: str | None = Field(None, max_length=36, description='El componente cuyo contrato declara la '
                                                                      'operación; vacío: los del proyecto activo')
    method: str = Field('GET', max_length=16)
    path: str = Field('', max_length=4000, description='La ruta de la petición base (con la plantilla del contrato '
                                                       'si la tiene)')
    query: dict = Field({}, description='La query de la petición base')
    body: str = Field('', max_length=200_000, description='El cuerpo de la petición base')
    path_params: dict = Field({}, description='Los parámetros de ruta de la petición base')
    documentation: str = Field('', max_length=20000, description='Lo que se escribió de la prueba')
    send: bool = Field(False, description='false: solo lo que se enviaría (para mostrarlo antes); true: preguntarle')


class CaseProposal(BaseModel):
    name: str
    reason: str
    expected_status: int
    query: dict
    body: str = Field(description='JSON como texto; vacío si el caso no lleva cuerpo')
    path_params: dict
    assertions: list[dict] = Field(description='El código esperado y las reglas extra que trae el caso')
    declared: bool = Field(description='Si el contrato declara ese código de estado para la operación')


class ProposeCasesOutput(BaseModel):
    system: str
    user: str = Field(description='Lo que sale de esta máquina, con los secretos ya quitados')
    operation: str = Field(description='La operación del contrato (método + ruta) de la que se parte')
    component: str
    cases: list[CaseProposal] | None = Field(description='None si no se le preguntó')
    dropped: list[str] = Field([], description='Lo que el modelo escribió y no es un caso válido')


def _propose_cases(ctx: CapabilityContext, data: ProposeCasesInput) -> ProposeCasesOutput:
    """New test cases the AI model suggests for an operation of a contract, as variations of a base request. The
    request is not sent and nothing is created: a person picks the cases and opens them."""
    components = _contract_components(ctx, data.component_id)
    if components is None:
        raise PreconditionFailed('Elige el componente de la prueba o un proyecto activo con contratos')
    path = '/' + (urlsplit(data.path).path if '://' in data.path else data.path).lstrip('/')
    found = _declared_operation(components, data.method, {path})
    if found is None:
        raise PreconditionFailed(f'Ningún contrato {"de ese componente " if data.component_id else "del proyecto "}'
                                 f'declara {data.method.upper()} {path}')
    component, operation = found
    name = f'{operation["method"]} {operation["path"]}'
    base = {'method': data.method.upper(), 'path': path, 'query': data.query, 'body': data.body,
            'path_params': data.path_params, 'operation': name}
    system, user = materialization.case_proposal_messages(operation, base, data.documentation)
    user = governance.redact_secrets(ctx.connection, user)
    if not data.send:
        return ProposeCasesOutput(system=system, user=user, operation=name, component=component.name, cases=None)
    statuses = materialization.declared_statuses(operation)
    for _ in range(2):                                    # the second round repairs an answer that is not a case list
        try:
            raw = governance.ask_model(ctx.connection, system, user)
        except governance.ModelUnavailable as exc:
            raise PreconditionFailed(str(exc)) from exc
        try:
            cases, dropped = materialization.read_case_proposals(json_object(raw), base, statuses)
            break
        except ValueError as exc:
            problem = str(exc)
            user = clip(user.split('\n\nTu respuesta anterior')[0] + '\n\nTu respuesta anterior no servía '
                        f'({problem}); devuelve solo el objeto JSON {{"cases": [...]}}.')
    else:
        raise PreconditionFailed(f'El modelo no devolvió casos que se puedan leer: {problem}')
    return ProposeCasesOutput(system=system, user=user, operation=name, component=component.name,
                              cases=[CaseProposal(**case) for case in cases], dropped=dropped)


# --------------------------------------------------------------------------- the model working on the bench (AI-7)

class BenchStepInput(_Model):
    component_id: str | None = Field(None, max_length=36, description='El componente de la petición; vacío: los '
                                                                      'contratos del proyecto activo')
    request: dict = Field(..., description='La petición abierta: {name, method, url, query, headers, body, '
                                           'path_params, assertions}')
    answer: dict | None = Field(None, description='{http_status, duration_ms, headers, body} de la última respuesta')
    documentation: str = Field('', max_length=20000, description='Lo que se escribió de la prueba')
    turns: list[dict] = Field([], max_length=200, description='[{who: user|assistant|note, text}] hasta ahora')
    message: str = Field('', max_length=20000, description='Lo nuevo que dice la persona (vacío: seguir con lo ocurrido)')
    send: bool = Field(False, description='false: solo lo que se enviaría (para mostrarlo antes); true: preguntarle')


class BenchChange(BaseModel):
    id: str
    tool: str
    change: dict = Field(description='Lo que se aplicaría, ya validado: solo lo que la herramienta permite')
    description: str


class BenchStepOutput(BaseModel):
    system: str
    user: str = Field(description='Lo que sale de esta máquina, con los secretos ya quitados')
    say: str | None = Field(None, description='Lo que dice el modelo; None si no se le preguntó')
    looked_at: list[str] = Field([], description='Lo que consultó con herramientas de lectura en este turno')
    changes: list[BenchChange] = Field([], description='Lo que propone cambiar; nada se aplica solo')
    dropped: list[str] = Field([], description='Lo que pidió y no se puede (o no es válido)')


BENCH_ROUNDS = 3        # model answers per step: read tools are answered between them


def _bench_operations(ctx: CapabilityContext, component_id: str | None) -> list:
    return [(component.name, operation) for component in _contract_components(ctx, component_id) or []
            for operation in component.definition.get('operations') or []]


def _bench_step(ctx: CapabilityContext, data: BenchStepInput) -> BenchStepOutput:
    """One turn of the model working on the bench: it reads what it needs (the response, the contracts) and answers with
    what it says and what it would change. Nothing is changed, sent or saved here."""
    agent = materialization.bench_agent
    sensitive = tuple(execution.SENSITIVE_HEADERS)
    operations = _bench_operations(ctx, data.component_id)
    answer = data.answer
    results: list[str] = []
    looked: list[str] = []

    def visible_collections():
        return exploration.collections(ctx.connection, actor_id=ctx.actor.id, project_id=ctx.project_id,
                                       include_loose=True)

    def project_components():
        if not ctx.project_id:
            return []
        return test_items.list_items(ctx.connection, ctx.project_id, test_items.TestItemKind.COMPONENT)

    def prompt():
        system, user = agent.messages(data.request, answer, data.turns, data.message, data.documentation, results,
                                      sensitive)
        return system, governance.redact_secrets(ctx.connection, user)
    system, user = prompt()
    if not data.send:
        return BenchStepOutput(system=system, user=user)
    say, calls, problem = '', [], ''
    for round_number in range(BENCH_ROUNDS):
        for _ in range(2):                                # the second try repairs an answer that is not the protocol
            try:
                raw = governance.ask_model(ctx.connection, system, user)
            except governance.ModelUnavailable as exc:
                raise PreconditionFailed(str(exc)) from exc
            try:
                say, calls = agent.read_reply(json_object(raw))
                problem = ''
                break
            except ValueError as exc:
                problem = str(exc)
                user = clip(user.split('\n\nTu respuesta anterior')[0] + '\n\nTu respuesta anterior no servía '
                            f'({problem}); devuelve solo el objeto JSON {{"say": "...", "calls": [...]}}.')
        else:
            say, calls = raw.strip(), []                    # a model that only talks: its words are the answer
        reads = [c for c in calls if c.get('tool') in agent.READ_TOOLS]
        if not reads or round_number == BENCH_ROUNDS - 1:
            break
        for call in reads:
            tool = call['tool']
            if tool == 'find_operations':
                looked.append(f'buscó operaciones «{call.get("text", "")}»')
                results.append(f'find_operations «{call.get("text", "")}»:\n'
                               + agent.find_operations(operations, str(call.get('text') or '')))
            elif tool == 'read_operation':
                looked.append(f'leyó {call.get("method", "")} {call.get("path", "")} del contrato')
                results.append(f'read_operation {call.get("method", "")} {call.get("path", "")}:\n'
                               + agent.read_operation(operations, call.get('method') or '', str(call.get('path') or '')))
            elif tool == 'list_collections':
                looked.append('listó las colecciones')
                results.append('list_collections:\n' + agent.list_collections(
                    [(c.title, c.shared, len(items)) for c, items in visible_collections()]))
            elif tool == 'list_components':
                looked.append('listó los componentes del proyecto')
                results.append('list_components:\n' + agent.list_components(
                    [(c.name, len(c.definition.get('operations') or [])) for c in project_components()]))
            else:
                looked.append('leyó la respuesta completa')
                results.append('read_response:\n' + clip((answer or {}).get('body') or '(todavía no hay respuesta)', 6000))
        system, user = prompt()
    changes, dropped = [], []
    for call in (c for c in calls if c.get('tool') not in agent.READ_TOOLS):
        change, why = agent.check_change(call, sensitive)
        dropped.extend(why)
        if change is not None and change['tool'] == 'import_contract':
            known = {c.name.strip().lower(): c for c in project_components()}
            target = known.get(change['component'].lower())
            if target is None:
                dropped.append(f'import_contract: no hay un componente «{change["component"]}» en el proyecto'
                               + (f' (hay: {", ".join(c.name for c in known.values())})' if known else ''))
                change = None
            else:
                change = {**change, 'component': target.name, 'component_id': target.id}
        if change is not None and change['tool'] == 'save_to_collection':
            known = {c.title.strip().lower(): c for c, _ in visible_collections()}
            target = known.get(change['collection'].lower())
            change = {**change, 'collection': target.title if target else change['collection'],
                      'collection_id': target.id if target else None}
        if change is not None:
            changes.append(BenchChange(id=f'c{len(changes) + 1}', tool=change['tool'], change=change,
                                       description=agent.describe_change(change)))
    return BenchStepOutput(system=system, user=user, say=say, looked_at=looked, changes=changes, dropped=dropped)


# --------------------------------------------------------------------------- the browser on the desktop

class AddressInput(_Model):
    url: str = Field(..., max_length=4000, description='Dirección a abrir; sin protocolo toma `scheme`')
    scheme: str = Field('https', pattern='^https?$')


class OpenedOutput(BaseModel):
    url: str


def _address(data: AddressInput) -> str:
    url = execution.normalize_url((data.url or '').strip(), data.scheme)
    if not url:
        raise InvalidValue('Escribe la dirección a navegar o grabar')
    return url


def _open_browser(ctx: CapabilityContext, data: AddressInput) -> OpenedOutput:
    """Blocks until the person closes the window."""
    url = _address(data)
    try:
        execution.open_browser(url)
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    return OpenedOutput(url=url)


class RecordedOutput(BaseModel):
    url: str
    steps: list[dict]
    unsupported: list[dict] = Field(description='[{line, code, reason}] lo grabado que no se pudo traducir')


def _record(ctx: CapabilityContext, data: AddressInput) -> RecordedOutput:
    """Blocks until the person closes the window; what they did becomes steps (the script is never executed)."""
    url = _address(data)
    try:
        script = execution.record_script(url)
        if not (script or '').strip():
            raise ValueError('No se generó ninguna grabación')
        return RecordedOutput(url=url, **materialization.steps_from_codegen(script))
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc


CAPABILITIES = [
    Capability('execution.requests.send', 'Envía una petición del banco de trabajo: un borrador es un intento (no '
               'entra al historial); una prueba guardada sin cambios es una ejecución de esa prueba y cuenta.',
               EffectClass.EXECUTE, SendInput, SendOutput, _send),
    Capability('execution.ui.run', 'Corre una prueba UI del banco: un borrador es un intento; una prueba guardada sin '
               'cambios es una ejecución de esa prueba y cuenta.', EffectClass.EXECUTE, RunUiInput, RunUiOutput, _run_ui),
    Capability('execution.requests.placeholders', 'Las {{variables}} que usa una petición, con valor y sin valor.',
               EffectClass.READ, PlaceholdersInput, PlaceholdersOutput, _placeholders),
    Capability('execution.browser.open', 'Abre una ventana de navegador en el escritorio de quien la pide, solo para '
               'mirar (no graba ni guarda nada); espera a que la cierre.', EffectClass.EXECUTE, AddressInput,
               OpenedOutput, _open_browser),
    Capability('execution.browser.record', 'Graba lo que la persona hace en una ventana de navegador de su '
               'escritorio y lo devuelve como pasos de una prueba UI; espera a que la cierre.', EffectClass.EXECUTE,
               AddressInput, RecordedOutput, _record),
    Capability('execution.cookies.get', 'Las cookies que el banco guarda para ti en un ambiente (o un origen): '
               'solo en memoria, mientras la aplicación está abierta.', EffectClass.READ, CookieScope, CookiesOutput,
               _cookies),
    Capability('execution.cookies.put', 'Cambia las cookies que el banco guarda para ti en un ambiente (o un origen); '
               '[] las borra.', EffectClass.WRITE, CookiesInput, CookiesOutput, _put_cookies),
    Capability('execution.requests.code', 'Una petición del banco como código: curl, Python, JavaScript, C#, Java, '
               'PowerShell o Go; ningún secreto en el código (se lee de una variable de entorno).', EffectClass.READ,
               CodeInput, CodeOutput, _code),
    Capability('execution.requests.connectivity', 'Prueba si la dirección de una petición es alcanzable: DNS, TCP, '
               'TLS y HTTP, paso a paso.', EffectClass.EXECUTE, RequestRef, ConnectivityOutput, _connectivity),
    Capability('execution.responses.query', 'Lo que hay en una ruta JSON de una respuesta (el filtro del banco).',
               EffectClass.READ, QueryInput, QueryOutput, _query),
    Capability('execution.responses.inspect', 'Lo que el banco muestra de una respuesta: sus rutas JSON, los campos '
               'que suelen cambiar, la descripción de cada regla y qué cambió respecto de una anterior.',
               EffectClass.READ, InspectInput, InspectOutput, _inspect),
    Capability('materialization.assertions.snapshot', 'Genera las reglas de una petición desde una respuesta '
               'observada: solo el código, la estructura o el cuerpo exacto (ignorando campos).', EffectClass.READ,
               SnapshotInput, SnapshotOutput, _snapshot),
    Capability('materialization.assertions.propose', 'Reglas que el modelo de IA propone para una petición, a partir de '
               'la respuesta que dio: cada una con su razón, ya validada y probada contra esa respuesta; sin `send`, '
               'solo lo que se le enviaría. No cambia la petición.', EffectClass.SUGGEST, ProposeRulesInput,
               ProposeRulesOutput, _propose_rules),
    Capability('execution.requests.implementation_parts', 'Una pestaña del banco (petición, prueba UI o '
               'conversación) como implementación para guardar; sin ambiente propio, le da el del proyecto para esa '
               'dirección (lo crea si falta).', EffectClass.WRITE, PartsInput, PartsOutput, _parts, requires_project=True),
    Capability('execution.failure.of_answer', 'Por qué falló una respuesta guardada en el historial personal '
               '(ltw.failure/1, sin ejecución detrás): lo enviado, lo recibido y las reglas que no pasaron.',
               EffectClass.READ, AnswerBriefInput, AnswerBriefOutput, _answer_brief),
    Capability('execution.conversations.turn', 'Envía un turno de una conversación con un chatbot (el mensaje y el '
               'hilo en el body, según su mapeo) y lee la respuesta, el hilo y las opciones. Es exploración: no entra '
               'al historial de ejecuciones.', EffectClass.EXECUTE, TurnInput, TurnOutput, _turn),
    Capability('execution.conversations.save_turn', 'Guarda un turno de una conversación como prueba del proyecto y '
               'como paso del flujo de esa conversación (el hilo viene del paso anterior); el primero crea el flujo.',
               EffectClass.WRITE, SaveTurnInput, SaveTurnOutput, _save_turn,
               events=('test_implementation.saved', 'test_workflow.saved'), requires_project=True),
    Capability('execution.conversations.messages_of', 'Los mensajes de un flujo guardado desde una conversación, '
               'en orden, para volver a enviarlos.', EffectClass.READ, MessagesInput, MessagesOutput, _messages,
               requires_project=True),
    Capability('execution.conversations.judge', 'El veredicto razonado del modelo de IA sobre una conversación con un '
               'chatbot (al final, o cómo va hasta aquí). No guarda nada.', EffectClass.SUGGEST, JudgeInput, JudgeOutput,
               _judge),
    Capability('execution.conversations.suggest_turn', 'El próximo turno que escribiría la persona usuaria, sugerido '
               'por el modelo de IA según un objetivo (no se envía solo).', EffectClass.SUGGEST, SuggestInput,
               SuggestOutput, _suggest),
    Capability('execution.conversations.assistant_reply', 'La respuesta del asistente de IA a quien prueba una '
               'conversación, y si le pide seguirla. No envía ni guarda nada.', EffectClass.SUGGEST, AssistantInput,
               AssistantOutput, _assistant),
    Capability('execution.requests.sample', 'Una petición de ejemplo para una operación del contrato de un '
               'componente: su query y su body armados desde lo que el contrato declara.', EffectClass.READ,
               SampleInput, SampleOutput, _sample),
    Capability('materialization.cases.propose', 'Casos de prueba nuevos que el modelo de IA propone para una operación '
               'del contrato (negativos, de límites, válidos distintos), como variaciones de una petición base y con el '
               'código esperado; sin `send`, solo lo que se le enviaría. No envía ni crea nada.', EffectClass.SUGGEST,
               ProposeCasesInput, ProposeCasesOutput, _propose_cases),
    Capability('materialization.bench_agent.step', 'Un turno del modelo de IA trabajando en el banco con herramientas: '
               'lee lo que necesita (la respuesta, los contratos) y contesta con lo que dice y lo que cambiaría '
               '(editar la petición, agregar reglas, enviarla). Nada se aplica, se envía ni se guarda aquí; sin '
               '`send`, solo lo que se le enviaría.', EffectClass.SUGGEST, BenchStepInput, BenchStepOutput, _bench_step),
    Capability('execution.requests.contract_rule', 'La regla que valida la respuesta de una petición contra el JSON '
               'Schema que su contrato declara (la operación con el mismo método y ruta).', EffectClass.READ,
               ContractRuleInput, ContractRuleOutput, _contract_rule),
]
