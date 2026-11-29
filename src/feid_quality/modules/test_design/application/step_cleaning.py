"""Cleaning the steps of a test case and naming what is materialized from them (CR-9), moved from the v1 `core` as it was."""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlparse

STEP_TYPES = ('manual', 'api', 'ui')


STEP_TECHNICAL_API_KEYS = ('method', 'path', 'headers', 'query', 'variables', 'body', 'extract', 'assertions')


HTTP_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS')


def _clean_step_kv(value):
    """Mismo criterio que _clean_custom_fields: dict str->str, descarta claves vacías. Para los pares de
    negocio (`data`) y el mapping (campo de negocio -> ubicación técnica) de un step."""
    result = {}
    for key, v in (value or {}).items():
        key = (key or '').strip()
        if key:
            result[key] = v
    return result


def _clean_step_technical(value, step_type):
    """La parte «técnica» de un step (ver pages/test_case_specs.py: step_config_dialog) — reusa el MISMO
    esquema que ya usan los Casos ejecutables (ver cases.py/ui_cases.py), nunca uno inventado aparte: un step
    con su técnica completa es, literalmente, un Caso ejecutable en borrador. No valida nada acá (la
    validación en vivo ya la hace assertion_rows/validate_assertion_rule en el editor — igual que un Caso real
    tampoco se valida centralizado en core.py). Nunca importa `automation` acá (automation.py ya importa
    core.py — importarlo de vuelta sería un ciclo); por eso la limpieza del lado UI es genérica, no la valida
    contra STEP_ACTIONS (esa validación vive en automation.validate_steps, del lado de la UI)."""
    value = value if isinstance(value, dict) else {}
    if step_type == 'api':
        cleaned = {'method': value.get('method') if value.get('method') in HTTP_METHODS else 'GET',
                  'path': (value.get('path') or '').strip(),
                  'headers': _clean_step_kv(value.get('headers')), 'query': _clean_step_kv(value.get('query')),
                  'variables': _clean_step_kv(value.get('variables')), 'body': value.get('body'),
                  'extract': value.get('extract') if isinstance(value.get('extract'), list) else [],
                  'assertions': value.get('assertions') if isinstance(value.get('assertions'), list) else []}
        # «Prueba de éxito» de la última ejecución (ver pages/test_case_specs.py: run_step) — internos, nunca
        # editados a mano, por eso se preservan tal cual si vienen, sin validar su forma. Sirven para que
        # materialize_spec_steps_as_flow sepa qué steps ya se probaron y con qué ambiente, y para invalidar esa
        # prueba por snapshot (ver _step_is_proven) en vez de tener que resetearla a mano en cada widget que
        # edita la técnica.
        if value.get('last_run_status') == 'passed':
            cleaned['last_run_status'] = 'passed'
            cleaned['last_run_environment_id'] = value.get('last_run_environment_id')
            cleaned['last_run_snapshot'] = value.get('last_run_snapshot')
        return cleaned
    if step_type == 'ui':
        action = (value.get('action') or '').strip()
        if not action:
            return {}
        cleaned = {'action': action}
        locator = value.get('locator')
        if isinstance(locator, dict) and (locator.get('by') or '').strip():
            cleaned['locator'] = {'by': locator['by'].strip(), 'value': (locator.get('value') or '').strip(),
                                  'role': (locator.get('role') or '').strip()}
        for key in ('value', 'expected', 'url'):
            v = (value.get(key) or '').strip()
            if v:
                cleaned[key] = v
        return cleaned
    return {}   # 'manual': sin sección técnica


def _clean_test_steps(steps):
    result = []
    for entry in (steps or []):
        if not isinstance(entry, dict):
            continue
        action = (entry.get('action') or '').strip()
        expected = (entry.get('expected') or '').strip()
        step_type = entry.get('type') if entry.get('type') in STEP_TYPES else 'manual'
        data = _clean_step_kv(entry.get('data'))
        mapping = _clean_step_kv(entry.get('mapping'))
        technical = _clean_step_technical(entry.get('technical'), step_type)
        if not (action or expected or data or mapping or technical):
            continue
        step = {'action': action, 'expected': expected, 'type': step_type, 'data': data, 'mapping': mapping,
                'technical': technical}
        if entry.get('id'):
            step['id'] = entry['id']
        result.append(step)
    return result


def _step_is_proven(technical):
    """Un step API cuenta como «ya probado» solo si la ÚLTIMA ejecución exitosa (ver run_step en
    pages/test_case_specs.py) coincide EXACTAMENTE con la técnica actual — si se editó cualquier cosa después
    de probarlo (method/path/headers/body/aserciones/...), el snapshot ya no calza y deja de contar, sin que
    haga falta invalidar el flag a mano en cada widget que edita la técnica."""
    if technical.get('last_run_status') != 'passed':
        return False
    snapshot = technical.get('last_run_snapshot')
    current = {k: technical.get(k) for k in STEP_TECHNICAL_API_KEYS}
    return snapshot == current


def _truncate_label(text, limit=30):
    """Trunca un texto a ~`limit` caracteres (con '…') para que un nombre compuesto siga siendo corto."""
    text = (text or '').strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def _step_short_label(step):
    """Resumen corto y legible del step (su `action`) para usar en el nombre del Caso materializado."""
    return _truncate_label(step.get('action'))


def _materialized_step_name(tc, story, index, step):
    """HU · Criterio · TC · Paso N · resumen corto del step — cada segmento se omite si no aplica (sin
    Historia ligada, sin criterio ligado, o sin texto de step). `story` ya viene resuelta (o None)."""
    parts = []
    if story and story.get('code'):
        parts.append(story['code'])
    criteria_ids = tc.get('criteria_ids') or []
    if story and criteria_ids:
        criterion = next((c for c in (story.get('criteria') or []) if c['id'] == criteria_ids[0]), None)
        if criterion and criterion.get('code'):
            parts.append(criterion['code'])
    parts.append(tc['code'])
    parts.append(f'Paso {index}')
    label = _step_short_label(step)
    if label:
        parts.append(label)
    return ' · '.join(parts)
