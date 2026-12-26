"""Why a run failed, self-contained and agent-ready (`ltw.failure/1`, AGENTS.md): what was sent, what was expected,
what came back, a heuristic diagnosis, where to look and how to reproduce — plus the same as a ready-to-paste brief.
Built from the entry's view (record_view); what lives in other modules (the environment, the contract operations,
the observed traffic) arrives through `FailurePorts`."""
from __future__ import annotations

import json
import re
from typing import Protocol
from urllib.parse import urlencode, urlsplit

from . import ui_failure

FORMAT = 'ltw.failure/1'
BODY_EXCERPT = 4000


class FailurePorts(Protocol):
    def rule_label(self, rule_type: str) -> str: ...

    def environment(self, environment_id: str | None) -> dict:
        """{name, base_url} or {}."""

    def operations(self, project_id: str) -> list[tuple[dict, dict]]:
        """(component, operation) of every component of the project, each operation {method, path, responses…}."""

    def path_matches(self, template: str, path: str) -> bool: ...

    def response_schema(self, operation: dict, status: str): ...

    def sample_request(self, operation: dict) -> dict:
        """{query, body} the contract declares for the operation."""

    def observed_drift(self, project_id: str, environment_name: str, method: str, path: str) -> list[dict]:
        """The drift observed in the traffic of that interface: [{kind, where, detail, count}]."""


def curl_command(method, url, headers=None, body=None, query=None, follow_redirects=False, insecure=False,
                 body_mode='json', client_certificate=False, proxy='') -> str:
    """Reproduction command. Redacted header values become environment variables to fill in; the environment's
    client certificate and proxy, as placeholders to fill in too."""
    parts = ['curl', '-sS', '-i', *(['-L'] if follow_redirects else []), *(['-k'] if insecure else []),
             *(['--cert', '${CLIENT_CERT}', '--key', '${CLIENT_KEY}'] if client_certificate else []),
             *(['--proxy', proxy, '--proxy-user', '${PROXY_USER}'] if proxy else []), '-X', method]
    for key, value in (headers or {}).items():
        shown = f'${{{re.sub(r"[^A-Z0-9]", "_", key.upper())}}}' if value == '[REDACTED]' else value
        parts += ['-H', f'{key}: {shown}']
    target = url
    if query:
        target += ('&' if '?' in url else '?') + urlencode(query)
    if body is not None and body_mode in ('text', 'xml'):
        has_type = any(k.lower() == 'content-type' for k in (headers or {}))
        parts += ([] if has_type else ['-H', 'Content-Type: ' + ('application/xml' if body_mode == 'xml' else 'text/plain')])
        parts += ['--data-raw', str(body)]
    elif body is not None and body_mode == 'form':
        for key, value in body.items():
            parts += ['--data-urlencode', f'{key}={value}']
    elif body is not None and body_mode == 'multipart':
        for part in body:
            parts += ['-F', f'{part["name"]}=@{part["filename"]}' if part.get('filename') else f'{part["name"]}={part.get("value", "")}']
    elif body is not None and body_mode != 'none':     # json and graphql
        parts += ['-H', 'Content-Type: application/json', '--data-raw', json.dumps(body, ensure_ascii=False)]
    parts.append(target)
    return ' '.join(part if re.fullmatch(r"[\w@%+=:,./${}-]+", part) else "'" + part.replace("'", "'\\''") + "'"
                    for part in parts)


def describe_rule(rule: dict, ports: FailurePorts) -> str:
    detail = ' '.join(str(json.dumps(rule[k], ensure_ascii=False))[:80] for k in ('path', 'name', 'expected')
                      if rule.get(k) not in (None, ''))
    if rule.get('type') == 'json_schema':
        detail = 'el schema esperado'
    if rule.get('type') == 'json_matches':
        detail = f'(ignorando {", ".join(rule.get("ignore") or []) or "nada"})'
    return f'{ports.rule_label(rule.get("type"))} {detail}'.strip()


def kind_of(view: dict) -> str:
    if view['status'] == 'error':
        text = (view['error'] or '').lower()
        if 'variables sin resolver' in text:
            return 'unresolved_variable'
        if 'enriquecimiento' in text:
            return 'enrichment'
        if view['network_error'] or any(w in text for w in ('connect', 'timed out', 'timeout', 'refused',
                                                             'getaddrinfo', 'ssl')):
            return 'connection'
        return 'error'
    if any(not a['passed'] for a in view['assertions']):
        return 'assertion'
    return 'extraction' if view['error'] else 'assertion'


