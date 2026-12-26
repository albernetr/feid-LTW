"""What a workbench tab edits (a draft): plain data, built from a saved implementation or an exploration record and
never stored as such — trying it stores an exploration record (or, for a saved test without changes, an execution),
«Guardar» a standalone implementation. Its `kind` says which editor draws it: `api` (an HTTP request, as its editor
holds it: key/value rows with an on/off flag and the body as text), `ui` (the
steps of a browser test), `chat` (a conversation with a bot: the request that carries each turn plus the `chat`
mapping — where the message, the reply, the thread and the options go — and the criteria for a verdict), and since
E6.2b-2e the composites of the full workbench: `flow` (saved tests run in order, each step with its environment and
the rules that feed it from earlier steps; each step {implementation_id, alias, environment_id, enrich}) and `suite`
(flows and tests run together for one report; members {type: flow|case, id}). A saved flow's `source` is
{type: workflow, …} and a saved suite's {type: suite, …}; an item of a collection (E6.2b-2f), kept at hand without
being a test, is {type: collection_item, …}. `source` says where the tab came from: {type: implementation, id, project_id, step_id,
updated_at, version, attributes} or {type: record, id}."""
from __future__ import annotations

import copy
import json

from feid_quality.entrypoints.web.design_system.components import row
from feid_quality.entrypoints.web.shared.request_draft import request_of, rows_to_dict  # noqa: F401  (drafts.request_of)

FINGERPRINT_VERSION = 13       # bump when EDITABLE or the drafts' shape changes: remembered tabs are re-baselined
KINDS = {'api': 'Petición API', 'ui': 'Prueba UI', 'chat': 'Conversación', 'flow': 'Flujo', 'suite': 'Suite'}
COMPOSITES = ('flow', 'suite')
TEST_SOURCES = ('implementation', 'workflow', 'suite')        # what counts when it runs
SAVED_SOURCES = (*TEST_SOURCES, 'collection_item')             # what «Guardar» updates in place
ITEM_KINDS = {'api': 'HTTP', 'ui': 'UI', 'chat': 'CONVERSATION'}   # tab kind -> collection item kind
STEP_KINDS = {'HTTP': 'api', 'UI': 'ui', 'CONVERSATION': 'chat'}     # implementation kind -> tab kind
UI_SETTINGS = ('timeout_ms', 'record_video', 'record_step_screenshots')
CHAT_ATTRIBUTES = ('hu_text', 'feature_id', 'context_data')        # what a conversation keeps besides its request
EDITABLE = ('kind', 'name', 'method', 'scheme', 'env_id', 'url', 'body', 'body_mode', 'body_fields', 'graphql', 'timeout', 'follow_redirects', 'verify_tls', 'path_params', 'auth', 'docs', 'headers', 'query', 'variables',
            'assertions', 'extract', 'module_id', 'steps', *UI_SETTINGS, 'chat', 'hu_text', 'feature_id', 'members',
            'on_failure', 'retries', 'retry_delay_s', 'seq_start', 'draws')


def new_draft(kind: str = 'api') -> dict:
    if kind == 'flow':
        return {'kind': 'flow', 'name': '', 'env_id': '', 'steps': [], 'on_failure': 'continue', 'retries': 0,
                'retry_delay_s': 0, 'variables': {}, 'seq_start': None, 'draws': [], 'feature_id': None,
                'source': None, 'module_id': None}
    if kind == 'suite':
        return {'kind': 'suite', 'name': '', 'env_id': '', 'members': [], 'on_failure': 'continue', 'source': None,
                'module_id': None}
    if kind == 'ui':
        return {'kind': 'ui', 'name': '', 'env_id': '', 'steps': [{'action': 'navigate', 'url': '/'}],
                'timeout_ms': 10000, 'record_video': False, 'record_step_screenshots': False, 'source': None,
                'module_id': None}
    draft = {'kind': 'api', 'name': '', 'method': 'GET', 'scheme': 'https', 'env_id': '', 'url': '', 'body': '',
             'body_mode': 'json', 'body_fields': [], 'graphql': {'query': '', 'variables': ''},
             'timeout': 20, 'follow_redirects': False, 'verify_tls': True, 'path_params': {}, 'auth': {'type': 'inherit'},
             'headers': [], 'query': [], 'variables': [], 'assertions': [],
             'extract': [],
             'source': None, 'chat': None, 'module_id': None}
    if kind == 'chat':
        draft.update(kind='chat', method='POST', hu_text='', feature_id=None, context_data=None)
    return draft


