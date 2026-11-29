"""Agent protocol: a predefined way to hand test cases IN and failures OUT, so another agent can go straight to the code.

  ltw.spec/1     agent  -> tool   cases, environments and suites (references by NAME, never by id, no secret values)
  ltw.report/1   tool   -> agent  summary + one `ltw.failure/1` per failing case
  ltw.failure/1  tool   -> agent  what was sent, what was expected, what came back, a heuristic diagnosis,
                                  where to look (contract, observed drift, the agent's own `code_hints`) and how to reproduce

Three doors, same data: the CLI (`python run.py --run spec.json`), a token-protected local HTTP API (`/agent/v1/...`)
and the Workspace UI. Everything here is plain JSON and works without a browser.
"""
import copy
import hashlib
import hmac
import json
import re
import secrets as _secrets
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit
from feid_quality.entrypoints.worker.runs import run_to_end

from . import core, v2_bridge

FORMAT_SPEC, FORMAT_REPORT, FORMAT_FAILURE = 'ltw.spec/1', 'ltw.report/1', 'ltw.failure/1'
METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']
BODY_EXCERPT = 4000
AGENT_PROJECT = 'Agente'


class SpecError(ValueError):
    def __init__(self, errors):
        super().__init__('; '.join(f'{e["path"]}: {e["message"]}' for e in errors[:5]))
        self.errors = errors


# --------------------------------------------------------------------------- the spec schema

_ASSERTION = {'type': 'object', 'required': ['type'], 'additionalProperties': False, 'properties': {
    'type': {'enum': sorted(core.ASSERTION_TYPES)}, 'path': {'type': 'string'}, 'name': {'type': 'string'}, 'expected': {},
    'schema': {'type': 'object'}, 'ignore': {'type': 'array', 'items': {'type': 'string'}}}}
_SOURCE = {'type': 'object', 'required': ['type'], 'additionalProperties': False, 'properties': {
    'type': {'enum': sorted(core.SOURCE_TYPES)}, 'value': {}, 'step': {'type': 'string'}, 'path': {'type': 'string'}, 'name': {'type': 'string'}}}
_ENRICH = {'type': 'object', 'required': ['action', 'target'], 'additionalProperties': False, 'properties': {
    'action': {'enum': sorted(core.ENRICH_ACTIONS)}, 'target': {'enum': sorted(core.ENRICH_TARGETS)}, 'path': {'type': 'string'}, 'source': _SOURCE}}
_STRING_MAP = {'type': 'object', 'additionalProperties': {'type': 'string'}}
_CASE = {'type': 'object', 'required': ['name', 'method', 'path'], 'additionalProperties': False, 'properties': {
    'name': {'type': 'string', 'minLength': 1, 'maxLength': 120}, 'method': {'enum': METHODS}, 'path': {'type': 'string', 'minLength': 1},
    'headers': _STRING_MAP, 'query': _STRING_MAP, 'body': {}, 'variables': {'type': 'object'}, 'environment': {'type': 'string'},
    'timeout': {'type': 'number', 'minimum': 1, 'maximum': 300}, 'assertions': {'type': 'array', 'items': _ASSERTION},
    'extract': {'type': 'array', 'items': {'type': 'object', 'required': ['name'], 'additionalProperties': False, 'properties': {
        'name': {'type': 'string'}, 'source': {'enum': ['json', 'header', 'status', 'regex']}, 'path': {'type': 'string'}}}},
    'tags': {'type': 'array', 'items': {'type': 'string'}}, 'notes': {'type': 'string'},
    'code_hints': {'type': 'object', 'description': 'Where the code behind this case lives (files, symbol, repo, owner...). Echoed in failures.',
                   'properties': {'files': {'type': 'array', 'items': {'type': 'string'}}, 'symbol': {'type': 'string'}, 'repo': {'type': 'string'},
                                  'owner': {'type': 'string'}, 'notes': {'type': 'string'}}}}}
_ENV = {'type': 'object', 'required': ['name', 'base_url'], 'additionalProperties': False, 'properties': {
    'name': {'type': 'string', 'minLength': 1}, 'base_url': {'type': 'string', 'pattern': '^https?://'}, 'variables': {'type': 'object'},
    'auth': {'type': 'object', 'additionalProperties': False, 'properties': {
        'type': {'enum': ['none', 'bearer', 'api_key']}, 'secret': {'type': 'string', 'description': 'NAME of a stored secret / environment variable, never its value'},
        'env_var': {'type': 'string'}, 'header': {'type': 'string'}}}}}
_STEP = {'type': 'object', 'required': ['case'], 'additionalProperties': False, 'properties': {
    'case': {'type': 'string'}, 'alias': {'type': 'string', 'pattern': core.ALIAS_RE.pattern}, 'environment': {'type': 'string'},
    'enrich': {'type': 'array', 'items': _ENRICH}}}
_SUITE = {'type': 'object', 'required': ['name', 'steps'], 'additionalProperties': False, 'properties': {
    'name': {'type': 'string', 'minLength': 1}, 'environment': {'type': 'string'}, 'on_failure': {'enum': ['continue', 'stop']},
    'retries': {'type': 'integer', 'minimum': 0, 'maximum': 5}, 'retry_delay_s': {'type': 'number', 'minimum': 0, 'maximum': 300},
    'variables': {'type': 'object'}, 'steps': {'type': 'array', 'minItems': 1, 'items': _STEP}}}
SPEC_SCHEMA = {
    '$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': 'https://local-test-workspace/ltw.spec.1.schema.json',
    'title': 'ltw.spec/1', 'type': 'object', 'required': ['format', 'cases'], 'additionalProperties': False,
    'properties': {'format': {'const': FORMAT_SPEC}, 'name': {'type': 'string'}, 'description': {'type': 'string'},
                   'project': {'type': 'string', 'description': 'Project to upsert into (default "Agente")'},
                   'default_environment': {'type': 'string'}, 'environments': {'type': 'array', 'items': _ENV},
                   'cases': {'type': 'array', 'minItems': 1, 'items': _CASE}, 'suites': {'type': 'array', 'items': _SUITE}}}


def _path(error):
    text = '$'
    for part in error.absolute_path:
        text += f'[{part}]' if isinstance(part, int) else f'.{part}'
    return text


