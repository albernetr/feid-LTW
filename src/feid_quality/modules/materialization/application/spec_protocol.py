"""`ltw.spec/1` (AGENTS.md): how an agent hands over executable tests — environments, cases and suites, referenced by
name and never carrying credential values. Its JSON Schema and the checks the schema cannot express (repeated
names, unknown environments, assertion and enrichment rules, literal values in sensitive headers), each error with
the path an agent needs to fix the spec itself."""
from __future__ import annotations

import hashlib
import json

from feid_quality.shared_kernel.auth import AUTH_TYPES, GRANTS, clean_auth
from feid_quality.shared_kernel.errors import InvalidValue

from ..domain.assertions import ASSERTION_TYPES, assertion_problem
from ..domain.workflow import ALIAS_RE, ENRICH_ACTIONS, ENRICH_TARGETS, SOURCE_TYPES, enrichment_problems, slugify_alias

FORMAT = 'ltw.spec/1'
METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']

_ASSERTION = {'type': 'object', 'required': ['type'], 'additionalProperties': False, 'properties': {
    'type': {'enum': sorted(ASSERTION_TYPES)}, 'path': {'type': 'string'}, 'name': {'type': 'string'}, 'expected': {},
    'schema': {'type': 'object'}, 'ignore': {'type': 'array', 'items': {'type': 'string'}}}}
_SOURCE = {'type': 'object', 'required': ['type'], 'additionalProperties': False, 'properties': {
    'type': {'enum': sorted(SOURCE_TYPES)}, 'value': {}, 'step': {'type': 'string'}, 'path': {'type': 'string'},
    'name': {'type': 'string'}}}
_ENRICH = {'type': 'object', 'required': ['action', 'target'], 'additionalProperties': False, 'properties': {
    'action': {'enum': sorted(ENRICH_ACTIONS)}, 'target': {'enum': sorted(ENRICH_TARGETS)}, 'path': {'type': 'string'},
    'source': _SOURCE}}
_STRING_MAP = {'type': 'object', 'additionalProperties': {'type': 'string'}}


def _auth(types) -> dict:
    """An AuthSpec (shared_kernel.auth): only NAMES of secrets, never their values."""
    name = {'type': 'string', 'description': 'NAME of a stored secret / environment variable, never its value'}
    return {'type': 'object', 'additionalProperties': False, 'properties': {
        'type': {'enum': list(types)}, 'secret': name, 'env_var': {'type': 'string'},
        'header': {'type': 'string', 'description': 'api_key: the header (or the query parameter) it goes in'},
        'in': {'enum': ['header', 'query']}, 'username': {'type': 'string'}, 'grant': {'enum': list(GRANTS)},
        'token_url': {'type': 'string'}, 'client_id': {'type': 'string'}, 'client_secret': name,
        'scope': {'type': 'string'}, 'client_auth': {'enum': ['body', 'header']}}}
