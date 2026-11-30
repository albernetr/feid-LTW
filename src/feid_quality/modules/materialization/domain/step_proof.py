"""Whether a step was proven (CR-9): its last try passed and the request is still exactly the one that passed. The
proof travels with the technical part and stops counting by itself as soon as anything of the request changes."""
from __future__ import annotations

from feid_quality.shared_kernel.errors import InvalidValue

from .implementation import PROOF_KEYS, StepKind, clean_technical

REQUEST_KEYS = ('method', 'path', 'headers', 'query', 'variables', 'body', 'extract', 'assertions')


def _request(technical: dict) -> dict:
    cleaned = clean_technical(StepKind.HTTP, {k: technical[k] for k in technical if k not in PROOF_KEYS})
    return {k: cleaned.get(k) for k in REQUEST_KEYS}


def proof(technical: dict, environment_id: str) -> dict:
    """What a passed try leaves in the technical part of an HTTP step."""
    return {'last_run_status': 'passed', 'last_run_environment_id': environment_id,
            'last_run_snapshot': _request(technical)}


def is_proven(kind: StepKind, technical: dict | None) -> bool:
    technical = technical or {}
    if kind is not StepKind.HTTP or technical.get('last_run_status') != 'passed':
        return False
    try:
        return _request(technical.get('last_run_snapshot') or {}) == _request(technical)
    except InvalidValue:
        return False