def kind_of(draft: dict) -> str:
    return draft.get('kind') if draft.get('kind') in KINDS else 'api'


def is_saved(source: dict | None) -> bool:
    """The tab shows something saved (a test, a flow, a suite or a collection item), not a draft or a record."""
    return (source or {}).get('type') in SAVED_SOURCES


def is_test(source: dict | None) -> bool:
    """The tab shows a test of the project (a test, a flow or a suite): running it unchanged counts."""
    return (source or {}).get('type') in TEST_SOURCES


def snapshot(draft: dict) -> dict:
    """What a collection item keeps to run again: the tab as it was typed, without where it came from."""
    return copy.deepcopy({k: v for k, v in draft.items() if k not in ('source', 'docs')})   # its docs: its note


def explanation_context(draft: dict) -> dict:
    """What the model may know besides the failure (AI-3): the tab's documentation as it is written now, and the
    collection item it came from (its collection and folders have their own)."""
    found = {'documentation': draft.get('docs') or ''}
    source = draft.get('source') or {}
    if source.get('type') == 'collection_item':
        found['collection_item_id'] = source['id']
    return found


def from_item(item: dict, collection: dict) -> dict:
    """A tab from a collection item (capability output, with its request)."""
    kind = STEP_KINDS.get(item['kind'], 'api')
    draft = new_draft(kind)
    draft.update(copy.deepcopy(item['request']))
    _as_typed(draft)
    draft['kind'] = kind
    draft['name'] = draft.get('name') or item['title']
    draft['docs'] = item.get('note') or ''      # an item's documentation is its note (WB-18)
    draft['source'] = {'type': 'collection_item', 'id': item['id'], 'collection_id': collection['id'],
                       'collection_title': collection['title'], 'project_id': collection.get('project_id'),
                       'updated_at': str(item['updated_at']), 'converted_to': item.get('converted_to'),
                       'pinned': bool(item.get('pinned')), 'note': item.get('note') or ''}
    return draft


def _as_typed(draft: dict) -> None:
    """A request written from outside the bench (an agent adding to a collection: a body as an object, headers as a
    mapping) as the editor holds it: the body as text, key/value rows."""
    if draft.get('body') is not None and not isinstance(draft['body'], str):
        draft['body'] = json.dumps(draft['body'], indent=2, ensure_ascii=False)
    for key in ('headers', 'query', 'variables'):
        if isinstance(draft.get(key), dict):
            draft[key] = dict_to_rows(draft[key])


def _saved_source(kind: str, item: dict) -> dict:
    return {'type': kind, 'id': item['id'], 'project_id': item['project_id'], 'updated_at': str(item['updated_at']),
            'version': item['version'], 'attributes': copy.deepcopy(item.get('attributes') or {})}


def from_workflow(workflow: dict) -> dict:
    """A flow tab from a saved flow (capability output)."""
    attributes = workflow.get('attributes') or {}
    draft = new_draft('flow')
    draft.update({'name': workflow['title'], 'env_id': workflow.get('environment_id') or '',
                  'steps': [{'implementation_id': s['implementation_id'], 'alias': s['alias'],
                             'environment_id': s.get('environment_id'), 'enrich': copy.deepcopy(s.get('enrich') or [])}
                            for s in workflow.get('steps') or []],
                  'on_failure': str(workflow.get('on_failure') or 'CONTINUE').lower(),
                  'retries': workflow.get('retries') or 0, 'retry_delay_s': workflow.get('retry_delay_s') or 0,
                  'variables': copy.deepcopy(workflow.get('variables') or {}), 'seq_start': workflow.get('seq_start'),
                  'draws': copy.deepcopy(workflow.get('draws') or []), 'feature_id': attributes.get('feature_id'),
                  'source': {**_saved_source('workflow', workflow),
                             'specification_id': workflow.get('specification_id')}})
    return draft


