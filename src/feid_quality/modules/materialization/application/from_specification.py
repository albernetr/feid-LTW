"""What is made from the proven steps of a test specification (CR-9): a test per step and the flow that runs them in
order. Their names say where they come from; what they were made from is in `attributes`, so a name may change
without making another one."""
from __future__ import annotations

LABEL_LIMIT = 30
SOURCE = 'materialized_from'          # the specification's code (the flow) or code#position (a test)
SOURCE_STEP = 'materialized_step'     # the test step's id: it stays when the steps are reordered
TAG = 'especificación'


def short(text: str, limit: int = LABEL_LIMIT) -> str:
    text = (text or '').strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def test_title(code: str, position: int, action: str, requirement_code: str = '', criterion_code: str = '') -> str:
    return ' · '.join(p for p in (requirement_code, criterion_code, code, f'Paso {position}', short(action)) if p)


def flow_title(code: str, title: str, requirement_code: str = '') -> str:
    return ' · '.join(p for p in (requirement_code, code, short(title)) if p)


def source_of(code: str, position: int) -> str:
    return f'{code}#{position}'


def test_of(tests, step_id: str, source: str):
    """The test made before from that step: by the step itself or, made before steps were noted, by its position."""
    return next((t for t in tests if t.attributes.get(SOURCE_STEP) == step_id), None) or \
        next((t for t in tests if t.attributes.get(SOURCE) == source and not t.attributes.get(SOURCE_STEP)), None)