def diagnose(view: dict, kind: str, case_name: str | None = None) -> dict:
    status = view['http_status']
    body = (view['response'] or {}).get('body', '')
    hints, category = [], 'unknown'
    if kind == 'connection':
        category, hints = 'network', ['El servicio no respondió: ¿está levantado y escuchando en esa URL/puerto?',
                                      'Revisa base_url del ambiente y que el servicio arranque sin errores.']
    elif kind == 'unresolved_variable':
        category, hints = 'test_setup', ['Falta un dato de la prueba (variable). No es un fallo del servicio: define la '
                                         'variable en el caso, el ambiente o la suite.']
    elif kind == 'enrichment':
        category, hints = 'flow', ['Un paso anterior no devolvió lo que este paso necesita: el servicio previo cambió '
                                   'su respuesta o falló antes.']
    elif status in (401, 403):
        category, hints = 'auth', ['El servicio rechazó las credenciales: revisa que el secreto/token del ambiente sea '
                                   'válido y que el endpoint requiera ese esquema.']
    elif status == 404:
        category, hints = 'not_found', ['La ruta o el recurso no existe: ¿cambió la ruta, falta registrar el endpoint o '
                                        'el dato de prueba?']
    elif status in (400, 422):
        category, hints = 'validation', ['El servicio rechazó la entrada: compara el body enviado con lo que valida el '
                                         'endpoint (campos obligatorios, tipos).']
    elif status and status >= 500:
        category, hints = 'server_error', ['Error interno del servicio: busca la excepción en sus logs en el momento de '
                                           'la ejecución.']
        if re.search(r'traceback|exception|stack|at .+\(.+:\d+\)', body, re.I):
            hints.append('La respuesta incluye una traza: úsala para ubicar el archivo y la línea.')
    elif kind == 'assertion':
        kinds = {a['rule']['type'] for a in view['assertions'] if not a['passed']}
        if kinds & {'json_schema', 'json_type', 'json_exists', 'json_matches'}:
            category, hints = 'contract_mismatch', ['La respuesta cambió de forma respecto a lo esperado '
                                                    '(campos/tipos): ¿cambio intencional del contrato o regresión?']
        else:
            category, hints = 'data_mismatch', ['La respuesta es válida pero con valores distintos a los esperados.']
    # An auto-explored case keeps a real id captured when it was explored: when that record goes away in the
    # service, the case starts failing on its own — worth knowing before assuming a regression.
    if case_name and case_name.startswith('[auto-explorado]') and category in ('not_found', 'validation'):
        hints.append('Este caso es auto-explorado: el ID que usa se capturó de un dato real al momento de explorar. '
                     'Si ese registro ya no existe o cambió en el servicio, el caso queda obsoleto por sí solo — '
                     'antes de tratarlo como una regresión, confirma que el dato de origen siga vigente.')
    return {'category': category, 'hints': hints, 'heuristic': True}


def _operation(view: dict, ports: FailurePorts):
    """The contract operation behind the request (method + templated path), if a component of the project has one."""
    request = view['request'] or {}
    if not request:
        return None
    path = urlsplit(request.get('url', '')).path
    for component, operation in ports.operations(view['project_id']):
        if operation['method'] == request.get('method') and ports.path_matches(operation['path'], path):
            return component, operation
    return None


def _contract_hint(view: dict, ports: FailurePorts):
    match = _operation(view, ports)
    if not match:
        return None
    component, operation = match
    status = str(view['http_status'] or '')
    responses = operation.get('responses', {})
    codes = [c for c in responses if str(c).startswith('2')]
    declared = {str(c) for c in responses}
    schema = ports.response_schema(operation, status if status in declared else (codes[0] if codes else '200'))
    return {'module': component.get('name'), 'operation': f'{operation["method"]} {operation["path"]}',
            'summary': operation.get('summary', ''), 'declared_status_codes': sorted(str(c) for c in responses),
            'expected_response_schema': schema}


