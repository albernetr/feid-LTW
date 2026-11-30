"""The evidence of an execution (`execution`, ltw.evidence/1) as the sections an output document asks for (CR-24). It
receives the evidence as data and never learns where it came from."""
from __future__ import annotations

import json

from ..domain import document_blocks as rd
from . import rendering

STATUS_ES = {'passed': 'Pasó', 'failed': 'Falló', 'error': 'Error', 'cancelled': 'Cancelada', 'skipped': 'Omitido'}
STATUS_COLOR = {'passed': '#16a34a', 'failed': '#dc2626', 'error': '#d97706', 'cancelled': '#9ca3af',
                'skipped': '#9ca3af'}
DEFAULT_BODY = [{'field': 'evidence_verdict', 'label': 'Veredicto del modelo'}, {'field': 'evidence_status', 'label': 'Estado'},
                {'field': 'evidence_summary', 'label': 'Resumen'}, {'field': 'evidence_steps', 'label': 'Pasos'}]
FIELDS = frozenset(n['field'] for n in DEFAULT_BODY)
RESPONSE_MAX = 4000


def _badge(status) -> dict:
    return rd.badge(STATUS_ES.get(status, status or ''), STATUS_COLOR.get(status, '#6b7280'))


def _text_of(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)


def _step(step: dict, depth: int = 0) -> dict:
    children = [rd.heading(step.get('name') or 'Paso', level=2 + depth), _badge(step.get('status'))]
    if step.get('duration_ms') is not None:
        children.append(rd.text(f'{step["duration_ms"]} ms'))
    if step.get('error'):
        children.append(rd.text(f'Error: {step["error"]}'))
    if 'request' in step:
        sent = step['request']
        children.append(rd.text(f'{sent.get("method") or ""} {sent.get("url") or ""}'
                                + (f' · HTTP {step["http_status"]}' if step.get('http_status') else '')))
        if sent.get('query'):
            children += [rd.text('Query:'), rd.code(_text_of(sent['query']), 'json')]
        if sent.get('body') is not None:
            children += [rd.text('Body enviado:'), rd.code(_text_of(sent['body']), 'json')]
        if (step.get('response') or {}).get('body'):
            children += [rd.text('Respuesta:'), rd.code(_text_of(step['response']['body'])[:RESPONSE_MAX], 'json')]
        if step.get('assertions'):
            children.append(rd.checks([{'label': a['label'], 'ok': a['passed'], 'detail': a.get('actual')}
                                       for a in step['assertions']]))
    if step.get('ui_steps'):
        children.append(rd.checks([{'label': u['label'], 'ok': u['passed']} for u in step['ui_steps']]))
    if step.get('screenshot'):
        children.append(rd.text(f'Captura: {step["screenshot"]}'))
    if step.get('substeps'):
        children.append(rd.group([_step(s, depth + 1) for s in step['substeps']], indent=True))
    return rd.group(children)


def _resolve(field: str, data: dict):
    verdict = data.get('llm_verdict')
    if field == 'evidence_verdict' and verdict:
        title = '✅ El modelo considera que pasa' if verdict['pass'] else '❌ El modelo considera que no pasa'
        return {'kind': 'blocks', 'items': [rd.banner('#16a34a' if verdict['pass'] else '#dc2626', title, [verdict['reasoning']])]}
    if field == 'evidence_status':
        return {'kind': 'blocks', 'items': [_badge(data['status'])]}
    if field == 'evidence_summary':
        s = data['summary']
        return {'kind': 'cards', 'items': [{'value': s['total'], 'label': 'Pasos'}, {'value': s['passed'], 'label': 'Pasaron'},
                                           {'value': s['failed'], 'label': 'Fallaron'}, {'value': s['skipped'], 'label': 'Omitidos'}]}
    if field == 'evidence_steps' and data['steps']:
        return {'kind': 'blocks', 'items': [_step(s) for s in data['steps']]}
    return None


def blocks(data: dict, body=None, file_path=lambda ref: None) -> list:
    sections = rendering.build_sections(body or DEFAULT_BODY, lambda f: _resolve(f, data), None)
    return rendering.sections_to_blocks(sections, file_path=file_path)