MEMBER_TYPES = {'WORKFLOW': 'flow', 'IMPLEMENTATION': 'case'}
MEMBER_KINDS = {v: k for k, v in MEMBER_TYPES.items()}


def from_suite(suite: dict) -> dict:
    """A suite tab from a saved suite (capability output)."""
    draft = new_draft('suite')
    draft.update({'name': suite['title'], 'env_id': suite.get('environment_id') or '',
                  'members': [{'type': MEMBER_TYPES.get(m['member_type'], 'case'), 'id': m['member_id']}
                              for m in suite.get('members') or []],
                  'on_failure': str(suite.get('on_failure') or 'CONTINUE').lower(),
                  'source': _saved_source('suite', suite)})
    return draft


def pretty(text) -> str:
    """A body indented when it is JSON, as it came otherwise."""
    try:
        return json.dumps(json.loads(text), indent=2, ensure_ascii=False)
    except (TypeError, ValueError):
        return text or ''


def dict_to_rows(data: dict | None, descriptions: dict | None = None, on: bool = True) -> list:
    descriptions = descriptions or {}
    return [row(str(k), v if isinstance(v, str) else json.dumps(v, ensure_ascii=False), on=on,
                description=descriptions.get(str(k), '')) for k, v in (data or {}).items()]


def rows_of(source: dict, section: str) -> list:
    """The rows of a section of a technical step or a spec case: the ones sent, then the ones switched off."""
    described = (source.get('descriptions') or {}).get(section)
    return dict_to_rows(source.get(section), described) + \
        dict_to_rows((source.get('disabled') or {}).get(section), described, on=False)


def browser_test_of(draft: dict) -> dict:
    """A UI draft as the test `execution.ui.run` takes."""
    return {'name': title_of(draft), 'steps': copy.deepcopy(draft.get('steps') or []),
            'environment_id': draft.get('env_id') or '', **{k: draft[k] for k in UI_SETTINGS if k in draft}}


def parts_input(draft: dict) -> dict:
    """An API, UI or conversation tab as what `execution.requests.implementation_parts` takes."""
    kind = kind_of(draft)
    if kind == 'ui':
        return {'kind': 'ui', 'test': {'name': draft.get('name') or '', 'steps': copy.deepcopy(draft.get('steps') or []),
                                       'environment_id': draft.get('env_id') or None,
                                       **{k: draft[k] for k in UI_SETTINGS if draft.get(k) is not None}}}
    payload = {'kind': kind, 'request': request_of(draft)}
    if kind == 'chat':
        payload['conversation'] = {k: copy.deepcopy(draft.get(k)) for k in CHAT_ATTRIBUTES}
    return payload


def workflow_of(draft: dict) -> dict:
    """A flow tab as what `materialization.workflows.create/update` take; what the flow keeps besides (its
    attributes) is carried from what the tab came from."""
    attributes = copy.deepcopy((draft.get('source') or {}).get('attributes') or {})
    attributes.pop('feature_id', None)
    if draft.get('feature_id'):
        attributes['feature_id'] = draft['feature_id']
    seq_start = draft.get('seq_start')
    return {'title': (draft.get('name') or '').strip(), 'environment_id': draft.get('env_id') or None,
            'on_failure': str(draft.get('on_failure') or 'continue').upper(), 'retries': int(draft.get('retries') or 0),
            'retry_delay_s': float(draft.get('retry_delay_s') or 0),
            'variables': {k: v for k, v in (draft.get('variables') or {}).items() if k.strip()},
            'seq_start': None if seq_start in (None, '') else int(seq_start),
            'draws': [{'alias': (d.get('alias') or '').strip(), 'dataset_id': d.get('dataset_id')}
                      for d in draft.get('draws') or []],
            'steps': [{'implementation_id': s['implementation_id'], 'alias': (s.get('alias') or '').strip(),
                       'environment_id': s.get('environment_id') or None, 'enrich': copy.deepcopy(s.get('enrich') or [])}
                      for s in draft.get('steps') or []],
            'attributes': attributes}