def _corrected_request_example(view: dict, category: str, ports: FailurePorts):
    """Query/body the contract declares, merged over what was sent: only fills in what is missing, never overwrites
    a sent value, never guesses business values. Only for a rejected request (validation)."""
    if category != 'validation':
        return None
    match = _operation(view, ports)
    if not match:
        return None
    sample = ports.sample_request(match[1])
    request = view['request'] or {}
    sent_query, sent_body = request.get('query') or {}, request.get('body')
    query = {**sample['query'], **sent_query}
    body = sent_body
    if sample['body'] is not None:
        body = {**sample['body'], **sent_body} if isinstance(sent_body, dict) else \
            (sample['body'] if sent_body is None else sent_body)
    if query == sent_query and body == sent_body:
        return None
    return {'query': query, 'body': body}


def _observed_drift(view: dict, ports: FailurePorts) -> list[dict]:
    request = view['request'] or {}
    environment = ports.environment(view['environment_id'])
    if not request or not environment:
        return []
    drift = ports.observed_drift(view['project_id'], environment.get('name', ''), request.get('method', ''),
                                 urlsplit(request.get('url', '')).path)
    return [{'kind': d['kind'], 'where': d['where'], 'detail': d['detail'], 'times': d['count']} for d in drift[:5]]


def body_excerpt(text):
    try:
        parsed = json.loads(text)
        shown = json.dumps(parsed, ensure_ascii=False)
        return parsed if len(shown) <= BODY_EXCERPT else shown[:BODY_EXCERPT] + '…[truncado]'
    except (TypeError, ValueError):
        return (text or '')[:BODY_EXCERPT] + ('…[truncado]' if len(text or '') > BODY_EXCERPT else '')


def flow_position(view: dict, flow_run: dict | None) -> tuple[dict | None, list]:
    """Where the run sits in the flow it was a step of, and how the steps before it went."""
    previous, step = [], None
    if flow_run:
        for index, entry in enumerate(flow_run['children']):
            if entry.get('run_id') == view['id']:
                step = {'suite': flow_run['name'], 'index': index + 1, 'alias': entry.get('alias')}
                break
            previous.append({'alias': entry.get('alias'), 'case': entry.get('case_name'), 'status': entry.get('status'),
                             'environment': entry.get('environment')})
    return step, previous


def build(view: dict, ports: FailurePorts, flow_run: dict | None = None, rerun_command: str | None = None) -> dict:
    """`flow_run`: the view of the flow run this run was a step of, if any."""
    if view['kind'] == 'ui':
        return ui_failure.build(view, ports.environment(view['environment_id']), flow_position(view, flow_run),
                                rerun_command, {'format': FORMAT, 'id': view['id'],
                                                'at': view['finished_at'] or view['started_at']})
    snapshot = view['snapshot'] or {}
    request, response = view['request'] or {}, view['response'] or {}
    kind = kind_of(view)
    environment = ports.environment(view['environment_id'])
    failing = [{'assertion': describe_rule(a['rule'], ports), 'rule': a['rule'], 'actual': a['actual']}
               for a in view['assertions'] if not a['passed']]
    passing = sum(1 for a in view['assertions'] if a['passed'])
    status = view['http_status']
    label = f'{snapshot.get("method", request.get("method", "?"))} {snapshot.get("path", request.get("url", ""))}'
    name = view['name'] or snapshot.get('name') or ''
    title = (label if (not name or name.startswith(label)) else f'{name}: {label}') + ' → ' + \
        (str(status) if status else 'sin respuesta')
    goal_rules = [describe_rule(r, ports) for r in snapshot.get('assertions', [])]
    diagnosis = diagnose(view, kind, name)
    step, previous = flow_position(view, flow_run)
    failure = {
        'format': FORMAT, 'id': view['id'], 'at': view['finished_at'] or view['started_at'], 'kind': kind,
        'title': title,
        'case': {'name': view['name'] or snapshot.get('name'), 'method': snapshot.get('method'),
                 'path': snapshot.get('path'), 'tags': snapshot.get('tags') or [], 'notes': snapshot.get('notes') or ''},
        'suite_step': step, 'previous_steps': previous,
        'environment': {'name': environment.get('name'), 'base_url': environment.get('base_url')},
        'request': {'method': request.get('method'), 'url': request.get('url'), 'headers': request.get('headers') or {},
                    'query': request.get('query') or {}, 'body': request.get('body'),
                    **({'verify_tls': False} if request.get('verify_tls') is False else {}),
                    **({'auth': request['auth']} if request.get('auth') else {}),
                    **{k: request[k] for k in ('client_certificate', 'proxy') if request.get(k)}} if request else None,
        'enrichment_applied': view['enriched'],
        'expected': {'rules': goal_rules, 'failed': failing, 'passed_count': passing},
        'response': {'status': status, 'duration_ms': view['duration_ms'], 'headers': response.get('headers') or {},
                     'body': body_excerpt(response.get('body', '')),
                     'redirects': response.get('redirects') or [], 'final_url': response.get('final_url') or '',
                     'timeline': response.get('timeline') or []}
        if response else None,
        'error': view['error'] or None,
        'diagnosis': diagnosis,
        'where_to_look': {'code_hints': snapshot.get('code_hints') or {}, 'contract': _contract_hint(view, ports),
                          'observed_drift': _observed_drift(view, ports)},
        'corrected_request_example': _corrected_request_example(view, diagnosis['category'], ports),
        'repro': {'curl': curl_command(request['method'], request['url'], request.get('headers'), request.get('body'),
                                       request.get('query'), bool(response.get('redirects')),
                                       request.get('verify_tls') is False,
                                       request.get('body_mode') or 'json', bool(request.get('client_certificate')),
                                       request.get('proxy') or '') if request else None,
                  'ltw': rerun_command},
        'fix_goal': 'Hacer que la prueba pase sin debilitar sus aserciones: ' +
                    ('; '.join(goal_rules) if goal_rules else 'la petición debe responder correctamente') + '.',
    }
    failure['brief_markdown'] = brief_markdown(failure)
    return failure


