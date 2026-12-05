"""The agents' protocol (AGENTS.md, CR-3): an agent hands over executable tests as `ltw.spec/1` and reaches the local
API with a token. Validating a spec says, path by path, what to fix; importing it upserts by name — environments,
tests and flows — in one transaction, through the same handlers the rest of the application uses (so each change
is versioned and linked as if a person made it)."""
from __future__ import annotations

import hmac
import os
import secrets

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.auth import clean_auth
from feid_quality.shared_kernel.errors import ApprovalRequired, InvalidValue, PreconditionFailed
from feid_quality.shared_kernel.model_text import json_object

from ..context import CapabilityContext
from ..descriptor import Capability
from . import materialization as implementations
from . import workflows
from .requests import RequestIn, _target

TOKEN_SETTING = 'agent_token'
TOKEN_VARIABLE = 'LTW_AGENT_TOKEN'


class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid')


class _NoInput(_Model):
    pass


class SchemaOutput(BaseModel):
    json_schema: dict


def _schema(ctx: CapabilityContext, data: _NoInput) -> SchemaOutput:
    return SchemaOutput(json_schema=materialization.SPEC_SCHEMA)


# --------------------------------------------------------------------------- validating and importing a spec

class SpecInput(_Model):
    spec: object = Field(..., description='Un ltw.spec/1')


class ValidationOutput(BaseModel):
    valid: bool
    errors: list[dict] = Field(description='[{path, message}]')
    warnings: list[dict]


def _known_environments(ctx: CapabilityContext) -> list[str]:
    return [e.name for e in execution.list_environments(ctx.connection, ctx.project_id)] if ctx.project_id else []


class ValidateInput(SpecInput):
    known_environments: list[str] = Field([], description='Ambientes que ya existen donde irá (además de los del '
                                                          'proyecto, si se indica uno)')


def _validate(ctx: CapabilityContext, data: ValidateInput) -> ValidationOutput:
    """With a project, its environments count as known (a spec may use them without defining them)."""
    known = [*_known_environments(ctx), *data.known_environments]
    return ValidationOutput(**materialization.validate_spec(data.spec, known, execution.SENSITIVE_HEADERS))


class DigestOutput(BaseModel):
    digest: str


def _digest(ctx: CapabilityContext, data: SpecInput) -> DigestOutput:
    return DigestOutput(digest=materialization.spec_digest(data.spec))


class Overrides(_Model):
    base_url: str | None = Field(None, max_length=2000, description='Reemplaza la URL de todos los ambientes')
    env_urls: dict[str, str] = Field({}, description='{ambiente: URL} solo para esos')


class ImportInput(SpecInput):
    overrides: Overrides = Overrides()


class ImportOutput(BaseModel):
    environments: dict[str, str] = Field(description='{nombre: id}')
    cases: dict[str, str]
    suites: dict[str, str]
    warnings: list[dict]


def _newest(items, name: str, title=lambda i: i.title):
    found = [i for i in items if title(i) == name]
    return max(found, key=lambda i: i.created_at) if found else None