_CASE = {'type': 'object', 'required': ['name', 'method', 'path'], 'additionalProperties': False, 'properties': {
    'name': {'type': 'string', 'minLength': 1, 'maxLength': 120}, 'method': {'enum': METHODS},
    'path': {'type': 'string', 'minLength': 1}, 'headers': _STRING_MAP, 'query': _STRING_MAP, 'body': {},
    'variables': {'type': 'object'}, 'environment': {'type': 'string'},
    'timeout': {'type': 'number', 'minimum': 1, 'maximum': 300}, 'follow_redirects': {'type': 'boolean'}, 'verify_tls': {'type': 'boolean'},
    'body_mode': {'enum': ['json', 'text', 'xml', 'form', 'multipart', 'graphql', 'none']}, 'path_params': _STRING_MAP,
    'auth': _auth(AUTH_TYPES),
    'descriptions': {'type': 'object', 'additionalProperties': False, 'properties': {
        section: _STRING_MAP for section in ('headers', 'query', 'variables')}},
    'disabled': {'type': 'object', 'additionalProperties': False, 'properties': {
        section: _STRING_MAP for section in ('headers', 'query', 'variables')}},
    'assertions': {'type': 'array', 'items': _ASSERTION},
    'extract': {'type': 'array', 'items': {'type': 'object', 'required': ['name'], 'additionalProperties': False,
                                           'properties': {'name': {'type': 'string'},
                                                          'source': {'enum': ['json', 'header', 'status', 'regex']},
                                                          'path': {'type': 'string'}}}},
    'tags': {'type': 'array', 'items': {'type': 'string'}}, 'notes': {'type': 'string'},
    'code_hints': {'type': 'object',
                   'description': 'Where the code behind this case lives (files, symbol, repo, owner...). Echoed in failures.',
                   'properties': {'files': {'type': 'array', 'items': {'type': 'string'}}, 'symbol': {'type': 'string'},
                                  'repo': {'type': 'string'}, 'owner': {'type': 'string'}, 'notes': {'type': 'string'}}}}}
_ENV = {'type': 'object', 'required': ['name', 'base_url'], 'additionalProperties': False, 'properties': {
    'name': {'type': 'string', 'minLength': 1}, 'base_url': {'type': 'string', 'pattern': '^https?://'},
    'variables': {'type': 'object'},
    'auth': _auth([t for t in AUTH_TYPES if t != 'inherit'])}}
_STEP = {'type': 'object', 'required': ['case'], 'additionalProperties': False, 'properties': {
    'case': {'type': 'string'}, 'alias': {'type': 'string', 'pattern': ALIAS_RE.pattern}, 'environment': {'type': 'string'},
    'enrich': {'type': 'array', 'items': _ENRICH}}}
_SUITE = {'type': 'object', 'required': ['name', 'steps'], 'additionalProperties': False, 'properties': {
    'name': {'type': 'string', 'minLength': 1}, 'environment': {'type': 'string'}, 'on_failure': {'enum': ['continue', 'stop']},
    'retries': {'type': 'integer', 'minimum': 0, 'maximum': 5}, 'retry_delay_s': {'type': 'number', 'minimum': 0, 'maximum': 300},
    'variables': {'type': 'object'}, 'steps': {'type': 'array', 'minItems': 1, 'items': _STEP}}}
SCHEMA = {
    '$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': 'https://local-test-workspace/ltw.spec.1.schema.json',
    'title': 'ltw.spec/1', 'type': 'object', 'required': ['format', 'cases'], 'additionalProperties': False,
    'properties': {'format': {'const': FORMAT}, 'name': {'type': 'string'}, 'description': {'type': 'string'},
                   'project': {'type': 'string', 'description': 'Project to upsert into (default "Agente")'},
                   'default_environment': {'type': 'string'}, 'environments': {'type': 'array', 'items': _ENV},
                   'cases': {'type': 'array', 'minItems': 1, 'items': _CASE}, 'suites': {'type': 'array', 'items': _SUITE}}}


def _path(error) -> str:
    text = '$'
    for part in error.absolute_path:
        text += f'[{part}]' if isinstance(part, int) else f'.{part}'
    return text


def _check_auth(item: dict, where: str, inheritable: bool, errors: list) -> None:
    if 'auth' in item:
        try:
            clean_auth(item['auth'], inheritable=inheritable)
        except InvalidValue as exc:
            errors.append({'path': f'{where}.auth', 'message': exc.message})


