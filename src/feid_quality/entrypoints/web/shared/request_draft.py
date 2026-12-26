"""A request as the screens edit it (rows of key/value with an on switch, the body as text) and as the capabilities
take it (`RequestIn`): shared by the bench and the conversation, which edit the same kind of request."""
from __future__ import annotations

import copy


def rows_to_dict(rows: list) -> dict:
    return {r['key'].strip(): str(r['value']) for r in rows if r.get('on', True) and (r.get('key') or '').strip()}


def descriptions_of(draft: dict) -> dict:
    """The description of each named row of headers, query and variables (the domain keeps only what says something)."""
    found = {}
    for section in ('headers', 'query', 'variables'):
        texts = {r['key'].strip(): r['description'].strip() for r in draft.get(section) or []
                 if (r.get('key') or '').strip() and (r.get('description') or '').strip()}
        if texts:
            found[section] = texts
    return found


def parts_of(draft: dict) -> list:
    """The multipart parts of a tab: a text field, or a file kept as an attachment (by its reference)."""
    parts = []
    for r in draft.get('body_fields') or []:
        if not r.get('on', True) or not (r.get('key') or '').strip():
            continue
        file = r.get('file') or {}
        parts.append({'name': r['key'].strip(), **({k: file[k] for k in ('attachment_id', 'filename', 'content_type', 'size')
                                                    if k in file} if file.get('attachment_id')
                                                   else {'value': str(r.get('value') or '')})})
    return parts


def disabled_of(draft: dict) -> dict:
    """The rows switched off, kept with the test and never sent."""
    found = {}
    for section in ('headers', 'query', 'variables'):
        rows = {r['key'].strip(): str(r['value']) for r in draft.get(section) or []
                if not r.get('on', True) and (r.get('key') or '').strip()}
        if rows:
            found[section] = rows
    return found


def request_of(draft: dict) -> dict:
    """A request draft (API or conversation) as `execution.requests.*` and `execution.conversations.*` take it."""
    return {'name': draft.get('name') or '', 'method': draft.get('method') or 'GET', 'url': draft.get('url') or '',
            'scheme': draft.get('scheme') or 'https', 'environment_id': draft.get('env_id') or None,
            'headers': rows_to_dict(draft.get('headers') or []), 'query': rows_to_dict(draft.get('query') or []),
            'body': draft.get('body') or '', 'body_mode': draft.get('body_mode') or 'json',
            'body_form': rows_to_dict(draft.get('body_fields') or []), 'body_parts': parts_of(draft),
            'graphql': dict(draft.get('graphql') or {}),
            'variables': rows_to_dict(draft.get('variables') or []),
            'assertions': copy.deepcopy(draft.get('assertions') or []), 'extract': copy.deepcopy(draft.get('extract') or []),
            'timeout': draft.get('timeout') or 20, 'follow_redirects': bool(draft.get('follow_redirects')),
            'verify_tls': draft.get('verify_tls', True) is not False,
            'descriptions': descriptions_of(draft), 'disabled': disabled_of(draft),
            'path_params': {k: str(v) for k, v in (draft.get('path_params') or {}).items() if str(v or '').strip()},
            'auth': copy.deepcopy(draft.get('auth') or {'type': 'inherit'}),
            'chat': copy.deepcopy(draft.get('chat'))}