def _import(ctx: CapabilityContext, data: ImportInput) -> ImportOutput:
    """Upserts by name: sending an updated spec updates in place."""
    spec = data.spec
    report = materialization.validate_spec(spec, _known_environments(ctx), execution.SENSITIVE_HEADERS)
    if not report['valid']:
        raise InvalidValue('; '.join(f'{e["path"]}: {e["message"]}' for e in report['errors'][:5]),
                           errors=report['errors'])
    conn, at = ctx.connection, utc_now()
    environments = {e.name: e.id for e in execution.list_environments(conn, ctx.project_id)}
    for item in spec.get('environments', []):
        url = data.overrides.env_urls.get(item['name']) or data.overrides.base_url or item['base_url']
        auth = clean_auth(item.get('auth'), inheritable=False)
        values = {'base_url': url.rstrip('/'), 'auth': auth, 'variables': item.get('variables') or {}}
        existing = _newest(execution.list_environments(conn, ctx.project_id), item['name'], lambda e: e.name)
        if existing is None:
            found = execution.create_environment(conn, project_id=ctx.project_id, by=ctx.actor.id, at=at,
                                                 name=item['name'], **values)
        else:
            found = execution.update_environment(conn, existing.id, by=ctx.actor.id, at=at, **values)
        environments[item['name']] = found.id
    default = materialization.spec_default_environment(spec)
    cases = {}
    for item in spec['cases']:
        technical = {'method': item['method'], 'path': item['path'], 'headers': item.get('headers') or {},
                     'query': item.get('query') or {}, 'body': item.get('body'), 'variables': item.get('variables') or {},
                     'timeout': item.get('timeout', 20), 'assertions': item.get('assertions') or [],
                     'extract': item.get('extract') or [], 'follow_redirects': bool(item.get('follow_redirects')),
                     'descriptions': item.get('descriptions') or {}, 'disabled': item.get('disabled') or {},
                     'path_params': item.get('path_params') or {},
                     **({'verify_tls': False} if item.get('verify_tls') is False else {}),
                     **({'body_mode': item['body_mode']} if item.get('body_mode') not in (None, 'json') else {}),
                     **({'auth': item['auth']} if item.get('auth') else {})}
        own = {'notes': item.get('notes', ''), 'code_hints': item.get('code_hints') or {}, 'source': 'agent'}
        environment_id = environments.get(item.get('environment') or default)
        existing = _newest([i for i in materialization.list_implementations(conn, ctx.project_id)
                            if not materialization.is_own(i)], item['name'])
        if existing is None:
            out = implementations._create(ctx, implementations.CreateInput(
                title=item['name'], steps=[{'kind': 'HTTP', 'technical': technical}], environment_id=environment_id,
                tags=item.get('tags') or [], attributes=own))
        else:
            step_id = existing.steps[0].id if existing.steps else None
            out = implementations._update(ctx, implementations.UpdateInput(
                implementation_id=existing.id, title=item['name'],
                steps=[{'id': step_id, 'kind': 'HTTP', 'technical': technical}], environment_id=environment_id,
                tags=item.get('tags') or [], attributes={**existing.attributes, **own}))
        cases[item['name']] = out.implementation.id
    suites = {}
    for item in spec.get('suites', []):
        environment_id = environments[item.get('environment') or default or next(iter(environments))]
        values = {'title': item['name'], 'environment_id': environment_id,
                  'steps': [{'implementation_id': cases[s['case']], 'alias': s.get('alias') or '',
                             'environment_id': environments[s['environment']] if s.get('environment') else None,
                             'enrich': s.get('enrich') or []} for s in item['steps']],
                  'on_failure': item.get('on_failure', 'continue').upper(), 'retries': item.get('retries', 0),
                  'retry_delay_s': item.get('retry_delay_s', 0), 'variables': item.get('variables') or {}}
        existing = _newest(materialization.list_workflows(conn, ctx.project_id), item['name'])
        if existing is None:
            out = workflows._create(ctx, workflows.CreateInput(**values))
        else:
            out = workflows._update(ctx, workflows.UpdateInput(workflow_id=existing.id, **values))
        suites[item['name']] = out.workflow.id
    return ImportOutput(environments=environments, cases=cases, suites=suites, warnings=report['warnings'])


class GenerateInput(_Model):
    description: str = Field(..., max_length=20000, description='Qué hay que probar')
    component_id: str | None = Field(None, max_length=36, description='Un componente cuyo contrato va como contexto')


class GenerateOutput(BaseModel):
    spec: dict | None
    valid: bool
    errors: list[dict]
    warnings: list[dict]
    raw: str = Field(description='Lo último que respondió el modelo')
    attempts: int


def _generate(ctx: CapabilityContext, data: GenerateInput) -> GenerateOutput:
    """An ltw.spec/1 written by the connected model, validated; one repair round when it does not validate.
    Nothing is saved: a person reviews it and imports it."""
    if not data.description.strip():
        raise InvalidValue('Describe qué quieres probar.')
    component = None
    if data.component_id:
        item = test_items.get_item(ctx.connection, data.component_id)
        if item is not None:
            component = {'name': item.name, 'version': item.definition.get('version', ''),
                         'operations': item.definition.get('operations') or []}
    names = _known_environments(ctx)
    system, user = materialization.spec_generation_messages(data.description, component, names)
    user = governance.redact_secrets(ctx.connection, user)
    raw, spec, errors = '', None, []
    for attempt in (1, 2):
        try:
            raw = governance.ask_model(ctx.connection, system, user)
        except governance.ModelUnavailable as exc:
            raise PreconditionFailed(str(exc)) from exc
        try:
            spec = json_object(raw)
            result = materialization.validate_spec(spec, names, execution.SENSITIVE_HEADERS)
        except ValueError as exc:
            spec, result = None, {'valid': False, 'errors': [{'path': '$', 'message': f'JSON no válido: {exc}'}],
                                  'warnings': []}
        if result['valid']:
            return GenerateOutput(spec=spec, valid=True, errors=[], warnings=result['warnings'], raw=raw,
                                  attempts=attempt)
        errors = result['errors']
        user = governance.redact_secrets(ctx.connection, materialization.spec_repair_prompt(user, errors))
    return GenerateOutput(spec=spec if isinstance(spec, dict) else None, valid=False, errors=errors, warnings=[],
                          raw=raw, attempts=2)


class FromRequestInput(_Model):
    request: RequestIn


class SpecOutput(BaseModel):
    spec: dict


