"""Why a browser test failed, agent-ready (`ltw.failure/1` for a UI run, AGENTS.md): the step that broke with what it was
told to do and what the browser said, the steps around it, where the page was, the evidence kept (capture, trace,
video) and a heuristic diagnosis — plus the same as a ready-to-paste brief. The HTTP counterpart is `failure_report`,
which calls this when the run is a UI one; the shape is the same family (title, case, environment, expected, diagnosis,
where_to_look, repro, fix_goal, brief_markdown) with a `ui` block in place of the request and the response."""
from __future__ import annotations

import json

ASSERTIONS = {'assert_visible', 'assert_not_visible', 'assert_text', 'assert_value', 'assert_url'}
LOCATOR_ACTIONS = {'click', 'fill', 'press', 'check', 'uncheck', 'select_option', 'wait_visible', 'assert_visible',
                   'assert_not_visible', 'assert_text', 'assert_value'}
LABELS = {'navigate': 'ir a', 'click': 'clic en', 'fill': 'escribir en', 'press': 'pulsar en', 'check': 'marcar',
          'uncheck': 'desmarcar', 'select_option': 'elegir una opción en', 'wait_visible': 'esperar a que sea visible',
          'assert_visible': 'verificar que es visible', 'assert_not_visible': 'verificar que no es visible',
          'assert_text': 'verificar el texto de', 'assert_value': 'verificar el valor de',
          'assert_url': 'verificar que la URL contiene'}
EVIDENCE_NOTE = ('Los archivos están en la carpeta de evidencias del workspace y se abren desde el detalle de la '
                 'ejecución; la traza se abre con `npx playwright show-trace <archivo>`.')


def describe_locator(locator: dict | None) -> str:
    if not locator:
        return ''
    kind = locator.get('by')
    if kind == 'role':
        text = f'rol {locator.get("role")}' + (f' «{locator["name"]}»' if locator.get('name') else '')
    else:
        text = {'label': 'etiqueta', 'text': 'texto', 'testid': 'testid', 'placeholder': 'placeholder'}.get(kind, str(kind)) \
            + f' «{locator.get("value", "")}»'
    if locator.get('frame'):
        text += f' dentro del marco {locator["frame"]}'
    if locator.get('first'):
        text += ' (el primero)'
    if locator.get('nth') is not None:
        text += f' (el n.º {locator["nth"]})'
    return text


def describe_step(step: dict | None) -> str:
    """One line a person (or an agent) can read: «clic en rol button «Entrar»», «verificar el texto de … = «Bienvenido»»."""
    if not step:
        return ''
    action = step.get('action', '?')
    parts = [LABELS.get(action, action)]
    if action == 'navigate':
        parts.append(str(step.get('url', '')))
    elif action == 'assert_url':
        parts.append(f'«{step.get("expected", "")}»')
    else:
        parts.append(describe_locator(step.get('locator')))
        if action in ('fill', 'press', 'select_option') and step.get('value') is not None:
            parts.append(f'«{step["value"]}»')
        if action in ('assert_text', 'assert_value'):
            parts.append(f'= «{step.get("expected", "")}»')
    return ' '.join(part for part in parts if part)


def kind_of(view: dict) -> str:
    text = (view['error'] or '').lower()
    if any(s.get('passed') is False for s in view['steps']):
        return 'ui_step'
    return 'unresolved_variable' if 'variables sin resolver' in text else 'error'