def suite_of(draft: dict) -> dict:
    """A suite tab as what `test_design.suites.create/update` take."""
    return {'title': (draft.get('name') or '').strip(), 'environment_id': draft.get('env_id') or None,
            'on_failure': str(draft.get('on_failure') or 'continue').upper(),
            'members': [{'member_type': MEMBER_KINDS[m['type']], 'member_id': m['id']} for m in draft.get('members') or []],
            'attributes': copy.deepcopy((draft.get('source') or {}).get('attributes') or {})}


def from_spec_case(item: dict, environment: dict | None = None) -> dict:
    """A case of an ltw.spec/1 as a draft; `environment`: the spec's environment, for the full URL."""
    draft = new_draft()
    draft.update({'name': item['name'], 'method': item['method'], 'timeout': item.get('timeout', 20),
                  'follow_redirects': bool(item.get('follow_redirects')),
                  'verify_tls': item.get('verify_tls', True) is not False,
                  'path_params': dict(item.get('path_params') or {}),
                  'auth': copy.deepcopy(item.get('auth') or {'type': 'inherit'}),
                  'url': (environment['base_url'].rstrip('/') if environment else '') + item['path'],
                  **body_of(item),
                  'headers': rows_of(item, 'headers'), 'query': rows_of(item, 'query'),
                  'variables': rows_of(item, 'variables'),
                  'assertions': copy.deepcopy(item.get('assertions') or []),
                  'extract': copy.deepcopy(item.get('extract') or [])})
    if draft['url'].startswith('http://'):
        draft['scheme'] = 'http'
    return draft


def body_of(source: dict) -> dict:
    """The body of a technical step (or a spec case) as the tab edits it, by its kind."""
    mode, body = source.get('body_mode') or 'json', source.get('body')
    found = {'body_mode': mode, 'body': '', 'body_fields': [], 'graphql': {'query': '', 'variables': ''}}
    if mode == 'json' and body is not None:
        found['body'] = json.dumps(body, indent=2, ensure_ascii=False)
    elif mode in ('text', 'xml'):
        found['body'] = body or ''
    elif mode == 'form':
        found['body_fields'] = dict_to_rows(body)
    elif mode == 'multipart':
        found['body_fields'] = [{**row(part['name'], str(part.get('value', ''))),
                                 **({'file': {k: part[k] for k in ('attachment_id', 'filename', 'content_type', 'size') if k in part}}
                                    if part.get('attachment_id') else {})} for part in body or []]
    elif mode == 'graphql' and isinstance(body, dict):
        variables = body.get('variables') or {}
        found['graphql'] = {'query': body.get('query') or '',
                            'variables': json.dumps(variables, indent=2, ensure_ascii=False) if variables else ''}
    return found


def from_technical(name: str, technical: dict, env_id: str = '') -> dict:
    """A draft from the technical part of an HTTP step."""
    draft = new_draft()
    draft.update({'name': name, 'method': technical.get('method', 'GET'), 'env_id': env_id,
                  'url': technical.get('path', ''), 'timeout': technical.get('timeout', 20),
                  'follow_redirects': bool(technical.get('follow_redirects')),
                  'verify_tls': technical.get('verify_tls', True) is not False,
                  'path_params': dict(technical.get('path_params') or {}),
                  'auth': copy.deepcopy(technical.get('auth') or {'type': 'inherit'}),
                  **body_of(technical),
                  'headers': rows_of(technical, 'headers'), 'query': rows_of(technical, 'query'),
                  'variables': rows_of(technical, 'variables'),
                  'assertions': copy.deepcopy(technical.get('assertions') or []),
                  'extract': copy.deepcopy(technical.get('extract') or [])})
    return draft


