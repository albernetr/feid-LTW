"""Workspace logic without UI: the request being edited (draft), its persistent history, and conversions to cases."""
import copy
import getpass
import json
from urllib.parse import parse_qsl, urlsplit
from . import core
from feid_quality.entrypoints.web.design_system.components.key_value import format_bulk, parse_bulk, row  # noqa: F401  (v1 callers use ws.row & co.)

from feid_quality.modules.exploration import api as _exploration
from feid_quality.shared_kernel.errors import NotFound

# The history is exploration's (E6.2b-2a): each send is a record of the person's own session in the project (or of
# the loose one, without project). These keep the v1 names and entry shape.
MAX_HISTORY = _exploration.MAX_RECORDS          # per session, starred entries are kept
MAX_BODY_STORED = _exploration.MAX_BODY_STORED


def author():
    try:
        return getpass.getuser()
    except Exception:
        return 'local'


# --------------------------------------------------------------------------- draft

def new_draft():
    return {'name': '', 'method': 'GET', 'scheme': 'https', 'env_id': '', 'url': '', 'body': '', 'timeout': 20,
            'headers': [], 'query': [], 'variables': [], 'assertions': [], 'extract': [], 'source': None, 'chat': None}


def rows_to_dict(rows):
    return {r['key'].strip(): str(r['value']) for r in rows if r.get('on', True) and (r.get('key') or '').strip()}