def diagnose(kind: str, step: dict | None, error: str, page: dict | None, visited: tuple = ()) -> dict:
    text, action = error or '', (step or {}).get('action')
    url = ((page or {}).get('url') or '').lower()
    hints, category = [], 'unknown'
    if kind == 'unresolved_variable':
        category, hints = 'test_setup', ['Falta un dato de la prueba (variable). No es un fallo del sitio: defínela en el '
                                         'ambiente o al ejecutar.']
    elif 'fuera del host autorizado' in text or 'no se pudo conectar al navegador en vivo' in text.lower():
        category, hints = 'test_setup', ['La prueba va a un host que el ambiente no autoriza (o el navegador en vivo no '
                                         'está abierto): revisa la URL base de la interfaz y los hosts de confianza del '
                                         'ambiente; no es un fallo del sitio.']
    elif 'net::err' in text.lower() or (action == 'navigate' and 'timeout' in text.lower()):
        category, hints = 'network', ['El sitio no respondió a la navegación: ¿está levantado y accesible en esa URL?']
    elif action in ASSERTIONS and text.startswith('AssertionError'):
        category, hints = 'data_mismatch', ['La página cargó pero lo que muestra es distinto de lo esperado: compara con '
                                            'la captura. ¿Cambió el texto, el valor o la ruta a propósito, o es una '
                                            'regresión del sitio?']
    elif 'Timeout' in text and action in LOCATOR_ACTIONS:
        category, hints = 'ui_element', ['No apareció (o no se pudo usar) el elemento a tiempo: ¿cambió su etiqueta, rol o '
                                         'texto?, ¿la pantalla anterior no llegó a cargarlo?, ¿hay algo encima o está '
                                         'deshabilitado? Mira la captura y la traza antes de tocar el locator.']
    elif text:
        category, hints = 'ui_error', ['El navegador falló al ejecutar el paso: lee el mensaje de arriba y la traza.']
    on_purpose = any(url.rstrip('/').endswith(str(target).lower().rstrip('/')) for target in visited if target)
    if kind == 'ui_step' and not on_purpose and any(word in url for word in ('login', 'signin', 'sign-in', 'auth', 'sso')):
        hints.append('La página terminó en una pantalla de acceso: la sesión del ambiente puede haber caducado o el '
                     'sitio ya no la acepta (vuelve a capturar la sesión) — no necesariamente es una regresión.')
    return {'category': category, 'hints': hints, 'heuristic': True}


def _plain(step: dict | None) -> dict | None:
    """The step as written, without the empty fields the editor keeps."""
    if not step:
        return step
    return {k: (_plain(v) if isinstance(v, dict) else v) for k, v in step.items() if v not in ('', None)}


def build(view: dict, environment: dict, flow: tuple[dict | None, list], rerun_command: str | None, base: dict) -> dict:
    """`base`: the parts every failure shares ({format, id, at}); `flow`: (suite_step, previous_steps)."""
    snapshot = view['snapshot'] or {}
    configured = list(snapshot.get('steps') or [])
    kind = kind_of(view)
    ran = view['steps']
    failed = next((s for s in ran if s.get('passed') is False), None)
    index = failed.get('index', ran.index(failed)) if failed else None
    config = configured[index] if index is not None and index < len(configured) else None
    steps = [{'number': (s.get('index', i)) + 1, 'action': s.get('action'),
              'description': describe_step(configured[s.get('index', i)] if s.get('index', i) < len(configured) else None)
              or s.get('action'), 'passed': bool(s.get('passed')),
              **({'screenshot': s['screenshot']} if s.get('screenshot') else {})} for i, s in enumerate(ran)]
    not_run = [{'number': i + 1, 'description': describe_step(step)} for i, step in enumerate(configured)
               if i >= len(ran)]
    page = view.get('page') or None
    name = view['name'] or snapshot.get('name') or ''
    error = view['error'] or ''
    failing_text = describe_step(config)
    title = (f'{name}: ' if name else '') + (f'paso {index + 1} ({failing_text}) → falló' if failed
                                              else 'no pudo ejecutarse')
    assertions = [{'number': i + 1, 'description': describe_step(step)} for i, step in enumerate(configured)
                  if step.get('action') in ASSERTIONS]
    diagnosis = diagnose(kind, config, error, page, tuple(s.get('url') for s in configured if s.get('action') == 'navigate'))
    evidence = {k: v for k, v in (view['evidence'] or {}).items() if v}
    failure = {
        **base, 'kind': kind, 'title': title,
        'case': {'name': name, 'type': 'ui', 'tags': snapshot.get('tags') or [], 'notes': snapshot.get('notes') or ''},
        'suite_step': flow[0], 'previous_steps': flow[1],
        'environment': {'name': environment.get('name'), 'base_url': environment.get('base_url')},
        'ui': {'failed_step': {'number': index + 1, 'action': failed.get('action'), 'description': failing_text,
                               'step': _plain(config), 'error': error} if failed else None,
               'steps': steps, 'not_run': not_run, 'page': page, 'evidence': evidence,
               'step_count': len(configured)},
        'request': None, 'response': None,
        'enrichment_applied': [],
        'expected': {'rules': [a['description'] for a in assertions],
                     'failed': [{'assertion': failing_text, 'rule': config, 'actual': error}] if failed else [],
                     'passed_count': sum(1 for s in ran if s.get('passed'))},
        'error': error or None, 'diagnosis': diagnosis,
        'where_to_look': {'code_hints': snapshot.get('code_hints') or {}, 'contract': None, 'observed_drift': []},
        'repro': {'curl': None, 'ltw': rerun_command},
        'fix_goal': 'Hacer que la prueba de navegador pase sin debilitar sus verificaciones'
                    + (': ' + '; '.join(a['description'] for a in assertions) if assertions else '') + '.',
    }
    failure['brief_markdown'] = brief_markdown(failure)
    return failure