def validate_spec(spec, known_environments=()):
    """{'valid': bool, 'errors': [{'path','message'}], 'warnings': [...]} - precise enough for an agent to fix the spec itself."""
    import jsonschema
    errors, warnings = [], []
    if not isinstance(spec, dict):
        return {'valid': False, 'errors': [{'path': '$', 'message': 'La especificación debe ser un objeto JSON'}], 'warnings': []}
    for error in sorted(jsonschema.Draft202012Validator(SPEC_SCHEMA).iter_errors(spec), key=lambda e: list(map(str, e.absolute_path))):
        errors.append({'path': _path(error), 'message': error.message[:300]})
    if errors:
        return {'valid': False, 'errors': errors, 'warnings': warnings}
    env_names = [e['name'] for e in spec.get('environments', [])]
    known = set(env_names) | set(known_environments)
    case_names = [c['name'] for c in spec['cases']]
    for label, names in (('environments', env_names), ('cases', case_names), ('suites', [s['name'] for s in spec.get('suites', [])])):
        for name in {n for n in names if names.count(n) > 1}:
            errors.append({'path': f'$.{label}', 'message': f'El nombre «{name}» está repetido'})
    if spec.get('default_environment') and spec['default_environment'] not in known:
        errors.append({'path': '$.default_environment', 'message': f'El ambiente «{spec["default_environment"]}» no existe'})
    for index, case in enumerate(spec['cases']):
        where = f'$.cases[{index}]'
        if case.get('environment') and case['environment'] not in known:
            errors.append({'path': f'{where}.environment', 'message': f'El ambiente «{case["environment"]}» no está definido en environments'})
        if not case['path'].startswith(('/', '{{')):
            errors.append({'path': f'{where}.path', 'message': 'La ruta debe empezar con «/» (o con una {{variable}})'})
        for number, rule in enumerate(case.get('assertions', [])):
            problem = core.validate_assertion_rule(rule)
            if problem:
                errors.append({'path': f'{where}.assertions[{number}]', 'message': problem})
        if not case.get('assertions'):
            warnings.append({'path': f'{where}.assertions', 'message': 'Sin aserciones el caso nunca pasa; agrega al menos una (p. ej. status)'})
        for header, value in (case.get('headers') or {}).items():
            if header.lower() in core.SENSITIVE_HEADERS and '{{' not in value:
                warnings.append({'path': f'{where}.headers.{header}', 'message': 'Valor literal en un header sensible: usa {{secret:NOMBRE}} para no escribir credenciales en la especificación'})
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
            alias = step.get('alias') or core.slugify_alias(step['case'], aliases)
            if alias in aliases:
                errors.append({'path': f'{at}.alias', 'message': f'El alias «{alias}» está repetido en la suite'})
            for problem in core.validate_enrichment(step.get('enrich') or [], aliases):
                errors.append({'path': f'{at}.enrich', 'message': problem})
            aliases.append(alias)
    return {'valid': not errors, 'errors': errors, 'warnings': warnings}


