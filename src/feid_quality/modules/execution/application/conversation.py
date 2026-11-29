"""One turn of a conversation with a chatbot over HTTP (CR-3): the request's body carries the person's message and the
thread, at the paths its mapping says; the answer gives the bot's reply, the thread to keep and, optionally, quick
reply options. The mapping: message_path, thread_request_path, thread_response_path, reply_path, options_path."""
from __future__ import annotations

import copy
import json

from feid_quality.shared_kernel.errors import InvalidValue

from ..domain.json_paths import PathError, extract_path, set_path

OPTION_KEYS = ('label', 'text', 'title', 'name', 'value', 'id')


def turn_body(body, chat: dict, message: str, thread_id: str) -> dict:
    """The body of the turn: the base body (an object) with the message and the thread. On the first turn, a value
    the base body already has at the thread's path (say {{seq:conversacion}}) is kept; it is only emptied when that
    path does not exist."""
    body = copy.deepcopy(body) if isinstance(body, dict) else {}
    try:
        set_path(body, chat['message_path'], message)
        if thread_id:
            set_path(body, chat['thread_request_path'], thread_id)
        else:
            try:
                extract_path(body, chat['thread_request_path'])
            except PathError:
                set_path(body, chat['thread_request_path'], '')
    except ValueError as exc:
        raise InvalidValue(f'No se pudo armar la petición: {exc}') from exc
    return body


def saved_turn_body(body, chat: dict, message: str) -> dict:
    """The body of a turn kept as a test: its message, and an empty thread that its flow fills from the step before."""
    body = copy.deepcopy(body) if isinstance(body, dict) else {}
    try:
        set_path(body, chat['message_path'], message)
        set_path(body, chat['thread_request_path'], '')
    except ValueError as exc:
        raise InvalidValue(f'No se pudo armar la petición: {exc}') from exc
    return body


def saved_turn_checks(chat: dict, http_status: int) -> list[dict]:
    """What a turn kept as a test checks: the code it got, and that a reply and a thread come back."""
    return [{'type': 'status', 'expected': http_status}, {'type': 'json_exists', 'path': chat['reply_path']},
            {'type': 'json_exists', 'path': chat['thread_response_path']}]


def thread_from(step_alias: str, chat: dict) -> list[dict]:
    """The rule that carries the thread from the step before into this one."""
    return [{'action': 'set', 'target': 'body', 'path': chat['thread_request_path'],
             'source': {'type': 'step', 'step': step_alias, 'path': chat['thread_response_path']}}]


def option_labels(raw) -> list[str]:
    """Quick reply options as texts to show and send. The field with the text changes from bot to bot, so common
    names are tried in order; a plain string in the list is used as it is."""
    if not isinstance(raw, list):
        return []
    labels = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            labels.append(item.strip())
        elif isinstance(item, dict):
            for key in OPTION_KEYS:
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    labels.append(value.strip())
                    break
    return labels


def read_answer(raw_body: str, chat: dict, http_status) -> dict:
    """{reply, thread_id (None: it did not come), thread_warning, options, problem (the answer is not JSON)}."""
    try:
        parsed = json.loads(raw_body)
    except (TypeError, ValueError):
        return {'reply': None, 'thread_id': None, 'thread_warning': None, 'options': [],
                'problem': f'HTTP {http_status}: la respuesta no es JSON'}
    try:
        reply = extract_path(parsed, chat['reply_path'])
    except PathError:
        reply = f'(no se encontró «{chat["reply_path"]}» en la respuesta; HTTP {http_status})'
    thread_id, thread_warning = None, None
    try:
        thread_id = str(extract_path(parsed, chat['thread_response_path']))
    except PathError:
        thread_warning = (f'No se encontró «{chat["thread_response_path"]}» en la respuesta: el hilo no avanzó, va a '
                          'salir vacío en el próximo mensaje.')
    options = []
    options_path = (chat.get('options_path') or '').strip()
    if options_path:
        try:
            options = option_labels(extract_path(parsed, options_path))
        except PathError:
            pass   # this turn brought no options at that path: not an error
    return {'reply': reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False), 'thread_id': thread_id,
            'thread_warning': thread_warning, 'options': options, 'problem': None}
