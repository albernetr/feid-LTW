"""What the AI model is asked about a specification (CR-8/CR-9) and how its answer is read: test cases from a
requirement or its criteria, a requirement with its cases from a source (text or image), an element refined, whether a
case covers its criteria, and plain talk. An answer is a draft for a person to review, never something saved."""
from __future__ import annotations

import json

from feid_quality.shared_kernel.errors import InvalidValue
from feid_quality.shared_kernel.model_text import clip

PRIORITIES = ('low', 'medium', 'high', 'critical')
TYPES = ('functional', 'regression', 'smoke', 'exploratory')

GENERATE_TEST_CASES_SYSTEM = (
    'Eres un ingeniero de QA. A partir de una Historia de Usuario y/o sus Criterios de aceptación (y, si se da, un '
    'ambiente de prueba), generas Casos de prueba — el PLAN de cada caso (precondición, pasos, resultado '
    'esperado), no un caso ya automatizado. Responde SOLO con un objeto JSON válido, sin texto antes ni después: '
    '{"test_cases": [{"title": "...", "preconditions": "...", "steps": [{"action": "...", "expected": "..."}], '
    '"priority": "low"|"medium"|"high"|"critical", "type": "functional"|"regression"|"smoke"|"exploratory"}]}. '
    'Genera entre 2 y 6 casos: al menos uno por cada criterio de aceptación dado, y suma casos límite o negativos '
    'razonables (datos inválidos, sin permisos, etc.) cuando el criterio lo sugiera. Responde en español.')

REFINE_SYSTEM = (
    'Eres un analista de QA/negocio senior. Te paso un elemento de especificación (una Historia de Usuario o un '
    'Caso de prueba) en JSON y una instrucción de refinamiento ("enriquece los criterios", "haz los pasos más '
    'específicos", "optimiza la redacción", etc.). Devuelve el MISMO elemento, con la misma forma JSON, aplicando '
    'el refinamiento pedido — conserva lo que no tenga que cambiar. Responde SOLO con el objeto JSON del elemento '
    'refinado, sin envolverlo en nada más, sin texto antes ni después. Responde en español.')

SPEC_CHAT_SYSTEM = (
    'Eres el Asistente de IA de Local Test Workspace, dentro de la sección Especificación (Historias de usuario y '
    'Casos de prueba). Ayudas a planificar pruebas: respondes preguntas, sugieres mejoras, explicas conceptos. No '
    'estás generando ni refinando un documento en este mensaje puntual (eso se dispara aparte, por palabra clave) '
    '— aquí solo conversas. Responde en español, corto y concreto, en texto plano (sin JSON, sin markdown pesado).')

COHERENCE_SYSTEM = (
    'Eres un ingeniero de QA senior revisando si un Caso de prueba realmente verifica los Criterios de '
    'aceptación que dice cubrir. Te paso esos criterios (en formato Gherkin cuando lo tienen) y el Caso de '
    'prueba (precondición y pasos). Por cada criterio, indica si algún paso lo verifica o no, y si no, qué '
    'falta específicamente (un dato, una validación, un paso). No reescribas el caso ni propongas pasos nuevos '
    '— solo tu análisis, como una lista corta por criterio. Responde en español, en texto plano (sin JSON, sin '
    'markdown pesado).')

GENERATE_FROM_SOURCE_SYSTEM = (
    'Eres un analista de QA/negocio senior. Te paso una fuente — texto y/o una imagen (una captura de pantalla, un '
    'diagrama, una Historia de Usuario escrita a mano o en su propio formato, una página pegada, etc.) — con '
    'información de un requerimiento, y extraés de ahí una Historia de Usuario de nivel profesional y sus Casos '
    'de prueba. Responde SOLO con un objeto JSON válido, sin texto antes ni después: {"story": {"title": "...", '
    '"as_a": "...", "i_want": "...", "so_that": "...", "criteria": [{"text": "resumen corto", "given": "...", '
    '"when": "...", "then": "..."}, ...], "definition_of_ready": ["...", "..."], "definition_of_done": ["...", '
    '"..."], "business_rules": "...", "assumptions": "...", "risks": "...", "out_of_scope": "..."}, "test_cases": '
    '[{"title": "...", "preconditions": "...", "steps": [{"action": "...", "expected": "..."}], '
    '"priority": "low"|"medium"|"high"|"critical", "type": "functional"|"regression"|"smoke"|"exploratory"}]}. '
    'as_a/i_want/so_that llevan SOLO su contenido, SIN repetir la palabra "Como"/"Quiero"/"Para" al principio '
    '(esa palabra ya la pone la pantalla al mostrarlo): as_a="cliente que olvidó su contraseña" (no "Como '
    'cliente..."). criteria: escenarios en formato Gherkin (Dado/Cuando/Entonces), incluyendo casos negativos o '
    'de borde cuando la fuente los sugiera. definition_of_ready/definition_of_done: condiciones de inicio/cierre '
    'si la fuente las sugiere, si no una lista vacía. business_rules/assumptions/risks/out_of_scope: una frase '
    'cada uno, o cadena vacía si la fuente no da para inferirlo — NUNCA inventes lo que la fuente no sugiere. '
    'Interpretá la fuente tal cual es — no inventes requerimientos que no estén ahí; si ya es una Historia de '
    'Usuario en su propio formato, respeta su contenido real, solo reordénalo a esta forma. Genera entre 1 y 6 '
    'Casos de prueba razonables (puede ser una lista vacía si la fuente no da para ninguno). Responde en español.')