def brief_markdown(f: dict) -> str:
    """The same failure as a ready-to-paste brief for an agent (or a person)."""
    if f.get('ui'):
        return ui_failure.brief_markdown(f)
    lines = [f'# Fallo de prueba: {f["title"]}', '',
             f'`{f["format"]}` · run `{f["id"]}` · tipo **{f["kind"]}** · diagnóstico (heurístico): '
             f'**{f["diagnosis"]["category"]}**', '', '## Objetivo', f['fix_goal'], '']
    if f.get('suite_step'):
        lines += [f'Paso {f["suite_step"]["index"]} («{f["suite_step"]["alias"]}») de la suite «{f["suite_step"]["suite"]}». '
                  'Pasos previos: ' + (', '.join(f'{p["alias"]}={p["status"]}' for p in f['previous_steps']) or 'ninguno')
                  + '.', '']
    if f.get('request'):
        if f['request'].get('verify_tls') is False:
            lines += ['> ⚠ **TLS sin verificar**: no se comprobó el certificado del servidor (el curl lleva `-k`).', '']
        if f['request'].get('auth'):
            lines += [f'Autenticación: {f["request"]["auth"]} (sus valores no se muestran).', '']
        if f['request'].get('client_certificate') or f['request'].get('proxy'):
            lines += ['Conexión: ' + ' · '.join(
                (['con el certificado de cliente del ambiente'] if f['request'].get('client_certificate') else [])
                + ([f'por el proxy {f["request"]["proxy"]}'] if f['request'].get('proxy') else [])) + '.', '']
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
        if f['response'].get('redirects'):
            lines += ['## Redirecciones seguidas (la respuesta es la del destino final)']
            lines += [f'{i}. {hop["method"]} {hop["url"]} → {hop["status"]} → {hop["location"]}'
                      for i, hop in enumerate(f['response']['redirects'], 1)]
            lines += [f'Destino final: {f["response"].get("final_url")}', '']
        for row in f['response'].get('timeline') or []:     # where the time went (WB-13)
            phases = row.get('phases') or {}
            lines.append('Tiempos: ' + ' · '.join(f'{name} {phases[key]:.1f} ms' for key, name in (
                ('connect', 'conexión'), ('tls', 'TLS'), ('send', 'envío'), ('wait', 'espera del primer byte'),
                ('download', 'descarga')) if key in phases) + (' (conexión reusada)' if row.get('reused') else ''))
        lines += [f'## Respuesta recibida (HTTP {f["response"]["status"]}, {f["response"]["duration_ms"]} ms)', '```json',
                  body if isinstance(body, str) else json.dumps(body, indent=2, ensure_ascii=False), '```', '']
    lines += ['## Diagnóstico (heurístico, no definitivo)'] + [f'- {h}' for h in f['diagnosis']['hints']] + ['']
    if f.get('corrected_request_example'):
        example = f['corrected_request_example']
        lines += ['## Ejemplo de petición corregida',
                  'Según el contrato, para esta operación falta(n) en la petición enviada. Query/body completados con lo '
                  'que declara el contrato (`example`/`default`/`enum` si los hay, si no un valor de relleno según el '
                  'tipo) — **no son valores de negocio reales**: reemplaza los que correspondan (ids, nombres) antes de '
                  'reenviar.', '```json', json.dumps({k: v for k, v in example.items() if v}, indent=2, ensure_ascii=False),
                  '```', '']
    where = f['where_to_look']
    lines += ['## Dónde mirar']
    hints = where.get('code_hints') or {}
    if hints:
        lines += [f'- Pista del autor de la prueba: {json.dumps(hints, ensure_ascii=False)}']
    if where.get('contract'):
        c = where['contract']
        lines += [f'- Contrato: componente «{c["module"]}», operación `{c["operation"]}` ({c["summary"]}); códigos '
                  f'declarados: {", ".join(c["declared_status_codes"])}']
    for drift in where.get('observed_drift') or []:
        lines += [f'- Cambio observado en el tráfico: {drift["kind"]} — {drift["detail"]} ({drift["times"]} veces)']
    if not hints and not where.get('contract') and not where.get('observed_drift'):
        lines += [f'- Sin pistas de código en la especificación: busca el handler de `{f["case"]["method"]} '
                  f'{f["case"]["path"]}` en el servicio «{f["environment"]["name"]}».']
    lines += ['', '## Cómo reproducir']
    if f['repro'].get('curl'):
        lines += ['```bash', f['repro']['curl'], '```']
    if f['repro'].get('ltw'):
        lines += ['```bash', f['repro']['ltw'], '```']
    lines += ['', '## Reglas', '- Corrige el **servicio**; no debilites ni borres las aserciones para que pase, salvo que '
              'el contrato haya cambiado a propósito (en ese caso dilo explícitamente).',
              '- Después de corregir, vuelve a ejecutar el comando de arriba y confirma que el caso pasa.']
    return '\n'.join(lines)