def validate(spec, known_environments=(), sensitive_headers=()) -> dict:
    """{valid, errors: [{path, message}], warnings: [...]}. `known_environments`: names that already exist where
    the spec goes; `sensitive_headers`: (lowercase) headers whose literal value is a credential written in the spec."""
    import jsonschema
    errors, warnings = [], []
    if not isinstance(spec, dict):
        return {'valid': False, 'errors': [{'path': '$', 'message': 'La especificación debe ser un objeto JSON'}],
                'warnings': []}
    for error in sorted(jsonschema.Draft202012Validator(SCHEMA).iter_errors(spec),
                        key=lambda e: list(map(str, e.absolute_path))):
        errors.append({'path': _path(error), 'message': error.message[:300]})
    if errors:
        return {'valid': False, 'errors': errors, 'warnings': warnings}
    env_names = [e['name'] for e in spec.get('environments', [])]
    known = set(env_names) | set(known_environments)
    case_names = [c['name'] for c in spec['cases']]
    for label, names in (('environments', env_names), ('cases', case_names),
                         ('suites', [s['name'] for s in spec.get('suites', [])])):
        for name in {n for n in names if names.count(n) > 1}:
            errors.append({'path': f'$.{label}', 'message': f'El nombre «{name}» está repetido'})
    if spec.get('default_environment') and spec['default_environment'] not in known:
        errors.append({'path': '$.default_environment', 'message': f'El ambiente «{spec["default_environment"]}» no existe'})
    for index, environment in enumerate(spec.get('environments', [])):
        _check_auth(environment, f'$.environments[{index}]', False, errors)
    for index, case in enumerate(spec['cases']):
        where = f'$.cases[{index}]'
        _check_auth(case, where, True, errors)
        if case.get('environment') and case['environment'] not in known:
            errors.append({'path': f'{where}.environment',
                           'message': f'El ambiente «{case["environment"]}» no está definido en environments'})
        if not case['path'].startswith(('/', '{{')):
            errors.append({'path': f'{where}.path', 'message': 'La ruta debe empezar con «/» (o con una {{variable}})'})
        for number, rule in enumerate(case.get('assertions', [])):
            problem = assertion_problem(rule)
            if problem:
                errors.append({'path': f'{where}.assertions[{number}]', 'message': problem})
        if not case.get('assertions'):
            warnings.append({'path': f'{where}.assertions',
                             'message': 'Sin aserciones el caso nunca pasa; agrega al menos una (p. ej. status)'})
        for header, value in (case.get('headers') or {}).items():
            if header.lower() in sensitive_headers and '{{' not in value:
                warnings.append({'path': f'{where}.headers.{header}',
                                 'message': 'Valor literal en un header sensible: usa {{secret:NOMBRE}} para no escribir '
                                            'credenciales en la especificación'})
    for index, suite in enumerate(spec.get('suites', [])):
        where = f'$.suites[{index}]'
        if suite.get('environment') and suite['environment'] not in known:
            errors.append({'path': f'{where}.environment', 'message': f'El ambiente «{suite["environment"]}» no existe'})
        if not (suite.get('environment') or spec.get('default_environment') or env_names or known_environments):
            errors.append({'path': where, 'message': 'La suite necesita un ambiente (defínelo en environments)'})
        aliases = []
        for number, step in enumerate(suite['steps']):
            at = f'{where}.steps[{number}]'
            if step['case'] not in case_names:
                errors.append({'path': f'{at}.case', 'message': f'El caso «{step["case"]}» no existe en cases'})
            if step.get('environment') and step['environment'] not in known:
                errors.append({'path': f'{at}.environment', 'message': f'El ambiente «{step["environment"]}» no existe'})
            alias = step.get('alias') or slugify_alias(step['case'], aliases)
            if alias in aliases:
                errors.append({'path': f'{at}.alias', 'message': f'El alias «{alias}» está repetido en la suite'})
            for problem in enrichment_problems(step.get('enrich') or [], aliases):
                errors.append({'path': f'{at}.enrich', 'message': problem})
            aliases.append(alias)
    return {'valid': not errors, 'errors': errors, 'warnings': warnings}


def digest(spec) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def default_environment(spec: dict) -> str | None:
    return spec.get('default_environment') or (spec['environments'][0]['name'] if spec.get('environments') else None)