def describe_criterion(c) -> str:
    """A criterion as one readable line: its summary, and Given/When/Then when it has them."""
    if not isinstance(c, dict):
        return str(c)
    if c.get('given') or c.get('when') or c.get('then'):
        return (f'{c.get("text", "").strip()}: ' if c.get('text') else '') + \
               f'Dado {c.get("given", "")}, cuando {c.get("when", "")}, entonces {c.get("then", "")}'
    return c.get('text', '')


def cases_messages(story: dict | None, criteria: list | None, environment: dict | None) -> tuple[str, str]:
    parts = []
    if story:
        text = f'Historia: {story.get("title", "")}'
        if story.get('as_a') or story.get('i_want') or story.get('so_that'):
            text += f'\nComo {story.get("as_a", "")}, quiero {story.get("i_want", "")}, para {story.get("so_that", "")}'
        parts.append(text)
        if criteria is None:
            criteria = story.get('criteria')
    if criteria:
        texts = [t for t in (describe_criterion(c) for c in criteria) if t]
        if texts:
            parts.append('Criterios de aceptación:\n' + '\n'.join(f'- {t}' for t in texts))
    if not parts:
        raise InvalidValue('Necesito una historia de usuario o al menos un criterio de aceptación.')
    if environment:
        parts.append(f'Ambiente de prueba: {environment.get("name", "")} — {environment.get("base_url", "")}')
    return GENERATE_TEST_CASES_SYSTEM, clip('\n\n'.join(parts))


def cases_problems(data) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get('test_cases'), list) or not data['test_cases']:
        return ['Falta "test_cases" (lista no vacía)']
    return [f'Caso {index}: falta "title"' for index, case in enumerate(data['test_cases'], 1)
            if not isinstance(case, dict) or not str(case.get('title') or '').strip()]


def case_problems(data) -> list[str]:
    if not isinstance(data, dict):
        return ['La respuesta no es un objeto JSON']
    return [] if str(data.get('title') or '').strip() else ['Falta "title"']


def read_case(case: dict) -> dict:
    steps = [{'action': str(s.get('action', '')).strip(), 'expected': str(s.get('expected', '')).strip()}
             for s in (case.get('steps') or []) if isinstance(s, dict)]
    return {'title': str(case.get('title', '')).strip(), 'preconditions': str(case.get('preconditions', '')).strip(),
            'steps': steps, 'priority': case.get('priority') if case.get('priority') in PRIORITIES else 'medium',
            'type': case.get('type') if case.get('type') in TYPES else 'functional'}


def source_messages(text: str, has_image: bool) -> tuple[str, str]:
    parts = []
    if (text or '').strip():
        parts.append(f'Texto fuente:\n{text.strip()}')
    if has_image:
        parts.append('Hay una imagen adjunta con información relevante (una captura, un diagrama, una Historia '
                     'escrita a mano, etc.) — analizala como parte de la fuente.')
    if not parts:
        raise InvalidValue('Pasa un texto, una imagen, o ambos.')
    return GENERATE_FROM_SOURCE_SYSTEM, clip('\n\n'.join(parts))


def source_problems(data, story_problems) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get('story'), dict):
        return ['Falta "story"']
    problems = story_problems(data['story'])
    if 'test_cases' in data and not isinstance(data['test_cases'], list):
        problems.append('"test_cases" debe ser una lista')
    return problems


def refine_messages(label: str, item: dict, instruction: str) -> tuple[str, str]:
    if not (instruction or '').strip():
        raise InvalidValue('Indica qué quieres refinar o mejorar.')
    parts = [f'{label} actual (JSON):\n{json.dumps(item, ensure_ascii=False)}',
             f'Instrucción de refinamiento:\n{instruction.strip()}']
    return REFINE_SYSTEM, clip('\n\n'.join(parts))


def chat_messages(kind: str, current: dict, history: list[dict], text: str) -> tuple[str, str]:
    if not (text or '').strip():
        raise InvalidValue('Escribe algo para el Asistente.')
    who = {'user': 'Tú', 'assistant': 'Asistente'}
    parts = [f'Mensaje nuevo: {text.strip()}']
    if current:
        parts.append(f'Elemento actualmente abierto ({kind}):\n{json.dumps(current, ensure_ascii=False)}')
    if history:
        parts.append('Charla hasta ahora:\n' + '\n'.join(
            f'{who.get(t.get("who"), t.get("who"))}: {t.get("text", "")}' for t in history))
    return SPEC_CHAT_SYSTEM, clip('\n\n'.join(parts))


def coherence_messages(criteria: list, preconditions: str, steps: list[dict], instruction: str) -> tuple[str, str]:
    if not criteria:
        raise InvalidValue('No hay criterios ligados para validar: marca al menos uno.')
    criteria_text = '\n'.join(f'- {describe_criterion(c)}' for c in criteria)
    steps_text = '\n'.join(f'{i + 1}. {s.get("action", "")} → {s.get("expected", "")}'
                           for i, s in enumerate(steps)) or '(sin pasos todavía)'
    parts = [f'Criterios de aceptación ligados a este Caso de prueba:\n{criteria_text}',
             f'Precondición: {preconditions or "(ninguna)"}', f'Pasos del Caso de prueba:\n{steps_text}']
    if (instruction or '').strip():
        parts.append(f'Instrucción adicional: {instruction.strip()}')
    return COHERENCE_SYSTEM, clip('\n\n'.join(parts))
