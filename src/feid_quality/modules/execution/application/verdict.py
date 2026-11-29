"""The AI's verdict on one API or UI case run (CR-1): what is sent to the model about the run — the request and
response or the executed steps, the result of its checks — and, if there is one, the criterion it is judged
against; and reading the answer, which must be {pass, reasoning} or it is refused (never an invented verdict)."""
from __future__ import annotations

import json
import re

MAX_PROMPT_CHARS = 14000

SYSTEM = (
    'Eres un QA senior. Te paso la corrida de un caso de prueba (API o UI) — la petición y la respuesta, o los '
    'pasos ejecutados, y el resultado de sus aserciones — y, si existe, el criterio contra el que debe '
    'evaluarse (una historia de usuario, criterios de aceptación, o una Funcionalidad ligada). Responde SOLO '
    'con un objeto JSON válido, sin texto antes ni después: {"pass": true|false, "reasoning": "..."}. '
    'reasoning: 2-4 frases concretas, en español, citando el paso o la aserción puntual cuando corresponda. '
    'Si no hay criterio explícito, inferilo del nombre del caso, de la petición o los pasos, y de si las '
    'aserciones ya definidas pasaron o no, y decilo en el razonamiento.')


class UnusableAnswer(ValueError):
    """The model answered something that is not the expected verdict."""


def clip(text: str, limit: int = MAX_PROMPT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + '\n… [recortado]'


def transcript(view: dict) -> str:
    """A readable account of one run (an entry view of an API or UI case)."""
    lines = [f'Caso: {view["name"] or view["implementation_id"] or "(sin nombre)"} (tipo {view["kind"] or "api"})']
    if view['kind'] == 'ui':
        for step in view['steps']:
            lines.append(f'Paso {step.get("index", 0) + 1}: {step.get("action", "")} — '
                         f'{"OK" if step.get("passed") else "FALLÓ"}')
    else:
        sent = view['request'] or {}
        if sent:
            lines.append(f'{sent.get("method", "")} {sent.get("url", "")}')
            if sent.get('body') is not None:
                lines.append(f'Body enviado: {clip(str(sent["body"]), 1500)}')
        lines.append(f'HTTP {view["http_status"] if view["http_status"] is not None else "—"}')
        received = view['response'] or {}
        if received.get('body'):
            lines.append(f'Respuesta: {clip(str(received["body"]), 1500)}')
    for item in view['assertions']:
        rule = item.get('rule') or {}
        ok = item.get('passed')
        detail = f' (se esperaba {rule.get("expected")!r}, se obtuvo {item.get("actual")!r})' if not ok else ''
        lines.append(f'Aserción {rule.get("type", "?")}: {"OK" if ok else "FALLÓ" + detail}')
    if view['error']:
        lines.append(f'Error: {view["error"]}')
    return '\n'.join(lines)


def messages(view: dict, criterion: str = '') -> tuple[str, str]:
    """(system, user) as they will be sent, before keeping secrets out of the user part."""
    parts = []
    if (criterion or '').strip():
        parts.append(f'Criterio contra el que evaluar:\n{criterion.strip()}')
    parts.append(f'Corrida:\n{transcript(view)}')
    return SYSTEM, clip('\n\n'.join(parts))


def read_answer(raw: str) -> dict:
    """{pass, reasoning} from the model's answer; UnusableAnswer when it is not that."""
    fenced = re.search(r'```(?:json)?\s*(.*?)```', raw, flags=re.S)
    candidate = fenced.group(1) if fenced else raw
    start, end = candidate.find('{'), candidate.rfind('}')
    if start < 0 or end <= start:
        raise UnusableAnswer('La respuesta del modelo no es el JSON esperado: la respuesta no contiene un objeto JSON')
    try:
        data = json.loads(candidate[start:end + 1])
    except ValueError as exc:
        raise UnusableAnswer(f'La respuesta del modelo no es el JSON esperado: {exc}') from exc
    if not isinstance(data, dict) or 'pass' not in data or 'reasoning' not in data:
        raise UnusableAnswer('La respuesta del modelo no tiene el formato esperado (pass/reasoning).')
    return {'pass': bool(data['pass']), 'reasoning': str(data['reasoning'])}
