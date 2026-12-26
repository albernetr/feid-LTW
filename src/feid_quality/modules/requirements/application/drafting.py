"""What the AI model is asked to draft of a requirement (CR-8) and how its answer is read: a user story with its
acceptance criteria, from a description. An answer is a draft for a person to review, never something saved."""
from __future__ import annotations

from feid_quality.shared_kernel.errors import InvalidValue
from feid_quality.shared_kernel.model_text import clip

GENERATE_STORY_SYSTEM = (
    'Eres un analista de QA/negocio senior, redactando una Historia de Usuario de nivel profesional (no un '
    'borrador mínimo). Convertís una descripción en una Historia completa. Responde SOLO con un objeto JSON '
    'válido, sin texto antes ni después: {"title": "...", "as_a": "...", "i_want": "...", "so_that": "...", '
    '"criteria": [{"text": "resumen corto del escenario", "given": "...", "when": "...", "then": "..."}, ...], '
    '"definition_of_ready": ["...", "..."], "definition_of_done": ["...", "..."], "business_rules": "...", '
    '"assumptions": "...", "risks": "...", "out_of_scope": "..."}. title: corto y descriptivo. as_a/i_want/so_that: '
    'el formato clásico Como/Quiero/Para, cada uno una frase — pero cada campo lleva SOLO su contenido, SIN '
    'repetir la palabra "Como"/"Quiero"/"Para" al principio (esa palabra ya la pone la pantalla al mostrarlo): '
    'as_a="cliente que olvidó su contraseña" (no "Como cliente..."), i_want="recuperarla por email" (no "Quiero '
    'recuperarla..."), so_that="pueda volver a acceder a su cuenta" (no "Para que pueda..."). criteria: 3 a 6 '
    'escenarios en formato Gherkin (Dado/Cuando/Entonces), concretos y verificables — incluye AL MENOS un '
    'escenario negativo o de borde (datos inválidos, permisos, límites, etc.), no solo el camino feliz. '
    'definition_of_ready: 2 a 4 condiciones para poder empezar a trabajar la historia (p. ej. "Diseño aprobado", '
    '"Dependencias resueltas"). definition_of_done: 2 a 4 condiciones para considerarla realmente terminada '
    '(p. ej. "Pruebas automatizadas pasando", "Documentación actualizada"). business_rules/assumptions/risks/'
    'out_of_scope: una frase cada uno (o cadena vacía si la descripción no da para inferirlo — NUNCA inventes '
    'contenido que la descripción no sugiera). No inventes datos que la descripción no sugiera. Responde en '
    'español.')

TEXT_KEYS = ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions', 'risks', 'out_of_scope')
CHECKLIST_KEYS = ('definition_of_ready', 'definition_of_done')


def story_messages(description: str, feature: dict | None = None) -> tuple[str, str]:
    if not (description or '').strip():
        raise InvalidValue('Describe la historia de usuario que quieres generar.')
    parts = [f'Descripción de la historia de usuario a crear:\n{description.strip()}']
    if feature:
        parts.append(f'Funcionalidad de negocio a la que pertenece: {feature.get("name", "")} — {feature.get("description", "")}')
    return GENERATE_STORY_SYSTEM, clip('\n\n'.join(parts))


def story_problems(data) -> list[str]:
    if not isinstance(data, dict):
        return ['La respuesta no es un objeto JSON']
    problems = []
    if not str(data.get('title') or '').strip():
        problems.append('Falta "title"')
    if data.get('criteria') is not None and not isinstance(data['criteria'], list):
        problems.append('"criteria" debe ser una lista')
    return problems


def _criteria(raw) -> list[dict]:
    criteria = []
    for c in (raw or []):
        if isinstance(c, dict):
            found = {key: str(c.get(key, '')).strip() for key in ('text', 'given', 'when', 'then')}
        else:
            found = {'text': str(c).strip(), 'given': '', 'when': '', 'then': ''}
        if any(found.values()):
            criteria.append(found)
    return criteria


def read_story(data: dict) -> dict:
    return {'title': str(data.get('title', '')).strip(),
            **{key: str(data.get(key, '')).strip() for key in TEXT_KEYS},
            'criteria': _criteria(data.get('criteria')),
            **{key: [str(x).strip() for x in (data.get(key) or []) if str(x).strip()] for key in CHECKLIST_KEYS}}


def attributes_of(draft: dict, declared) -> dict:
    """What the draft says, as the schema fields that exist to keep it."""
    values = {key: draft.get(key) or '' for key in TEXT_KEYS}
    values.update({key: [{'text': text, 'done': False} for text in (draft.get(key) or [])] for key in CHECKLIST_KEYS})
    return {k: v for k, v in values.items() if k in declared and v}