def spec_digest(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- ltw.spec_bundle/1: Especificación
# (Historias de usuario + Casos de prueba como documento de planificación) — protocolo propio, separado del de
# arriba: ese es para casos EJECUTABLES (API/UI) con aserciones; este es para el documento de planificación de
# la sección Especificación (/stories, /test-specs), exista o no todavía un Caso ejecutable detrás.

FORMAT_SPEC_BUNDLE = 'ltw.spec_bundle/1'

_SPEC_CRITERION = {'type': 'object', 'required': ['text'], 'additionalProperties': False,
                   'properties': {'text': {'type': 'string', 'minLength': 1}, 'status': {'enum': ['pending', 'met']}}}
_SPEC_STEP = {'type': 'object', 'additionalProperties': False, 'properties': {'action': {'type': 'string'}, 'expected': {'type': 'string'}}}
_SPEC_TEST_CASE = {'type': 'object', 'required': ['title'], 'additionalProperties': False, 'properties': {
    'title': {'type': 'string', 'minLength': 1, 'maxLength': 200}, 'code': {'type': 'string'}, 'preconditions': {'type': 'string'},
    'steps': {'type': 'array', 'items': _SPEC_STEP}, 'priority': {'enum': list(core.PRIORITIES)}, 'type': {'enum': list(core.TEST_CASE_TYPES)}}}
_SPEC_STORY = {'type': 'object', 'required': ['title'], 'additionalProperties': False, 'properties': {
    'title': {'type': 'string', 'minLength': 1, 'maxLength': 200}, 'code': {'type': 'string'}, 'as_a': {'type': 'string'}, 'i_want': {'type': 'string'}, 'so_that': {'type': 'string'},
    'priority': {'enum': list(core.PRIORITIES)}, 'criteria': {'type': 'array', 'items': _SPEC_CRITERION}, 'test_cases': {'type': 'array', 'items': _SPEC_TEST_CASE}}}
SPEC_BUNDLE_SCHEMA = {
    '$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': 'https://local-test-workspace/ltw.spec_bundle.1.schema.json',
    'title': 'ltw.spec_bundle/1', 'type': 'object', 'required': ['format', 'stories'], 'additionalProperties': False,
    'properties': {'format': {'const': FORMAT_SPEC_BUNDLE}, 'project': {'type': 'string'}, 'stories': {'type': 'array', 'items': _SPEC_STORY}}}


def validate_spec_bundle(bundle):
    import jsonschema
    if not isinstance(bundle, dict):
        return {'valid': False, 'errors': [{'path': '$', 'message': 'El bundle debe ser un objeto JSON'}]}
    errors = [{'path': _path(error), 'message': error.message[:300]}
              for error in sorted(jsonschema.Draft202012Validator(SPEC_BUNDLE_SCHEMA).iter_errors(bundle), key=lambda e: list(map(str, e.absolute_path)))]
    return {'valid': not errors, 'errors': errors}


def import_spec_bundle(bundle, project_name=None):
    """Upsert Historias de usuario y sus Casos de prueba — idempotente. Si el proyecto tiene identificador
    configurado (ver core.set_id_prefix) y el item trae `code`, el match es por `code` (único en el proyecto,
    el título puede cambiar libremente sin duplicar); si no trae `code` (proyecto sin identificador, o bundle
    viejo), cae al comportamiento de siempre: match por título — un Caso de prueba, además, por su título
    DENTRO de la Historia a la que pertenece (puede repetirse en otra Historia sin pisarla)."""
    report = validate_spec_bundle(bundle)
    if not report['valid']:
        raise SpecError(report['errors'])
    project = ensure_project(project_name or bundle.get('project'))
    pid = project['id']
    stories_out, cases_out = {}, {}
    for item in bundle['stories']:
        code = item.get('code')
        if code:
            existing = next((s for s in core.list_stories(pid) if s.get('code') == code), None)
        else:
            existing = next((s for s in core.list_stories(pid) if s['title'] == item['title']), None)
        if existing:
            story = core.update_user_story(existing['id'], item['title'], item.get('as_a', ''), item.get('i_want', ''), item.get('so_that', ''),
                                           existing.get('feature_id'), item.get('priority', 'medium'), item.get('criteria', []), existing.get('status'))
        else:
            story = core.create_user_story(item['title'], pid, item.get('as_a', ''), item.get('i_want', ''), item.get('so_that', ''),
                                           None, item.get('priority', 'medium'), item.get('criteria', []), source='agent')
        stories_out[item['title']] = story
        for tc in item.get('test_cases', []):
            tc_code = tc.get('code')
            if tc_code:
                existing_tc = next((s for s in core.list_project_items('test_case_specs', pid) if s.get('code') == tc_code), None)
            else:
                existing_tc = next((s for s in core.list_project_items('test_case_specs', pid) if s['title'] == tc['title'] and s.get('story_id') == story['id']), None)
            if existing_tc:
                spec = core.update_test_case_spec(existing_tc['id'], tc['title'], story['id'], existing_tc.get('feature_id'), tc.get('preconditions', ''),
                                                  tc.get('steps', []), tc.get('priority', 'medium'), tc.get('type', 'functional'), existing_tc.get('linked_case_id'))
            else:
                spec = core.create_test_case_spec(tc['title'], pid, story_id=story['id'], preconditions=tc.get('preconditions', ''),
                                                  steps=tc.get('steps', []), priority=tc.get('priority', 'medium'), type=tc.get('type', 'functional'), source='agent')
            cases_out[tc['title']] = spec
    return {'project': project['name'], 'stories': stories_out, 'test_cases': cases_out}


def export_spec_bundle(project_name):
    project = next((p for p in core.list_projects() if p['name'] == project_name), None)
    if project is None:
        raise ValueError(f'Proyecto inexistente: {project_name}')
    pid = project['id']
    specs_by_story = {}
    for spec in core.list_project_items('test_case_specs', pid):
        specs_by_story.setdefault(spec.get('story_id'), []).append(spec)
    stories = []
    for story in core.list_stories(pid):
        stories.append({'title': story['title'], 'code': story.get('code', ''), 'as_a': story.get('as_a', ''), 'i_want': story.get('i_want', ''),
                        'so_that': story.get('so_that', ''), 'priority': story.get('priority', 'medium'),
                        'criteria': [{'text': c['text'], 'status': c.get('status', 'pending')} for c in story.get('criteria', [])],
                        'test_cases': [{'title': tc['title'], 'code': tc.get('code', ''), 'preconditions': tc.get('preconditions', ''),
                                        # Solo action/expected: un step puede traer type/data/mapping/technical
                                        # (ver core._clean_test_steps) para el editor interno — ese detalle
                                        # técnico no es parte de este protocolo (ltw.spec_bundle/1), que sigue
                                        # siendo solo texto libre por ahora.
                                        'steps': [{'action': s.get('action', ''), 'expected': s.get('expected', '')} for s in (tc.get('steps') or [])],
                                        'priority': tc.get('priority', 'medium'), 'type': tc.get('type', 'functional')}
                                       for tc in specs_by_story.get(story['id'], [])]})
    return {'format': FORMAT_SPEC_BUNDLE, 'project': project['name'], 'stories': stories}


# --------------------------------------------------------------------------- spec -> workspace

def _default_env_name(spec):
    return spec.get('default_environment') or (spec['environments'][0]['name'] if spec.get('environments') else None)


def _find_by_name(table, project_id, name):
    return next((i for i in core.list_project_items(table, project_id) if i.get('name') == name), None)


def import_spec(spec, project_id, overrides=None):
    """Upserts (by name) environments, cases and suites into the project. Idempotent: sending an updated spec updates in place."""
    overrides = overrides or {}
    known = [e['name'] for e in core.list_project_items('environments', project_id)]
    report = validate_spec(spec, known)
    if not report['valid']:
        raise SpecError(report['errors'])
    envs, cases, suites = {}, {}, {}
    for env in core.list_project_items('environments', project_id):
        envs[env['name']] = env
    for item in spec.get('environments', []):
        url = overrides.get('env_urls', {}).get(item['name']) or overrides.get('base_url') or item['base_url']
        existing = _find_by_name('environments', project_id, item['name'])
        auth = {'type': 'none', 'secret': '', 'env_var': '', 'header': 'X-API-Key', **(item.get('auth') or {})}
        doc = {**(existing or {}), 'name': item['name'], 'project_id': project_id, 'base_url': url.rstrip('/'), 'auth': auth,
               'variables': item.get('variables') or {}}
        envs[item['name']] = core.save('environments', doc)
    default_env = _default_env_name(spec)
    for item in spec['cases']:
        existing = _find_by_name('cases', project_id, item['name'])
        doc = {**(existing or {}), 'name': item['name'], 'type': 'api', 'project_id': project_id, 'method': item['method'], 'path': item['path'],
               'headers': item.get('headers') or {}, 'query': item.get('query') or {}, 'body': item.get('body'), 'variables': item.get('variables') or {},
               'timeout': item.get('timeout', 20), 'assertions': item.get('assertions') or [], 'extract': item.get('extract') or [],
               'tags': item.get('tags') or [], 'notes': item.get('notes', ''), 'code_hints': item.get('code_hints') or {}, 'source': 'agent'}
        doc['environment_id'] = (envs.get(item.get('environment') or default_env) or {}).get('id')
        cases[item['name']] = core.save('cases', doc)
    for item in spec.get('suites', []):
        env = envs[item.get('environment') or default_env or next(iter(envs))]
        steps = [{'case_id': cases[s['case']]['id'], 'alias': s.get('alias') or '', 'environment_id': envs[s['environment']]['id'] if s.get('environment') else None,
                  'enrich': s.get('enrich') or []} for s in item['steps']]
        existing = _find_by_name('suites', project_id, item['name'])
        suites[item['name']] = core.save_suite(item['name'], env['id'], [], project_id, id=(existing or {}).get('id'), steps=steps,
                                              on_failure=item.get('on_failure', 'continue'), retries=item.get('retries', 0),
                                              retry_delay_s=item.get('retry_delay_s', 0), variables=item.get('variables'))
    return {'environments': envs, 'cases': cases, 'suites': suites, 'warnings': report['warnings']}


def ensure_project(name):
    name = (name or AGENT_PROJECT).strip()
    found = next((p for p in core.list_projects() if p['name'] == name), None)
    if found:
        return found
    # Same as before: no built-in templates adopted (create_project's job for people), only the project.
    project = core._project_dict(v2_bridge.invoke('projects.create', {'name': name, 'description': 'Creado por el protocolo de agentes'}))
    if core.get_active_project_id() is None:
        core.set_active_project(project['id'])
    return project


# --------------------------------------------------------------------------- failures

def curl_command(method, url, headers=None, body=None, query=None):
    """Reproduction command. Redacted header values become environment variables to fill in."""
    parts = ['curl', '-sS', '-i', '-X', method]
    for key, value in (headers or {}).items():
        shown = f'${{{re.sub(r"[^A-Z0-9]", "_", key.upper())}}}' if value == '[REDACTED]' else value
        parts += ['-H', f'{key}: {shown}']
    target = url
    if query:
        from urllib.parse import urlencode
        target += ('&' if '?' in url else '?') + urlencode(query)
    if body is not None:
        parts += ['-H', 'Content-Type: application/json', '--data-raw', json.dumps(body, ensure_ascii=False)]
    parts.append(target)
    return ' '.join(part if re.fullmatch(r"[\w@%+=:,./${}-]+", part) else "'" + part.replace("'", "'\\''") + "'" for part in parts)


def describe_rule(rule):
    spec = core.ASSERTION_TYPES.get(rule.get('type'), {})
    detail = ' '.join(str(json.dumps(rule[k], ensure_ascii=False))[:80] for k in ('path', 'name', 'expected') if rule.get(k) not in (None, ''))
    if rule.get('type') == 'json_schema':
        detail = 'el schema esperado'
    if rule.get('type') == 'json_matches':
        detail = f'(ignorando {", ".join(rule.get("ignore") or []) or "nada"})'
    return f'{spec.get("label", rule.get("type"))} {detail}'.strip()


def _kind(run):
    if run['status'] == 'error':
        text = (run.get('error') or '').lower()
        if 'variables sin resolver' in text:
            return 'unresolved_variable'
        if 'enriquecimiento' in text:
            return 'enrichment'
        if run.get('network_error') or any(w in text for w in ('connect', 'timed out', 'timeout', 'refused', 'getaddrinfo', 'ssl')):
            return 'connection'
        return 'error'
    if any(not a['passed'] for a in run.get('assertions', [])):
        return 'assertion'
    return 'extraction' if run.get('error') else 'assertion'


def _diagnose(run, kind, case_name=None):
    status = run.get('http_status')
    body = (run.get('response') or {}).get('body', '')
    hints, category = [], 'unknown'
    if kind == 'connection':
        category, hints = 'network', ['El servicio no respondió: ¿está levantado y escuchando en esa URL/puerto?', 'Revisa base_url del ambiente y que el servicio arranque sin errores.']
    elif kind == 'unresolved_variable':
        category, hints = 'test_setup', ['Falta un dato de la prueba (variable). No es un fallo del servicio: define la variable en el caso, el ambiente o la suite.']
    elif kind == 'enrichment':
        category, hints = 'flow', ['Un paso anterior no devolvió lo que este paso necesita: el servicio previo cambió su respuesta o falló antes.']
    elif status in (401, 403):
        category, hints = 'auth', ['El servicio rechazó las credenciales: revisa que el secreto/token del ambiente sea válido y que el endpoint requiera ese esquema.']
    elif status == 404:
        category, hints = 'not_found', ['La ruta o el recurso no existe: ¿cambió la ruta, falta registrar el endpoint o el dato de prueba?']
    elif status in (400, 422):
        category, hints = 'validation', ['El servicio rechazó la entrada: compara el body enviado con lo que valida el endpoint (campos obligatorios, tipos).']
    elif status and status >= 500:
        category, hints = 'server_error', ['Error interno del servicio: busca la excepción en sus logs en el momento de la ejecución.']
        if re.search(r'traceback|exception|stack|at .+\(.+:\d+\)', body, re.I):
            hints.append('La respuesta incluye una traza: úsala para ubicar el archivo y la línea.')
    elif kind == 'assertion':
        kinds = {a['rule']['type'] for a in run.get('assertions', []) if not a['passed']}
        if kinds & {'json_schema', 'json_type', 'json_exists', 'json_matches'}:
            category, hints = 'contract_mismatch', ['La respuesta cambió de forma respecto a lo esperado (campos/tipos): ¿cambio intencional del contrato o regresión?']
        else:
            category, hints = 'data_mismatch', ['La respuesta es válida pero con valores distintos a los esperados.']
    # Un caso auto-explorado guarda un ID real capturado al momento de explorar (no un placeholder): si ese
    # dato se borra o cambia en el servicio, el caso empieza a fallar por sí solo — antes de asumir una
    # regresión real, vale la pena saber que esta categoría de caso es la más propensa a quedar obsoleta.
    if case_name and case_name.startswith('[auto-explorado]') and category in ('not_found', 'validation'):
        hints.append('Este caso es auto-explorado: el ID que usa se capturó de un dato real al momento de explorar. '
                      'Si ese registro ya no existe o cambió en el servicio, el caso queda obsoleto por sí solo — '
                      'antes de tratarlo como una regresión, confirma que el dato de origen siga vigente.')
    return {'category': category, 'hints': hints, 'heuristic': True}


def _match_operation(run):
    """The contract operation behind this run's request (method + templated path), if an imported module declares one."""
    request = run.get('request') or {}
    if not request:
        return None
    path = urlsplit(request.get('url', '')).path
    for module in core.list_project_items('modules', run.get('project_id')):
        for operation in module.get('operations', []):
            from .observer import _template_regex
            if operation['method'] == request.get('method') and _template_regex(operation['path']).match(path):
                return module, operation
    return None


def _contract_hint(run):
    match = _match_operation(run)
    if not match:
        return None
    module, operation = match
    status = str(run.get('http_status') or '')
    codes = [c for c in operation.get('responses', {}) if str(c).startswith('2')]
    schema = core.operation_response_schema(operation, status if status in {str(c) for c in operation.get('responses', {})} else (codes[0] if codes else '200'))
    return {'module': module.get('name'), 'operation': f'{operation["method"]} {operation["path"]}', 'summary': operation.get('summary', ''),
            'declared_status_codes': sorted(str(c) for c in operation.get('responses', {})), 'expected_response_schema': schema}


def _corrected_request_example(run, category):
    """Query/body the contract declares for this operation, merged on top of what was actually sent — only fills
    in what's missing, never overwrites a sent value, never guesses business values (same placeholders «Probar»
    already uses: example/default/enum from the schema, else a typed placeholder). Only offered for a rejected-
    request diagnosis (validation): for auth/not_found/server_error a "corrected" request wouldn't mean anything,
    and for a passing contract match it would have nothing to add."""
    if category != 'validation':
        return None
    match = _match_operation(run)
    if not match:
        return None
    _, operation = match
    sample = core.sample_request_for_operation(operation)
    request = run.get('request') or {}
    sent_query, sent_body = request.get('query') or {}, request.get('body')
    query = {**sample['query'], **sent_query}
    body = sent_body
    if sample['body'] is not None:
        body = {**sample['body'], **sent_body} if isinstance(sent_body, dict) else (sample['body'] if sent_body is None else sent_body)
    if query == sent_query and body == sent_body:
        return None  # the contract doesn't require anything beyond what was already sent
    return {'query': query, 'body': body}


def _observed_drift(run):
    from . import observer
    request = run.get('request') or {}
    env = core.get('environments', run.get('environment_id')) or {}
    if not request or not env:
        return []
    template = observer.normalize_path(urlsplit(request.get('url', '')).path)
    doc = core.get('interfaces', observer.interface_id(run.get('project_id'), env.get('name', ''), request.get('method', ''), template))
    return [{'kind': d['kind'], 'where': d['where'], 'detail': d['detail'], 'times': d['count']} for d in (doc or {}).get('drift', [])[:5]]


def _body_excerpt(text):
    try:
        parsed = json.loads(text)
        shown = json.dumps(parsed, ensure_ascii=False)
        return parsed if len(shown) <= BODY_EXCERPT else shown[:BODY_EXCERPT] + '…[truncado]'
    except (TypeError, ValueError):
        return (text or '')[:BODY_EXCERPT] + ('…[truncado]' if len(text or '') > BODY_EXCERPT else '')


def failure_from_run(run, suite_run=None, rerun_command=None):
    """One self-contained, agent-ready description of why a run failed. `ltw.failure/1`."""
    snapshot = run.get('case_snapshot') or {}
    request, response = run.get('request') or {}, run.get('response') or {}
    kind = _kind(run)
    env = core.get('environments', run.get('environment_id')) or {}
    failing = [{'assertion': describe_rule(a['rule']), 'rule': a['rule'], 'actual': a['actual']} for a in run.get('assertions', []) if not a['passed']]
    passing = sum(1 for a in run.get('assertions', []) if a['passed'])
    status = run.get('http_status')
    label = f'{snapshot.get("method", request.get("method", "?"))} {snapshot.get("path", request.get("url", ""))}'
    name = run.get('case_name') or snapshot.get('name') or ''
    title = (label if (not name or name.startswith(label)) else f'{name}: {label}') + ' → ' + (str(status) if status else 'sin respuesta')
    goal_rules = [describe_rule(r) for r in snapshot.get('assertions', [])]
    diagnosis = _diagnose(run, kind, name)
    previous, step = [], None
    if suite_run:
        for index, entry in enumerate(suite_run.get('case_runs', [])):
            if entry.get('run_id') == run['id']:
                step = {'suite': suite_run.get('suite_name'), 'index': index + 1, 'alias': entry.get('alias')}
                break
            previous.append({'alias': entry.get('alias'), 'case': entry.get('case_name'), 'status': entry.get('status'), 'environment': entry.get('environment')})
    failure = {
        'format': FORMAT_FAILURE, 'id': run['id'], 'at': run.get('finished_at') or run.get('started_at'), 'kind': kind, 'title': title,
        'case': {'name': run.get('case_name') or snapshot.get('name'), 'method': snapshot.get('method'), 'path': snapshot.get('path'),
                 'tags': snapshot.get('tags') or [], 'notes': snapshot.get('notes') or ''},
        'suite_step': step, 'previous_steps': previous,
        'environment': {'name': env.get('name'), 'base_url': env.get('base_url')},
        'request': {'method': request.get('method'), 'url': request.get('url'), 'headers': request.get('headers') or {},
                    'query': request.get('query') or {}, 'body': request.get('body')} if request else None,
        'enrichment_applied': run.get('enriched') or [],
        'expected': {'rules': goal_rules, 'failed': failing, 'passed_count': passing},
        'response': {'status': status, 'duration_ms': run.get('duration_ms'), 'headers': response.get('headers') or {},
                     'body': _body_excerpt(response.get('body', ''))} if response else None,
        'error': run.get('error'),
        'diagnosis': diagnosis,
        'where_to_look': {'code_hints': snapshot.get('code_hints') or {}, 'contract': _contract_hint(run), 'observed_drift': _observed_drift(run)},
        'corrected_request_example': _corrected_request_example(run, diagnosis['category']),
        'repro': {'curl': curl_command(request['method'], request['url'], request.get('headers'), request.get('body'), request.get('query')) if request else None,
                  'ltw': rerun_command},
        'fix_goal': 'Hacer que la prueba pase sin debilitar sus aserciones: ' + ('; '.join(goal_rules) if goal_rules else 'la petición debe responder correctamente') + '.',
    }
    failure['brief_markdown'] = brief_markdown(failure)
    return failure


def brief_markdown(f):
    """The same failure as a ready-to-paste brief for an agent (or a person)."""
    lines = [f'# Fallo de prueba: {f["title"]}', '', f'`{f["format"]}` · run `{f["id"]}` · tipo **{f["kind"]}** · diagnóstico (heurístico): **{f["diagnosis"]["category"]}**', '',
             '## Objetivo', f['fix_goal'], '']
    if f.get('suite_step'):
        lines += [f'Paso {f["suite_step"]["index"]} («{f["suite_step"]["alias"]}») de la suite «{f["suite_step"]["suite"]}». Pasos previos: ' +
                  (', '.join(f'{p["alias"]}={p["status"]}' for p in f['previous_steps']) or 'ninguno') + '.', '']
    if f.get('request'):
        lines += ['## Qué se envió', '```http', f'{f["request"]["method"]} {f["request"]["url"]}']
        lines += [f'{k}: {v}' for k, v in (f['request']['headers'] or {}).items()]
        if f['request'].get('body') is not None:
            lines += ['', json.dumps(f['request']['body'], indent=2, ensure_ascii=False)]
        lines += ['```', '']
        if f['enrichment_applied']:
            lines += ['Enriquecimiento aplicado: ' + '; '.join(f['enrichment_applied']), '']
    lines += ['## Esperado vs obtenido']
    for item in f['expected']['failed']:
        lines.append(f'- ✗ {item["assertion"]} → obtenido: `{json.dumps(item["actual"], ensure_ascii=False)[:300]}`')
    if not f['expected']['failed'] and f.get('error'):
        lines.append(f'- ✗ {f["error"]}')
    lines += [f'- ({f["expected"]["passed_count"]} aserción(es) sí pasaron)', '']
    if f.get('response'):
        body = f['response']['body']
        lines += [f'## Respuesta recibida (HTTP {f["response"]["status"]}, {f["response"]["duration_ms"]} ms)', '```json',
                  body if isinstance(body, str) else json.dumps(body, indent=2, ensure_ascii=False), '```', '']
    lines += ['## Diagnóstico (heurístico, no definitivo)'] + [f'- {h}' for h in f['diagnosis']['hints']] + ['']
    if f.get('corrected_request_example'):
        ex = f['corrected_request_example']
        lines += ['## Ejemplo de petición corregida',
                   'Según el contrato, para esta operación falta(n) en la petición enviada. Query/body completados con lo que declara el contrato '
                   '(`example`/`default`/`enum` si los hay, si no un valor de relleno según el tipo) — **no son valores de negocio reales**: '
                   'reemplaza los que correspondan (ids, nombres) antes de reenviar.', '```json',
                   json.dumps({k: v for k, v in ex.items() if v}, indent=2, ensure_ascii=False), '```', '']
    where = f['where_to_look']
    lines += ['## Dónde mirar']
    hints = where.get('code_hints') or {}
    if hints:
        lines += [f'- Pista del autor de la prueba: {json.dumps(hints, ensure_ascii=False)}']
    if where.get('contract'):
        c = where['contract']
        lines += [f'- Contrato: componente «{c["module"]}», operación `{c["operation"]}` ({c["summary"]}); códigos declarados: {", ".join(c["declared_status_codes"])}']
    for drift in where.get('observed_drift') or []:
        lines += [f'- Cambio observado en el tráfico: {drift["kind"]} — {drift["detail"]} ({drift["times"]} veces)']
    if not hints and not where.get('contract') and not where.get('observed_drift'):
        lines += [f'- Sin pistas de código en la especificación: busca el handler de `{f["case"]["method"]} {f["case"]["path"]}` en el servicio «{f["environment"]["name"]}».']
    lines += ['', '## Cómo reproducir']
    if f['repro'].get('curl'):
        lines += ['```bash', f['repro']['curl'], '```']
    if f['repro'].get('ltw'):
        lines += ['```bash', f['repro']['ltw'], '```']
    lines += ['', '## Reglas', '- Corrige el **servicio**; no debilites ni borres las aserciones para que pase, salvo que el contrato haya cambiado a propósito (en ese caso dilo explícitamente).',
              '- Después de corregir, vuelve a ejecutar el comando de arriba y confirma que el caso pasa.']
    return '\n'.join(lines)


# --------------------------------------------------------------------------- running a spec

def _as_agent(capability_id, payload, *, project_id):
    return v2_bridge.invoke(capability_id, payload, project_id=project_id, actor=v2_bridge.AGENT_ACTOR)


def run_spec(spec, project_name=None, overrides=None, only=None, ltw_command=None):
    """Imports the spec and runs it (suites, then cases that belong to no suite). Returns an `ltw.report/1` dict."""
    started = time.perf_counter()
    project = ensure_project(project_name or spec.get('project'))
    imported = import_spec(spec, project['id'], overrides)
    cases, suites = imported['cases'], imported['suites']
    only = set(only or [])
    in_suite = {s['case'] for item in spec.get('suites', []) for s in item['steps']}
    results, failures = [], []

    def collect(run_id, suite_run=None, alias=None):
        run = core.get('runs', run_id)
        if run is None:
            return
        results.append({'case': run.get('case_name'), 'alias': alias, 'status': run['status'], 'http_status': run.get('http_status'),
                        'duration_ms': run.get('duration_ms'), 'environment': (core.get('environments', run.get('environment_id')) or {}).get('name'),
                        'suite': suite_run.get('suite_name') if suite_run else None, 'run_id': run_id})
        if run['status'] != 'passed':
            failures.append(failure_from_run(run, suite_run, ltw_command))

    for item in spec.get('suites', []):
        if only and not {s['case'] for s in item['steps']} & only:
            continue
        finished = run_to_end(_as_agent, 'WORKFLOW', suites[item['name']]['id'], project_id=project['id'],
                              trigger='AGENT')
        suite_run = core.get('runs', finished['id'])
        for entry in suite_run['case_runs']:
            if entry.get('run_id'):
                collect(entry['run_id'], suite_run, entry.get('alias'))
            else:
                results.append({'case': entry.get('case_name') or entry.get('alias'), 'alias': entry.get('alias'), 'status': entry['status'], 'suite': suite_run['suite_name'],
                                'http_status': None, 'duration_ms': None, 'environment': None, 'run_id': None})
    default_env = _default_env_name(spec)
    for item in spec['cases']:
        if item['name'] in in_suite or (only and item['name'] not in only):
            continue
        env = imported['environments'].get(item.get('environment') or default_env)
        if env is None:
            raise SpecError([{'path': '$.cases', 'message': f'El caso «{item["name"]}» no tiene ambiente: define environment o default_environment'}])
        run = core.execute_api(cases[item['name']], env, meta={'executed_by': 'agent'})
        collect(run['id'])
    counts = {s: sum(1 for r in results if r['status'] == s) for s in ('passed', 'failed', 'error')}
    report = {'format': FORMAT_REPORT, 'generated_at': core.now(), 'tool': {'name': 'local-test-workspace', 'version': core.VERSION},
              'spec': {'name': spec.get('name'), 'digest': spec_digest(spec)}, 'project': project['name'],
              'summary': {'status': 'passed' if results and not failures else 'failed', 'total': len(results), **counts,
                          'duration_ms': round((time.perf_counter() - started) * 1000, 1)},
              'results': results, 'failures': failures, 'warnings': imported['warnings']}
    return report


def report_junit(report):
    """JUnit XML for CI dashboards."""
    summary = report['summary']
    suite = ET.Element('testsuite', name=report['spec'].get('name') or 'ltw', tests=str(summary['total']), failures=str(summary['failed']),
                       errors=str(summary['error']), time=str(round(summary['duration_ms'] / 1000, 3)))
    failed = {f['id']: f for f in report['failures']}
    for result in report['results']:
        case = ET.SubElement(suite, 'testcase', name=result['case'] or '?', classname=result.get('suite') or 'cases', time=str(round((result.get('duration_ms') or 0) / 1000, 3)))
        failure = failed.get(result.get('run_id'))
        if result['status'] == 'passed':
            continue
        node = ET.SubElement(case, 'error' if result['status'] == 'error' else 'failure', message=(failure or {}).get('title', result['status']))
        node.text = (failure or {}).get('brief_markdown', result['status'])
    return ET.tostring(suite, encoding='unicode', xml_declaration=True)


# --------------------------------------------------------------------------- failures of stored runs (UI / API)

def failure_for_run_id(run_id):
    run = core.get('runs', run_id)
    if run is None or run.get('type') not in ('api', 'ui'):
        raise ValueError('Ejecución inexistente o sin detalle de petición')
    suite_run = None
    if run.get('suite_id'):
        suite_run = next((r for r in core.list_items('runs') if r.get('type') == 'suite' and any(e.get('run_id') == run_id for e in r.get('case_runs', []))), None)
    return failure_from_run(run, suite_run)


# --------------------------------------------------------------------------- API token

def agent_token():
    """Token for the local HTTP API: LTW_AGENT_TOKEN, or one generated once and kept in the workspace."""
    import os
    token = os.environ.get('LTW_AGENT_TOKEN') or core.get_setting('agent_token')
    if not token:
        token = _secrets.token_urlsafe(24)
        core.set_setting('agent_token', token)
    return token


def rotate_agent_token():
    token = _secrets.token_urlsafe(24)
    core.set_setting('agent_token', token)
    return token


def check_token(header_value):
    expected = agent_token()
    supplied = (header_value or '').removeprefix('Bearer ').strip()
    return bool(supplied) and hmac.compare_digest(supplied.encode(), expected.encode())


AGENT_MAX_BODY_BYTES = 5 * 1024 * 1024   # mismo límite que el tap del Observador (app/observer.py)
AGENT_RATE_LIMIT_ATTEMPTS = 10            # intentos de token fallidos...
AGENT_RATE_LIMIT_WINDOW_S = 60            # ...permitidos por IP en esta ventana, antes de bloquear con 429

_agent_failed_attempts = {}   # ip -> [timestamps de intentos de token fallidos], solo en memoria de este proceso


def _agent_rate_limited(peer):
    now = time.time()
    attempts = [t for t in _agent_failed_attempts.get(peer, []) if now - t < AGENT_RATE_LIMIT_WINDOW_S]
    _agent_failed_attempts[peer] = attempts
    return len(attempts) >= AGENT_RATE_LIMIT_ATTEMPTS


def _agent_record_failed_attempt(peer):
    _agent_failed_attempts.setdefault(peer, []).append(time.time())


def register_api(app):
    """Mounts /agent/v1/* on the NiceGUI (FastAPI) app. Loopback only + bearer token: a web page cannot call it."""
    from fastapi import Header, HTTPException, Request
    from fastapi.responses import JSONResponse, PlainTextResponse
    from starlette.concurrency import run_in_threadpool

    def guard(request: Request, authorization):
        peer = request.client.host if request.client else ''
        host = (request.headers.get('host') or '').split(':')[0]
        # Dos chequeos distintos, los dos deben pasar: `peer` es la IP real del socket (lo que de verdad
        # evita que alguien no-local entre, aunque mande cualquier Host); el header Host además bloquea el
        # acceso estilo DNS-rebinding (un navegador en la máquina, pero resolviendo un dominio ajeno).
        if peer not in ('127.0.0.1', '::1') or host not in ('127.0.0.1', 'localhost', '[::1]'):
            raise HTTPException(403, 'Solo se acepta acceso local')
        if _agent_rate_limited(peer):
            raise HTTPException(429, 'Demasiados intentos de token fallidos — esperá un minuto')
        if not check_token(authorization):
            _agent_record_failed_attempt(peer)
            raise HTTPException(401, 'Falta el token: cabecera Authorization: Bearer <token> (mostrado en el espacio de trabajo → Agente)')

    async def _read_json_body(request: Request):
        declared = request.headers.get('content-length')
        if declared is not None and int(declared) > AGENT_MAX_BODY_BYTES:
            raise HTTPException(413, f'La spec supera el límite de {AGENT_MAX_BODY_BYTES // (1024 * 1024)} MB')
        body = await request.body()
        if len(body) > AGENT_MAX_BODY_BYTES:
            raise HTTPException(413, f'La spec supera el límite de {AGENT_MAX_BODY_BYTES // (1024 * 1024)} MB')
        return json.loads(body)

    @app.get('/agent/v1/schema')
    def schema():
        return JSONResponse(SPEC_SCHEMA)

    @app.post('/agent/v1/validate')
    async def validate(request: Request, authorization: str = Header(None)):
        guard(request, authorization)
        return JSONResponse(validate_spec(await _read_json_body(request)))

    @app.post('/agent/v1/run')
    async def run(request: Request, authorization: str = Header(None)):
        guard(request, authorization)
        spec = await _read_json_body(request)
        overrides = {'base_url': request.query_params.get('base_url')} if request.query_params.get('base_url') else None
        try:
            # run_spec es síncrono y puede tardar (una suite larga, timeouts de hasta 300s por paso) — en el
            # threadpool para no bloquear el único event loop de la interfaz mientras corre.
            return JSONResponse(await run_in_threadpool(run_spec, spec, overrides=overrides, ltw_command=None))
        except SpecError as exc:
            return JSONResponse({'format': FORMAT_REPORT, 'summary': {'status': 'invalid_spec'}, 'errors': exc.errors}, status_code=422)

    @app.get('/agent/v1/failures/{run_id}')
    def failure(run_id: str, request: Request, format: str = 'json', authorization: str = Header(None)):
        guard(request, authorization)
        try:
            item = failure_for_run_id(run_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        return PlainTextResponse(item['brief_markdown']) if format == 'md' else JSONResponse(item)

    @app.get('/agent/v1/specs/schema')
    def specs_schema():
        return JSONResponse(SPEC_BUNDLE_SCHEMA)

    @app.post('/agent/v1/specs/import')
    async def specs_import(request: Request, authorization: str = Header(None)):
        guard(request, authorization)
        bundle = await request.json()
        try:
            result = import_spec_bundle(bundle, request.query_params.get('project'))
        except SpecError as exc:
            return JSONResponse({'format': FORMAT_SPEC_BUNDLE, 'valid': False, 'errors': exc.errors}, status_code=422)
        return JSONResponse({'format': FORMAT_SPEC_BUNDLE, 'project': result['project'],
                             'stories': [{'code': s.get('code', ''), 'title': s['title']} for s in result['stories'].values()],
                             'test_cases': [{'code': s.get('code', ''), 'title': s['title']} for s in result['test_cases'].values()]})

    @app.get('/agent/v1/specs/export')
    def specs_export(project: str, request: Request, authorization: str = Header(None)):
        guard(request, authorization)
        try:
            return JSONResponse(export_spec_bundle(project))
        except ValueError as exc:
            raise HTTPException(404, str(exc))


# --------------------------------------------------------------------------- command line

HELP = """Uso:
  python run.py --validate spec.json                 valida (sale 0 si es válida, 2 si no)
  python run.py --run spec.json [opciones]           importa y ejecuta; sale 0 si todo pasa, 1 si hay fallos, 2 si la spec es inválida
  python run.py --schema                             imprime el JSON Schema de ltw.spec/1
Opciones de --run:
  --report out.json     informe ltw.report/1 (con un ltw.failure/1 por fallo)     --md out.md      briefs de fallos en Markdown
  --junit out.xml       JUnit XML para CI                                          --base-url URL   reemplaza la URL de todos los ambientes
  --only-failed r.json  re-ejecuta solo lo que falló en un informe anterior        --persist        guarda en el workspace compartido (si no, base temporal)
  --project NOMBRE      proyecto destino con --persist (por defecto «Agente»)
"""


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except OSError as exc:
        raise SystemExit(f'No se pudo leer {path}: {exc}')
    except ValueError as exc:
        raise SystemExit(f'{path} no es JSON válido: {exc}')


def cli(argv):
    """Entry point used by `python run.py --run ...`. Returns the process exit code."""
    args = list(argv)

    def take(flag, default=None):
        if flag in args:
            index = args.index(flag)
            value = args[index + 1] if index + 1 < len(args) else default
            del args[index:index + 2]
            return value
        return default
    if '--schema' in args:
        print(json.dumps(SPEC_SCHEMA, indent=2, ensure_ascii=False))
        return 0
    validate_path, run_path = take('--validate'), take('--run')
    report_path, md_path, junit_path = take('--report'), take('--md'), take('--junit')
    base_url, previous, project = take('--base-url'), take('--only-failed'), take('--project')
    persist = '--persist' in args
    if not (validate_path or run_path):
        print(HELP)
        return 2
    spec = _read_json(validate_path or run_path)
    if validate_path:
        result = validate_spec(spec)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result['valid'] else 2
    temp = None
    if not persist:
        temp = Path(tempfile.mkdtemp(prefix='ltw-'))
        core.ROOT, core.DB, core.ARTIFACTS = temp, temp / 'workspace.sqlite3', temp / 'evidence'
    try:
        only = [f['case']['name'] for f in _read_json(previous).get('failures', [])] if previous else None
        command = f'python run.py --run {run_path}' + (f' --base-url {base_url}' if base_url else '')
        try:
            report = run_spec(spec, project_name=project, overrides={'base_url': base_url} if base_url else None, only=only, ltw_command=command)
        except SpecError as exc:
            print(json.dumps({'valid': False, 'errors': exc.errors}, indent=2, ensure_ascii=False), file=sys.stderr)
            return 2
        if report_path:
            Path(report_path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        if md_path:
            Path(md_path).write_text('\n\n---\n\n'.join(f['brief_markdown'] for f in report['failures']) or '# Sin fallos\n', encoding='utf-8')
        if junit_path:
            Path(junit_path).write_text(report_junit(report), encoding='utf-8')
        s = report['summary']
        print(f'{s["status"].upper()}: {s["passed"]} pasaron, {s["failed"]} fallaron, {s["error"]} con error ({s["total"]} en total, {s["duration_ms"]} ms)')
        for failure in report['failures']:
            print(f'  ✗ {failure["title"]}  [{failure["diagnosis"]["category"]}]')
        return 0 if s['status'] == 'passed' else 1
    finally:
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)