def dict_to_rows(data):
    return [row(str(k), v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in (data or {}).items()]


def current_url(draft):
    """What the user typed, with the chosen protocol added when it is a bare host and no environment is selected."""
    raw = (draft.get('url') or '').strip()
    if not raw or raw.startswith(('http://', 'https://', '/')) or draft.get('env_id'):   # a path is never a host
        return raw
    return core.normalize_url(raw, draft.get('scheme', 'https'))


def resolve_target(draft):
    """(environment, path) for a send. Without an environment a transient one is derived from the URL (nothing is saved)."""
    raw = current_url(draft)
    if not raw:
        raise ValueError('Escribe la URL o una ruta')
    env = core.get('environments', draft['env_id']) if draft.get('env_id') else None
    if raw.startswith(('http://', 'https://')):
        origin, path = core.split_url(raw)
        if env is not None and env['base_url'].rstrip('/') != origin:
            raise ValueError(f'La URL no pertenece al ambiente «{env["name"]}» ({env["base_url"]})')
        if env is None:
            env = {'id': 'espacio-de-trabajo', 'name': urlsplit(origin).netloc, 'base_url': origin, 'auth': {'type': 'none'}, 'variables': {}}
        return env, path
    if env is None:
        raise ValueError('Con «URL completa» escribe una URL http(s) completa, o elige un ambiente y usa una ruta')
    return env, raw if raw.startswith('/') else '/' + raw


def build_case(draft, name=None, assertions=None):
    """The draft as a case dict. Raises ValueError with a message meant for the user."""
    env, path = resolve_target(draft)
    path, _, qs = path.partition('?')
    query = rows_to_dict(draft['query'])
    query.update(dict(parse_qsl(qs, keep_blank_values=True)))
    body_text = (draft.get('body') or '').strip()
    try:
        body = json.loads(body_text) if body_text else None
    except ValueError as exc:
        raise ValueError(f'El body no es JSON válido: {exc}')
    case = {'name': name or draft.get('name') or f'{draft["method"]} {path}', 'type': 'api', 'method': draft['method'], 'path': path, 'query': query,
            'body': body, 'headers': rows_to_dict(draft['headers']), 'variables': rows_to_dict(draft['variables']),
            'assertions': copy.deepcopy(draft['assertions'] if assertions is None else assertions), 'extract': copy.deepcopy(draft['extract']),
            'timeout': draft.get('timeout') or 20, 'chat': copy.deepcopy(draft.get('chat'))}
    return case, env


def placeholders(draft):
    """{{variables}} used by the draft that are neither defined in it nor in its environment."""
    try:
        case, env = build_case(draft)
    except ValueError:
        return [], []
    names = core.find_unresolved(case['path'], case['headers'], case['query'], case['body'])
    names = [n for n in names if not n.startswith('secret:') and not n.startswith('@')]
    defined = {**(env.get('variables') or {}), **case['variables']}
    return [n for n in names if n in defined], [n for n in names if n not in defined]


def draft_from_case(case, env_id=''):
    d = new_draft()
    d.update({'name': case['name'], 'method': case.get('method', 'GET'), 'env_id': env_id, 'url': case.get('path', ''), 'timeout': case.get('timeout', 20),
              'body': json.dumps(case['body'], indent=2, ensure_ascii=False) if case.get('body') is not None else '',
              'headers': dict_to_rows(case.get('headers')), 'query': dict_to_rows(case.get('query')), 'variables': dict_to_rows(case.get('variables')),
              'assertions': copy.deepcopy(case.get('assertions') or []), 'extract': copy.deepcopy(case.get('extract') or []),
              'chat': copy.deepcopy(case.get('chat')), 'source': {'type': 'case', 'id': case['id'], 'updated_at': case.get('updated_at')}})
    return d


def draft_to_spec(draft, environment=None):
    """The draft as an `ltw.spec/1` (what an agent would send): shows the format by example."""
    case, env = build_case(draft)
    item = {'name': case['name'], 'method': case['method'], 'path': case['path'], 'assertions': case['assertions'] or [{'type': 'status', 'expected': 200}]}
    for key in ('headers', 'query', 'variables'):
        if case[key]:
            item[key] = case[key]
    if case['body'] is not None:
        item['body'] = case['body']
    if case['extract']:
        item['extract'] = case['extract']
    spec = {'format': 'ltw.spec/1', 'name': case['name'], 'environments': [{'name': env.get('name') or 'destino', 'base_url': env['base_url']}], 'cases': [item]}
    if (env.get('auth') or {}).get('type', 'none') != 'none':
        spec['environments'][0]['auth'] = {k: v for k, v in env['auth'].items() if v}
    return spec


def draft_from_spec_case(item, environment=None):
    """First case of a spec as a draft (environment: the spec's environment dict, used to build the full URL)."""
    d = new_draft()
    d.update({'name': item['name'], 'method': item['method'], 'timeout': item.get('timeout', 20),
              'url': (environment['base_url'].rstrip('/') if environment else '') + item['path'],
              'body': json.dumps(item['body'], indent=2, ensure_ascii=False) if item.get('body') is not None else '',
              'headers': dict_to_rows(item.get('headers')), 'query': dict_to_rows(item.get('query')), 'variables': dict_to_rows(item.get('variables')),
              'assertions': copy.deepcopy(item.get('assertions') or []), 'extract': copy.deepcopy(item.get('extract') or [])})
    if d['url'].startswith('http://'):
        d['scheme'] = 'http'
    return d


# --------------------------------------------------------------------------- history

def request_key(draft):
    try:
        env, path = resolve_target(draft)
    except ValueError:
        return None
    return f'{draft["method"]} {env["base_url"].rstrip("/")}{path.partition("?")[0]}'


def _result_of(run):
    response = run.get('response') or {}
    body = response.get('body', '')
    return {'status': run.get('status'), 'http_status': run.get('http_status'), 'duration_ms': run.get('duration_ms'), 'error': run.get('error'),
            'headers': response.get('headers') or {}, 'body': body[:MAX_BODY_STORED], 'size': len(body),
            'assertions': [{'passed': a['passed'], 'actual': a['actual'], 'rule': a['rule']} for a in run.get('assertions', [])]}


def _history_project(draft):
    """The project a send belongs to: its environment's, else the active one; None when there is none (loose)."""
    env = core.get('environments', draft['env_id']) if draft.get('env_id') else None
    project_id = (env or {}).get('project_id') or core.get_active_project_id()
    return project_id if project_id and core.get_project(project_id) else None


def _entry(record):
    """An exploration record in the v1 history shape."""
    summary, response = record['summary'], record['response']
    result = {k: summary.get(k) for k in ('status', 'http_status', 'duration_ms', 'error')}
    result.update({'headers': response.get('headers') or {}, 'body': response.get('body', ''),
                   'size': response.get('size', 0), 'assertions': response.get('assertions') or []})
    at = core._iso(record['occurred_at'])
    return {'id': record['id'], 'author': summary.get('author') or '', 'at': at, 'starred': record['starred'],
            'key': summary.get('key'), 'name': summary.get('name') or '', 'draft': record['request'], 'result': result,
            'resolved_url': summary.get('resolved_url'), 'project_id': record.get('project_id'), 'updated_at': at}


def record_history(draft, run):
    """Stores one send. Secrets already used in the run were scrubbed by execute_api; headers are kept as the user typed them
    ({{secret:...}} references stay references)."""
    snapshot = copy.deepcopy({k: v for k, v in draft.items() if k != 'source'})
    result = _result_of(run)
    summary = {'key': request_key(draft), 'name': draft.get('name') or '', 'author': author(),
               'resolved_url': (run.get('request') or {}).get('url'),
               **{k: result[k] for k in ('status', 'http_status', 'duration_ms', 'error')}}
    response = {k: result[k] for k in ('headers', 'body', 'size', 'assertions')}
    saved = core._v2().invoke('exploration.records.add', {'request': snapshot, 'response': response, 'summary': summary},
                              project_id=_history_project(draft))
    return _entry(saved['record'])


def _records(project_id=None, query='', limit=200, include_loose=True):
    owner = core._v2().current_actor().id
    with core._v2().reading() as connection:
        found = _exploration.history(connection, owner_id=owner, project_id=project_id, include_loose=include_loose,
                                     query=query, limit=limit)
    return [_entry({'id': r.id, 'summary': r.summary, 'response': r.response, 'request': r.request,
                    'starred': r.starred, 'occurred_at': r.occurred_at, 'project_id': session.project_id})
            for r, session in found]


def _active_project():
    project_id = core.get_active_project_id()
    return project_id if project_id and core.get_project(project_id) else None


def list_history(mine_only=True, query='', limit=200):
    """The person's own history in the active project plus the loose one, newest first. Exploration is personal
    (scope USER): `mine_only` no longer widens it to other people's sends."""
    return _records(_active_project(), query, limit)


def _owned(entry_id):
    """(record, session) of one of the person's own entries, or None."""
    with core._v2().reading() as connection:
        try:
            return _exploration.owned_record(connection, entry_id, core._v2().current_actor().id)
        except NotFound:
            return None


def toggle_star(entry_id):
    found = _owned(entry_id)
    if found is None:
        return None
    record, session = found
    saved = core._v2().invoke('exploration.records.star', {'record_id': entry_id, 'starred': not record.starred},
                              project_id=session.project_id)
    return _entry(saved['record'])


def delete_entry(entry_id):
    found = _owned(entry_id)
    if found is not None:
        core._v2().invoke('exploration.records.delete', {'record_id': entry_id}, project_id=found[1].project_id)


def clear_history(mine_only=True):
    return core._v2().invoke('exploration.records.clear', {}, project_id=_active_project())['removed']


def previous_result(draft, exclude_id=None):
    """The latest earlier response to the same method + URL (for the Diff tab), from the person's own history."""
    key = request_key(draft)
    if not key:
        return None
    for entry in _records(_history_project(draft), limit=10 ** 6):
        if entry.get('key') == key and entry['id'] != exclude_id and entry['result'].get('body'):
            return entry
    return None


def diff_bodies(previous_text, current_text, limit=30):
    """Differences between two response bodies (JSON structurally, otherwise a plain 'changed' notice)."""
    try:
        before, after = json.loads(previous_text), json.loads(current_text)
    except (TypeError, ValueError):
        return [] if previous_text == current_text else ['El cuerpo cambió (no es JSON: no se detalla)']
    return core.json_diff(before, after, limit=limit)


def draft_from_history(entry):
    d = new_draft()
    d.update(copy.deepcopy(entry['draft']))
    d['source'] = {'type': 'history', 'id': entry['id']}
    return d