def from_implementation(implementation: dict, env_id: str = '') -> dict:
    """A draft from a standalone HTTP or UI implementation (capability output)."""
    step = (implementation.get('steps') or [{}])[0]
    if implementation['kind'] == 'UI':
        draft = new_draft('ui')
        draft.update({'name': implementation['title'], 'env_id': env_id,
                      'steps': [copy.deepcopy(s['technical']) for s in implementation.get('steps') or []],
                      **{k: copy.deepcopy(v) for k, v in (implementation.get('settings') or {}).items()
                         if k in UI_SETTINGS}})
        step = {}
    else:
        technical = step.get('technical') or {}
        draft = from_technical(implementation['title'], technical, env_id)
        if implementation['kind'] == 'CONVERSATION':
            attributes = implementation.get('attributes') or {}
            draft.update(kind='chat', chat=copy.deepcopy(technical.get('chat')),
                         **{k: copy.deepcopy(attributes.get(k)) for k in CHAT_ATTRIBUTES})
            draft['hu_text'] = draft['hu_text'] or ''
    draft['module_id'] = (implementation.get('attributes') or {}).get('module_id')
    draft['docs'] = (implementation.get('attributes') or {}).get('docs') or ''    # its documentation (WB-18)
    draft['source'] = {'type': 'implementation', 'id': implementation['id'], 'project_id': implementation['project_id'],
                       'step_id': step.get('id'), 'step_ids': [x['id'] for x in implementation.get('steps') or []],
                       'updated_at': str(implementation['updated_at']),
                       'version': implementation['version'], 'attributes': copy.deepcopy(implementation['attributes'])}
    return draft


def from_record(record: dict) -> dict:
    """A draft from an exploration record (what was sent, exactly as it was typed)."""
    kind = STEP_KINDS.get(record.get('kind') or '') or kind_of(record.get('request') or {})
    draft = new_draft(kind)
    draft.update(copy.deepcopy(record['request']))
    _as_typed(draft)
    draft['source'] = {'type': 'record', 'id': record['id']}
    return draft


def fingerprint(draft: dict) -> str:
    """What the person can edit, to tell whether a tab changed since it was opened or saved. The environment of a
    single test is where it runs this time, not a change of the test (a flow's or a suite's is part of it)."""
    edited = EDITABLE if kind_of(draft) in COMPOSITES else tuple(k for k in EDITABLE if k != 'env_id')
    return json.dumps({k: draft.get(k) for k in edited}, sort_keys=True, ensure_ascii=False, default=str)


def title_of(draft: dict) -> str:
    if kind_of(draft) == 'ui':
        return (draft.get('name') or '').strip() or 'Prueba UI sin nombre'
    if kind_of(draft) == 'chat':
        return (draft.get('name') or '').strip() or 'Conversación sin nombre'
    if kind_of(draft) in COMPOSITES:
        return (draft.get('name') or '').strip() or f'{KINDS[kind_of(draft)]} sin nombre'
    return (draft.get('name') or '').strip() or (draft.get('url') or '').strip() or 'Petición sin nombre'


def result_of_record(record: dict) -> dict:
    """An exploration record's response as the response zone draws it."""
    summary, response = record.get('summary') or {}, record.get('response') or {}
    result = {k: summary.get(k) for k in ('status', 'http_status', 'duration_ms', 'error')}
    result.update({'headers': response.get('headers') or {}, 'body': response.get('body', ''),
                   'size': response.get('size', 0), 'assertions': response.get('assertions') or [],
                   'steps': response.get('steps') or []})
    return result