def _excerpt(text: str, limit: int = BODY_EXCERPT) -> str:
    text = text or ''
    return text if len(text) <= limit else text[:limit] + f'… ({len(text)} caracteres)'


def answer_brief(name: str, request: dict, answer: dict, rules: list[dict], ports: FailurePorts, at: str) -> dict:
    """The brief of an answer kept in the person's history (no execution is left of it): what was sent and what came
    back, and which of its checks failed. `request`: {method, url, headers?, query?, body?}; `answer`: {http_status,
    duration_ms, headers, body, assertions: [{rule, passed, actual}], error}."""
    status = answer.get('http_status')
    title = f'{name or request.get("method")} {request.get("url") or ""} → {status or "sin respuesta"}'
    failed = [a for a in answer.get('assertions') or [] if not a.get('passed')]
    lines = [f'# Fallo: {title}', '', f'- Petición: `{request.get("method")} {request.get("url")}`',
             f'- Respuesta: HTTP {status or "—"} en {answer.get("duration_ms") or "—"} ms']
    lines += [f'- Falló: {describe_rule(a["rule"], ports)} → {json.dumps(a.get("actual"), ensure_ascii=False)[:200]}'
              for a in failed]
    if answer.get('error'):
        lines.append(f'- Error: {answer["error"]}')
    lines += ['', '```', _excerpt(answer.get('body') or '', 2000), '```']
    return {'format': FORMAT, 'title': title, 'kind': 'exploration', 'at': at, 'request': request,
            'expected': {'rules': [describe_rule(r, ports) for r in rules],
                         'failed': [{'assertion': describe_rule(a['rule'], ports), 'rule': a['rule'],
                                     'actual': a.get('actual')} for a in failed]},
            'response': {'status': status, 'duration_ms': answer.get('duration_ms'),
                         'headers': answer.get('headers') or {}, 'body': _excerpt(answer.get('body') or '')},
            'error': answer.get('error'), 'diagnosis': {}, 'brief_markdown': '\n'.join(lines)}