def _from_request(ctx: CapabilityContext, data: FromRequestInput) -> SpecOutput:
    """A request of the bench as the `ltw.spec/1` an agent would send: the format by example."""
    environment, technical = _target(ctx, data.request)
    name = data.request.name or f'{technical["method"]} {technical["path"]}'
    item = {'name': name, 'method': technical['method'], 'path': technical['path'],
            'assertions': technical['assertions'] or [{'type': 'status', 'expected': 200}]}
    for key in ('headers', 'query', 'variables'):
        if technical[key]:
            item[key] = technical[key]
    if technical['body'] is not None:
        item['body'] = technical['body']
    if technical['extract']:
        item['extract'] = technical['extract']
    spec = {'format': materialization.SPEC_FORMAT, 'name': name,
            'environments': [{'name': environment.get('name') or 'destino', 'base_url': environment['base_url']}],
            'cases': [item]}
    if (environment.get('auth') or {}).get('type', 'none') != 'none':
        spec['environments'][0]['auth'] = {k: v for k, v in environment['auth'].items() if v}
    return SpecOutput(spec=spec)


# --------------------------------------------------------------------------- the local API's token

class TokenOutput(BaseModel):
    token: str
    fixed: bool = Field(False, description=f'Lo fija la variable {TOKEN_VARIABLE} de la instalación: no se regenera '
                                           'desde aquí')


def _only_people(ctx: CapabilityContext) -> None:
    if not ctx.actor.is_human:
        raise ApprovalRequired('El token de la API lo ve y lo regenera una persona')


def _stored_token(ctx: CapabilityContext) -> str | None:
    return governance.get_setting(ctx.connection, TOKEN_SETTING) or None


def _store_token(ctx: CapabilityContext, token: str) -> None:
    governance.put_setting(ctx.connection, TOKEN_SETTING, token, by=ctx.actor.id, at=utc_now())


def _token(ctx: CapabilityContext, data: _NoInput) -> TokenOutput:
    """LTW_AGENT_TOKEN when the installation sets it; else the one kept in the settings, made the first time."""
    _only_people(ctx)
    if os.environ.get(TOKEN_VARIABLE):
        return TokenOutput(token=os.environ[TOKEN_VARIABLE], fixed=True)
    token = _stored_token(ctx)
    if not token:
        token = secrets.token_urlsafe(24)
        _store_token(ctx, token)
    return TokenOutput(token=token)


class TokenCheckInput(_Model):
    token: str = Field('', max_length=500, repr=False)


class TokenCheckOutput(BaseModel):
    valid: bool


def _check_token(ctx: CapabilityContext, data: TokenCheckInput) -> TokenCheckOutput:
    expected = os.environ.get(TOKEN_VARIABLE) or _stored_token(ctx) or ''
    return TokenCheckOutput(valid=bool(expected and data.token) and hmac.compare_digest(data.token.encode(), expected.encode()))


def _rotate(ctx: CapabilityContext, data: _NoInput) -> TokenOutput:
    _only_people(ctx)
    if os.environ.get(TOKEN_VARIABLE):     # a new stored token would never be the one checked
        raise PreconditionFailed(f'El token lo fija la variable {TOKEN_VARIABLE} de la instalación: cámbialo ahí')
    token = secrets.token_urlsafe(24)
    _store_token(ctx, token)
    return TokenOutput(token=token)


CAPABILITIES = [
    Capability('agents.specs.schema', 'El JSON Schema de ltw.spec/1.', EffectClass.READ, _NoInput, SchemaOutput, _schema),
    Capability('agents.specs.validate', 'Valida un ltw.spec/1: cada error con la ruta exacta para corregirlo (los '
               'ambientes del proyecto cuentan como conocidos).', EffectClass.READ, ValidateInput, ValidationOutput,
               _validate),
    Capability('agents.specs.digest', 'La huella de un ltw.spec/1: cambia si cambia la especificación.', EffectClass.READ,
               SpecInput, DigestOutput, _digest),
    Capability('agents.specs.import', 'Importa un ltw.spec/1 al proyecto: ambientes, pruebas y flujos, actualizando por '
               'nombre los que ya existen.', EffectClass.WRITE, ImportInput, ImportOutput, _import,
               events=('test_implementation.saved', 'test_workflow.saved'), requires_project=True),
    Capability('agents.specs.generate', 'Un ltw.spec/1 escrito por el modelo de IA conectado a partir de una '
               'descripción (y el contrato de un componente), ya validado. No guarda nada.', EffectClass.SUGGEST,
               GenerateInput, GenerateOutput, _generate, requires_project=True),
    Capability('agents.specs.from_request', 'Una petición del banco como el ltw.spec/1 que enviaría un agente.',
               EffectClass.READ, FromRequestInput, SpecOutput, _from_request),
    Capability('agents.token.get', 'El token de la API local para agentes (se crea la primera vez).', EffectClass.WRITE,
               _NoInput, TokenOutput, _token),
    Capability('agents.token.check', 'Si un token es el de la API local.', EffectClass.READ, TokenCheckInput, TokenCheckOutput,
               _check_token),
    Capability('agents.token.rotate', 'Regenera el token de la API local: el anterior deja de valer.', EffectClass.WRITE,
               _NoInput, TokenOutput, _rotate),
]
