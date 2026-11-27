"""The vocabulary of a browser test: the actions a UI step can take and how it points to an element. Moved from
the v1 `automation` (E6.3b); `execution` carries the steps out."""
from __future__ import annotations

__all__ = ['LOCATOR_KINDS', 'STEP_ACTIONS', 'ui_steps_problems']

LOCATOR_KINDS = ('label', 'text', 'role', 'testid', 'placeholder')
STEP_ACTIONS = {
    'navigate': {'label': 'Ir a URL', 'needs': ['url']},
    'click': {'label': 'Clic', 'needs': ['locator']},
    'fill': {'label': 'Escribir texto', 'needs': ['locator', 'value']},
    'press': {'label': 'Presionar tecla', 'needs': ['locator', 'value']},
    'check': {'label': 'Marcar casilla', 'needs': ['locator']},
    'uncheck': {'label': 'Desmarcar casilla', 'needs': ['locator']},
    'select_option': {'label': 'Elegir opción', 'needs': ['locator', 'value']},
    'wait_visible': {'label': 'Esperar visible', 'needs': ['locator']},
    'assert_visible': {'label': 'Verificar visible', 'needs': ['locator']},
    'assert_not_visible': {'label': 'Verificar oculto', 'needs': ['locator']},
    'assert_text': {'label': 'Verificar texto', 'needs': ['locator', 'expected']},
    'assert_value': {'label': 'Verificar valor', 'needs': ['locator', 'expected']},
    'assert_url': {'label': 'Verificar URL contiene', 'needs': ['expected']},
}


def ui_steps_problems(steps) -> list[str]:
    """What is wrong with a list of UI steps, in words for a person (empty when they are valid)."""
    problems = []
    if not isinstance(steps, list) or not steps:
        return ['El caso necesita al menos un paso']
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.get('action') not in STEP_ACTIONS:
            problems.append(f'Paso {index}: acción no soportada «{step.get("action") if isinstance(step, dict) else step}»')
            continue
        for need in STEP_ACTIONS[step['action']]['needs']:
            if need == 'locator':
                spec = step.get('locator')
                if not isinstance(spec, dict) or spec.get('by') not in LOCATOR_KINDS:
                    problems.append(f'Paso {index}: locator inválido')
                elif spec['by'] == 'role' and not spec.get('role'):
                    problems.append(f'Paso {index}: el locator de rol requiere el rol')
                elif spec['by'] != 'role' and not spec.get('value'):
                    problems.append(f'Paso {index}: el locator requiere un valor')
            elif step.get(need) in (None, ''):
                problems.append(f'Paso {index}: falta «{need}»')
    return problems
