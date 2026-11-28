"""The request edited in a workbench tab (a draft): plain data, built from a saved implementation or an exploration
record and never stored as such — a send stores an exploration record, «Guardar» a standalone implementation. The
draft keeps the v1 shape (key/value rows with an on/off flag, the body as text) because the v1 engines still read it.
`source` says where the tab came from: {type: implementation, id, project_id, step_id, updated_at, attributes} or
{type: record, id}."""
from __future__ import annotations

import copy
import json

from feid_quality.entrypoints.web.design_system.components import row

HTTP_KEYS = ('method', 'path', 'headers', 'query', 'variables', 'body', 'extract', 'assertions', 'timeout')
EDITABLE = ('name', 'method', 'scheme', 'env_id', 'url', 'body', 'timeout', 'headers', 'query', 'variables',
            'assertions', 'extract', 'module_id')


def new_draft() -> dict:
    return {'name': '', 'method': 'GET', 'scheme': 'https', 'env_id': '', 'url': '', 'body': '', 'timeout': 20,
            'headers': [], 'query': [], 'variables': [], 'assertions': [], 'extract': [], 'source': None, 'chat': None,
            'module_id': None}


def rows_to_dict(rows: list) -> dict:
    return {r['key'].strip(): str(r['value']) for r in rows if r.get('on', True) and (r.get('key') or '').strip()}


def dict_to_rows(data: dict | None) -> list:
    return [row(str(k), v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in (data or {}).items()]


def from_technical(name: str, technical: dict, env_id: str = '') -> dict:
    """A draft from the technical part of an HTTP step."""
    draft = new_draft()
    draft.update({'name': name, 'method': technical.get('method', 'GET'), 'env_id': env_id,
                  'url': technical.get('path', ''), 'timeout': technical.get('timeout', 20),
                  'body': json.dumps(technical['body'], indent=2, ensure_ascii=False)
                  if technical.get('body') is not None else '',
                  'headers': dict_to_rows(technical.get('headers')), 'query': dict_to_rows(technical.get('query')),
                  'variables': dict_to_rows(technical.get('variables')),
                  'assertions': copy.deepcopy(technical.get('assertions') or []),
                  'extract': copy.deepcopy(technical.get('extract') or [])})
    return draft


def from_implementation(implementation: dict, env_id: str = '') -> dict:
    """A draft from a standalone HTTP implementation (capability output)."""
    step = (implementation.get('steps') or [{}])[0]
    draft = from_technical(implementation['title'], step.get('technical') or {}, env_id)
    draft['module_id'] = (implementation.get('attributes') or {}).get('module_id')
    draft['source'] = {'type': 'implementation', 'id': implementation['id'], 'project_id': implementation['project_id'],
                       'step_id': step.get('id'), 'updated_at': str(implementation['updated_at']),
                       'version': implementation['version'], 'attributes': copy.deepcopy(implementation['attributes'])}
    return draft


def from_record(record: dict) -> dict:
    """A draft from an exploration record (what was sent, exactly as it was typed)."""
    draft = new_draft()
    draft.update(copy.deepcopy(record['request']))
    draft['source'] = {'type': 'record', 'id': record['id']}
    return draft


def fingerprint(draft: dict) -> str:
    """What the person can edit, to tell whether a tab changed since it was opened or saved."""
    return json.dumps({k: draft.get(k) for k in EDITABLE}, sort_keys=True, ensure_ascii=False, default=str)


def title_of(draft: dict) -> str:
    return (draft.get('name') or '').strip() or (draft.get('url') or '').strip() or 'Petición sin nombre'


def result_of_record(record: dict) -> dict:
    """An exploration record's response in the v1 result shape (what the response zone draws)."""
    summary, response = record.get('summary') or {}, record.get('response') or {}
    result = {k: summary.get(k) for k in ('status', 'http_status', 'duration_ms', 'error')}
    result.update({'headers': response.get('headers') or {}, 'body': response.get('body', ''),
                   'size': response.get('size', 0), 'assertions': response.get('assertions') or []})
    return result