def brief_markdown(f: dict) -> str:
    ui = f['ui']
    lines = [f'# Fallo de prueba de navegador: {f["title"]}', '',
             f'`{f["format"]}` · run `{f["id"]}` · tipo **{f["kind"]}** · diagnóstico (heurístico): '
             f'**{f["diagnosis"]["category"]}**', '', '## Objetivo', f['fix_goal'], '']
    if f.get('suite_step'):
        lines += [f'Paso {f["suite_step"]["index"]} («{f["suite_step"]["alias"]}») de la suite «{f["suite_step"]["suite"]}». '
                  'Pasos previos: ' + (', '.join(f'{p["alias"]}={p["status"]}' for p in f['previous_steps']) or 'ninguno')
                  + '.', '']
    lines += [f'Sitio: «{f["environment"]["name"]}» ({f["environment"]["base_url"]}).', '']
    if ui['failed_step']:
        failed = ui['failed_step']
        lines += [f'## El paso que falló (n.º {failed["number"]} de {ui["step_count"]})', f'- Hacía: {failed["description"]}',
                  '- Definición:', '```json', json.dumps(failed['step'], indent=2, ensure_ascii=False), '```',
                  '- El navegador dijo:', '```', failed['error'], '```', '']
    elif f.get('error'):
        lines += ['## Error', f'```\n{f["error"]}\n```', '']
    if ui.get('page'):
        lines += [f'Página al terminar: {ui["page"].get("url")} · título «{ui["page"].get("title")}»', '']
    lines += ['## Pasos']
    lines += [f'{s["number"]}. {"✓" if s["passed"] else "✗"} {s["description"]}' for s in ui['steps']]
    lines += [f'{s["number"]}. (no se ejecutó) {s["description"]}' for s in ui['not_run']]
    lines += ['']
    if ui['evidence'] or any(s.get('screenshot') for s in ui['steps']):
        lines += ['## Evidencia guardada']
        lines += [f'- {kind}: `{name}`' for kind, name in ui['evidence'].items()]
        lines += [f'- captura del paso {s["number"]}: `{s["screenshot"]}`' for s in ui['steps'] if s.get('screenshot')]
        lines += [EVIDENCE_NOTE, '']
    lines += ['## Diagnóstico (heurístico, no definitivo)'] + [f'- {h}' for h in f['diagnosis']['hints']] + ['']
    hints = f['where_to_look'].get('code_hints') or {}
    lines += ['## Dónde mirar',
              f'- Pista del autor de la prueba: {json.dumps(hints, ensure_ascii=False)}' if hints else
              f'- Sin pistas de código en la especificación: busca la pantalla o el componente que usa lo del paso que '
              f'falló en el sitio «{f["environment"]["name"]}».']
    if f['repro'].get('ltw'):
        lines += ['', '## Cómo reproducir', '```bash', f['repro']['ltw'], '```']
    lines += ['', '## Reglas', '- Corrige el **sitio**; no debilites ni borres las verificaciones ni cambies el locator solo '
              'para que pase, salvo que la pantalla haya cambiado a propósito (en ese caso dilo explícitamente).',
              '- Después de corregir, vuelve a ejecutar la prueba y confirma que pasa.']
    return '\n'.join(lines)
