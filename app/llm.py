"""Optional language-model assistant. Nothing here runs unless the user configures a connection; without valid credentials/URL the feature stays off.

Two wire protocols cover everything: OpenAI-compatible chat completions (Ollama, Docker Model Runner, LM Studio, vLLM, llama.cpp, Podman, OpenAI,
Azure AI Foundry...) and Anthropic Messages. Plain httpx, no SDKs. The API key lives in the OS credential store like every other secret.
Whatever the model returns is advice: generated specs go through the same validator as any agent spec and nothing is saved without a person accepting it."""
import json
import re
from feid_quality.platform.llm import transport as _transport
from . import core, v2_bridge

SETTING = 'llm_config'
KEY_SECRET = 'LTW_LLM_API_KEY'
# Moved to feid_quality.platform.llm.transport (ADR-0004, M3): protocols, presets and the wire round trip.
PROTOCOLS, AUTH_STYLES, LOCAL_HOSTS, PRESETS = _transport.PROTOCOLS, _transport.AUTH_STYLES, _transport.LOCAL_HOSTS, _transport.PRESETS
MAX_PROMPT_CHARS = 14000
MAX_OUTPUT_TOKENS = _transport.MAX_OUTPUT_TOKENS
LLMError = _transport.ModelError
is_local = _transport.is_local


# --------------------------------------------------------------------------- configuration

def get_config():
    config = core.get_setting(SETTING) or {}
    return {'preset': config.get('preset', 'ollama'), 'protocol': config.get('protocol', 'openai'), 'base_url': config.get('base_url', ''),
            'model': config.get('model', ''), 'auth': config.get('auth', 'none'), 'allow_cloud': bool(config.get('allow_cloud', False)),
            'timeout': float(config.get('timeout', 120))}


def save_config(config, api_key=None):
    """Stores the connection (without the key). api_key: str replaces it, '' keeps the stored one, None leaves it alone."""
    clean = {'preset': config.get('preset', 'custom'), 'protocol': config.get('protocol', 'openai'), 'base_url': (config.get('base_url') or '').strip(),
             'model': (config.get('model') or '').strip(), 'auth': config.get('auth', 'none'), 'allow_cloud': bool(config.get('allow_cloud', False)),
             'timeout': float(config.get('timeout') or 120)}
    if clean['protocol'] not in PROTOCOLS or clean['auth'] not in AUTH_STYLES:
        raise ValueError('Protocolo o tipo de autenticación no reconocido')
    if not re.match(r'^https?://[^\s/]+', clean['base_url']):
        raise ValueError('La URL debe empezar por http:// o https://')
    if not clean['model']:
        raise ValueError('Indica el modelo (o el nombre del despliegue)')
    if not 5 <= clean['timeout'] <= 600:
        raise ValueError('El tiempo de espera debe estar entre 5 y 600 segundos')
    core.set_setting(SETTING, clean)
    if api_key:
        v2_bridge.invoke('governance.secrets.store', {'name': KEY_SECRET, 'value': api_key})
    return clean


def clear_config():
    v2_bridge.invoke('governance.secrets.forget', {'name': KEY_SECRET})
    core.delete('settings', SETTING)


# --------------------------------------------------------------------------- registered models (several, switch on demand)
# Each profile is its own saved connection with its own key. "Activating" one copies it into the single live connection
# above (and its key, never leaving two keys live for the same slot) so every existing call (ask/status/explain_failure/
# generate_spec) keeps working unchanged, from anywhere in the app that already uses llm.ask()/llm.status().

ACTIVE_PROFILE_SETTING = 'llm_active_profile'
PROFILE_FIELDS = ('preset', 'protocol', 'base_url', 'model', 'auth', 'allow_cloud', 'timeout')


def profile_secret_name(profile_id):
    return f'LTW_LLM_PROFILE_{profile_id}'


def list_profiles():
    return sorted(core.list_items('llm_profiles'), key=lambda p: (p.get('name') or '').lower())


def get_profile(profile_id):
    return core.get('llm_profiles', profile_id) if profile_id else None


def active_profile_id():
    return core.get_setting(ACTIVE_PROFILE_SETTING)


def save_profile(profile, api_key=None):
    """Registers or updates a named model so it can be picked later without retyping URL/key. api_key: str replaces
    it, falsy leaves the profile's own stored key untouched."""
    profile_id = profile.get('id') or core.uid()
    clean = {'id': profile_id, 'name': (profile.get('name') or '').strip(), 'preset': profile.get('preset', 'custom'),
             'protocol': profile.get('protocol', 'openai'), 'base_url': (profile.get('base_url') or '').strip(),
             'model': (profile.get('model') or '').strip(), 'auth': profile.get('auth', 'none'),
             'allow_cloud': bool(profile.get('allow_cloud', False)), 'timeout': float(profile.get('timeout') or 120)}
    if not clean['name']:
        raise ValueError('Indica un nombre para identificar este modelo (p. ej. «Foundry — GPT-6-Astra»)')
    if clean['protocol'] not in PROTOCOLS or clean['auth'] not in AUTH_STYLES:
        raise ValueError('Protocolo o tipo de autenticación no reconocido')
    if not re.match(r'^https?://[^\s/]+', clean['base_url']):
        raise ValueError('La URL debe empezar por http:// o https://')
    if not clean['model']:
        raise ValueError('Indica el modelo (o el nombre del despliegue)')
    if not 5 <= clean['timeout'] <= 600:
        raise ValueError('El tiempo de espera debe estar entre 5 y 600 segundos')
    if any(p['name'].strip().lower() == clean['name'].lower() for p in list_profiles() if p['id'] != profile_id):
        raise ValueError(f'Ya hay un modelo registrado llamado «{clean["name"]}»')
    core.save('llm_profiles', clean)
    if api_key:
        v2_bridge.invoke('governance.secrets.store', {'name': profile_secret_name(profile_id), 'value': api_key})
    return clean


def delete_profile(profile_id):
    v2_bridge.invoke('governance.secrets.forget', {'name': profile_secret_name(profile_id)})
    core.delete('llm_profiles', profile_id)
    if active_profile_id() == profile_id:
        core.delete('settings', ACTIVE_PROFILE_SETTING)


def activate_profile(profile_id):
    """Its rule lives in governance.model.activate (CR-3)."""
    from . import v2_bridge
    v2_bridge.invoke('governance.model.activate', {'profile_id': profile_id})


def status(config=None):
    """{'ready': bool, 'local': bool|None, 'problem': str|None, 'summary': str} - the single place that decides whether the assistant may be used."""
    config = config or get_config()
    if not config['base_url'] or not config['model']:
        return {'ready': False, 'local': None, 'problem': 'Sin configurar: indica la URL y el modelo.', 'summary': 'Asistente sin configurar'}
    local = is_local(config['base_url'])
    where = 'modelo local' if local else 'servicio en la nube'
    summary = f'{config["model"]} · {where}'
    if config['auth'] != 'none' and not core.secret_get(KEY_SECRET):
        return {'ready': False, 'local': local, 'problem': 'Falta la clave de acceso (o la variable de entorno LTW_LLM_API_KEY).', 'summary': summary}
    if not local and not config['allow_cloud']:
        return {'ready': False, 'local': local, 'problem': 'Este destino no es local: activa «Permitir enviar datos fuera de esta máquina» para usarlo.', 'summary': summary}
    return {'ready': True, 'local': local, 'problem': None, 'summary': summary}


# --------------------------------------------------------------------------- transport

def ask(system, user, config=None, max_tokens=MAX_OUTPUT_TOKENS, check=True, key_override=None, image_b64=None, image_media_type='image/png'):
    """One round trip to the configured model. check=False skips the cloud gate (only for the harmless connection test).
    key_override: use this key instead of the one stored for the active connection — for testing a registered model's
    own key before (or without) activating it. image_b64: an optional image attachment (base64, no data: prefix) —
    needs a vision-capable model; neither protocol needs a different endpoint for it, just a richer message."""
    config = config or get_config()
    state = status(config)
    if check and not state['ready']:
        raise LLMError(state['problem'])
    if not check and state['problem'] and 'clave' in state['problem'] and key_override is None:
        raise LLMError(state['problem'])
    key = key_override if key_override is not None else (core.secret_get(KEY_SECRET) if config['auth'] != 'none' else None)
    return _transport.complete(_transport.ModelEndpoint.from_config(config), key, system, user, max_tokens=max_tokens,
                               image_b64=image_b64, image_media_type=image_media_type)


def test_connection(config=None, key_override=None):
    """Sends a one-word prompt; carries no workspace data, so it is allowed even when cloud use is not."""
    config = config or get_config()
    text = ask('Responde únicamente con la palabra OK.', 'ping', config, max_tokens=16, check=False, key_override=key_override)
    return {'ok': True, 'reply': text[:80], 'summary': status(config)['summary']}


# --------------------------------------------------------------------------- what leaves the machine

def redact(text):
    """Removes every stored secret value (and the model key) from text about to be sent."""
    for name in v2_bridge.invoke('governance.secrets.list')['names'] + [KEY_SECRET]:
        value = core.secret_get(name)
        if value and len(value) >= 4:
            text = text.replace(value, '«secreto»')
    return text


def _clip(text, limit=MAX_PROMPT_CHARS):
    return text if len(text) <= limit else text[:limit] + '\n… [recortado]'


# --------------------------------------------------------------------------- reading a JSON answer

def _extract_json(text):
    fenced = re.search(r'```(?:json)?\s*(.*?)```', text, flags=re.S)
    candidate = fenced.group(1) if fenced else text
    start, end = candidate.find('{'), candidate.rfind('}')
    if start < 0 or end <= start:
        raise ValueError('La respuesta no contiene un objeto JSON')
    return json.loads(candidate[start:end + 1])


# --------------------------------------------------------------------------- Especificación: generar/refinar HU y
# Casos de prueba con IA (Fase 2). Mismo patrón que generate_spec: pedir JSON, validar con un validador propio
# (liviano, nada de agent.validate_spec que es para ltw.spec/1), un reintento automático de reparación si falla.
# Nunca se guarda nada desde acá — el caller (user_stories.py/test_case_specs.py) siempre muestra el resultado
# para revisar/editar antes de persistirlo.

SPEC_GENERATE_CASES_KEYWORDS = ('caso de prueba', 'casos de prueba', 'test case', 'test cases', 'matriz de prueba', 'matriz de pruebas')
SPEC_REFINE_KEYWORDS = ('refin', 'enriquec', 'mejorá', 'mejora', 'optimizá', 'optimiza', 'pulí', 'puli')
SPEC_GENERATE_STORY_KEYWORDS = ('generá', 'genera', 'generame', 'generar', 'creá', 'crea', 'crear', 'escribí', 'escribi', 'redactá', 'redacta')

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
    'escenarios en formato Gherkin (Dado/Cuando/Entonces), concretos y verificables — incluí AL MENOS un '
    'escenario negativo o de borde (datos inválidos, permisos, límites, etc.), no solo el camino feliz. '
    'definition_of_ready: 2 a 4 condiciones para poder empezar a trabajar la historia (p. ej. "Diseño aprobado", '
    '"Dependencias resueltas"). definition_of_done: 2 a 4 condiciones para considerarla realmente terminada '
    '(p. ej. "Pruebas automatizadas pasando", "Documentación actualizada"). business_rules/assumptions/risks/'
    'out_of_scope: una frase cada uno (o cadena vacía si la descripción no da para inferirlo — NUNCA inventes '
    'contenido que la descripción no sugiera). No inventes datos que la descripción no sugiera. Responde en '
    'español.')


def generate_story_messages(description, feature=None):
    parts = [f'Descripción de la historia de usuario a crear:\n{description.strip()}']
    if feature:
        parts.append(f'Funcionalidad de negocio a la que pertenece: {feature.get("name", "")} — {feature.get("description", "")}')
    return GENERATE_STORY_SYSTEM, redact(_clip('\n\n'.join(parts)))


def _validate_story_draft(data):
    if not isinstance(data, dict):
        return ['La respuesta no es un objeto JSON']
    errors = []
    if not (data.get('title') or '').strip():
        errors.append('Falta "title"')
    if data.get('criteria') is not None and not isinstance(data['criteria'], list):
        errors.append('"criteria" debe ser una lista')
    return errors


def _clean_gherkin_criteria(raw_criteria):
    criteria = []
    for c in (raw_criteria or []):
        if isinstance(c, dict):
            text, given, when, then = (str(c.get('text', '')).strip(), str(c.get('given', '')).strip(),
                                       str(c.get('when', '')).strip(), str(c.get('then', '')).strip())
        else:
            text, given, when, then = str(c).strip(), '', '', ''
        if text or given or when or then:
            criteria.append({'text': text, 'given': given, 'when': when, 'then': then})
    return criteria


def _clean_checklist_draft(raw_items):
    return [str(x).strip() for x in (raw_items or []) if str(x).strip()]


def _clean_story_draft(data):
    return {'title': str(data.get('title', '')).strip(), 'as_a': str(data.get('as_a', '')).strip(),
            'i_want': str(data.get('i_want', '')).strip(), 'so_that': str(data.get('so_that', '')).strip(),
            'criteria': _clean_gherkin_criteria(data.get('criteria')),
            'definition_of_ready': _clean_checklist_draft(data.get('definition_of_ready')),
            'definition_of_done': _clean_checklist_draft(data.get('definition_of_done')),
            'business_rules': str(data.get('business_rules', '')).strip(), 'assumptions': str(data.get('assumptions', '')).strip(),
            'risks': str(data.get('risks', '')).strip(), 'out_of_scope': str(data.get('out_of_scope', '')).strip()}


def _retry_prompt(user, errors):
    return redact(_clip(user.split('\n\nTu respuesta anterior')[0] +
                        '\n\nTu respuesta anterior tenía estos problemas; devuelve el JSON completo corregido:\n' +
                        '\n'.join(f'- {e}' for e in errors)))


def generate_user_story(description, feature=None, config=None, attempts=2):
    """{'story': {...} | None, 'valid': bool, 'errors': [...], 'raw': str, 'attempts': int}. Un reintento
    automático de reparación si la respuesta no trae al menos un título."""
    if not (description or '').strip():
        raise LLMError('Describe la historia de usuario que querés generar.')
    system, user = generate_story_messages(description, feature)
    raw, errors, story = '', [], None
    for attempt in range(1, attempts + 1):
        raw = ask(system, user, config)
        try:
            data = _extract_json(raw)
            errors = _validate_story_draft(data)
            story = _clean_story_draft(data) if not errors else None
        except ValueError as exc:
            story, errors = None, [f'JSON no válido: {exc}']
        if story:
            return {'story': story, 'valid': True, 'errors': [], 'raw': raw, 'attempts': attempt}
        user = _retry_prompt(user, errors)
    return {'story': None, 'valid': False, 'errors': errors, 'raw': raw, 'attempts': attempts}


GENERATE_TEST_CASES_SYSTEM = (
    'Eres un ingeniero de QA. A partir de una Historia de Usuario y/o sus Criterios de aceptación (y, si se da, un '
    'ambiente de prueba), generás Casos de prueba — el PLAN de cada caso (precondición, pasos, resultado '
    'esperado), no un caso ya automatizado. Responde SOLO con un objeto JSON válido, sin texto antes ni después: '
    '{"test_cases": [{"title": "...", "preconditions": "...", "steps": [{"action": "...", "expected": "..."}], '
    '"priority": "low"|"medium"|"high"|"critical", "type": "functional"|"regression"|"smoke"|"exploratory"}]}. '
    'Generá entre 2 y 6 casos: al menos uno por cada criterio de aceptación dado, y sumá casos límite o negativos '
    'razonables (datos inválidos, sin permisos, etc.) cuando el criterio lo sugiera. Responde en español.')


def _describe_criterion(c):
    """Un criterio de aceptación como una línea legible: su resumen + Gherkin si lo tiene (Dado/Cuando/
    Entonces), o solo el resumen si no — mismo formateador para generar Casos de prueba y para validar
    coherencia (ver check_test_case_coherence)."""
    if not isinstance(c, dict):
        return str(c)
    if c.get('given') or c.get('when') or c.get('then'):
        return (f'{c.get("text", "").strip()}: ' if c.get('text') else '') + \
               f'Dado {c.get("given", "")}, cuando {c.get("when", "")}, entonces {c.get("then", "")}'
    return c.get('text', '')


def generate_test_cases_messages(story=None, criteria=None, environment=None):
    parts = []
    if story:
        text = f'Historia: {story.get("title", "")}'
        if story.get('as_a') or story.get('i_want') or story.get('so_that'):
            text += f'\nComo {story.get("as_a", "")}, quiero {story.get("i_want", "")}, para {story.get("so_that", "")}'
        parts.append(text)
        if criteria is None:
            criteria = story.get('criteria')
    if criteria:
        texts = [t for t in (_describe_criterion(c) for c in criteria) if t]
        if texts:
            parts.append('Criterios de aceptación:\n' + '\n'.join(f'- {t}' for t in texts))
    if not parts:
        raise LLMError('Necesito una historia de usuario o al menos un criterio de aceptación.')
    if environment:
        parts.append(f'Ambiente de prueba: {environment.get("name", "")} — {environment.get("base_url", "")}')
    return GENERATE_TEST_CASES_SYSTEM, redact(_clip('\n\n'.join(parts)))


def _validate_test_cases_draft(data):
    if not isinstance(data, dict) or not isinstance(data.get('test_cases'), list) or not data['test_cases']:
        return ['Falta "test_cases" (lista no vacía)']
    errors = []
    for index, tc in enumerate(data['test_cases'], 1):
        if not isinstance(tc, dict) or not (tc.get('title') or '').strip():
            errors.append(f'Caso {index}: falta "title"')
    return errors


def _clean_test_case_draft(tc):
    steps = [{'action': str(s.get('action', '')).strip(), 'expected': str(s.get('expected', '')).strip()}
             for s in (tc.get('steps') or []) if isinstance(s, dict)]
    return {'title': str(tc.get('title', '')).strip(), 'preconditions': str(tc.get('preconditions', '')).strip(), 'steps': steps,
            'priority': tc.get('priority') if tc.get('priority') in core.PRIORITIES else 'medium',
            'type': tc.get('type') if tc.get('type') in core.TEST_CASE_TYPES else 'functional'}


def generate_test_cases(story=None, criteria=None, environment=None, config=None, attempts=2):
    """{'test_cases': [...], 'valid': bool, 'errors': [...], 'raw': str, 'attempts': int}."""
    system, user = generate_test_cases_messages(story, criteria, environment)
    raw, errors, cases = '', [], None
    for attempt in range(1, attempts + 1):
        raw = ask(system, user, config)
        try:
            data = _extract_json(raw)
            errors = _validate_test_cases_draft(data)
            cases = [_clean_test_case_draft(tc) for tc in data['test_cases']] if not errors else None
        except ValueError as exc:
            cases, errors = None, [f'JSON no válido: {exc}']
        if cases is not None:
            return {'test_cases': cases, 'valid': True, 'errors': [], 'raw': raw, 'attempts': attempt}
        user = _retry_prompt(user, errors)
    return {'test_cases': [], 'valid': False, 'errors': errors, 'raw': raw, 'attempts': attempts}


REFINE_SYSTEM = (
    'Eres un analista de QA/negocio senior. Te paso un elemento de especificación (una Historia de Usuario o un '
    'Caso de prueba) en JSON y una instrucción de refinamiento ("enriquecé los criterios", "hacé los pasos más '
    'específicos", "optimizá la redacción", etc.). Devolvé el MISMO elemento, con la misma forma JSON, aplicando '
    'el refinamiento pedido — conservá lo que no tenga que cambiar. Responde SOLO con el objeto JSON del elemento '
    'refinado, sin envolverlo en nada más, sin texto antes ni después. Responde en español.')


def refine_messages(kind, item, instruction):
    if not (instruction or '').strip():
        raise LLMError('Indicá qué querés refinar/mejorar.')
    label = 'Historia de usuario' if kind == 'user_story' else 'Caso de prueba'
    parts = [f'{label} actual (JSON):\n{json.dumps(item, ensure_ascii=False)}', f'Instrucción de refinamiento:\n{instruction.strip()}']
    return REFINE_SYSTEM, redact(_clip('\n\n'.join(parts)))


def _validate_single_test_case(data):
    if not isinstance(data, dict):
        return ['La respuesta no es un objeto JSON']
    return [] if (data.get('title') or '').strip() else ['Falta "title"']


def refine_spec_item(kind, item, instruction, config=None, attempts=2):
    """{'item': {...} | None, 'valid': bool, 'errors': [...], 'raw': str, 'attempts': int}. `kind`: 'user_story' o
    'test_case' — misma forma que generate_user_story/generate_test_cases para ese tipo."""
    if kind not in ('user_story', 'test_case'):
        raise ValueError('kind inválido')
    system, user = refine_messages(kind, item, instruction)
    validate, clean = (_validate_story_draft, _clean_story_draft) if kind == 'user_story' else (_validate_single_test_case, _clean_test_case_draft)
    raw, errors, refined = '', [], None
    for attempt in range(1, attempts + 1):
        raw = ask(system, user, config)
        try:
            data = _extract_json(raw)
            errors = validate(data)
            refined = clean(data) if not errors else None
        except ValueError as exc:
            refined, errors = None, [f'JSON no válido: {exc}']
        if refined:
            return {'item': refined, 'valid': True, 'errors': [], 'raw': raw, 'attempts': attempt}
        user = _retry_prompt(user, errors)
    return {'item': None, 'valid': False, 'errors': errors, 'raw': raw, 'attempts': attempts}


SPEC_CHAT_SYSTEM = (
    'Sos el Asistente de IA de Local Test Workspace, dentro de la sección Especificación (Historias de usuario y '
    'Casos de prueba). Ayudás a planificar pruebas: respondés preguntas, sugerís mejoras, explicás conceptos. No '
    'estás generando ni refinando un documento en este mensaje puntual (eso se dispara aparte, por palabra clave) '
    '— acá solo conversás. Respondé en español, corto y concreto, en texto plano (sin JSON, sin markdown pesado).')


def _spec_chat_transcript(history):
    who_labels = {'user': 'Vos', 'assistant': 'Asistente'}
    return '\n'.join(f'{who_labels.get(t.get("who"), t.get("who"))}: {t.get("text", "")}' for t in history)


def spec_chat_messages(history, text, context=None):
    parts = [f'Mensaje nuevo: {text.strip()}']
    context = context or {}
    if context.get('current'):
        parts.append(f'Elemento actualmente abierto ({context.get("kind", "")}):\n{json.dumps(context["current"], ensure_ascii=False)}')
    if history:
        parts.append(f'Charla hasta ahora:\n{_spec_chat_transcript(history)}')
    return SPEC_CHAT_SYSTEM, redact(_clip('\n\n'.join(parts)))


def spec_chat_reply(history, text, context=None, config=None):
    """Texto plano (no JSON) — para cuando el mensaje no dispara generar/refinar, solo responde."""
    if not (text or '').strip():
        raise LLMError('Escribí algo para el Asistente.')
    system, user = spec_chat_messages(history, text, context)
    return ask(system, user, config)


# --------------------------------------------------------------------------- Caso de prueba: validar coherencia
# con los Criterios de aceptación ligados (ver test_case_specs.criteria_ids) — distinto del "Revisar" genérico:
# acá el Asistente conoce específicamente qué criterios dice cubrir este Caso de prueba y evalúa, criterio por
# criterio, si algún paso lo verifica — no modifica nada, solo señala huecos de cobertura.

SPEC_COHERENCE_KEYWORDS = ('coheren', 'cobertura', 'cubre', 'cubierto', 'cubiertos')

COHERENCE_SYSTEM = (
    'Eres un ingeniero de QA senior revisando si un Caso de prueba realmente verifica los Criterios de '
    'aceptación que dice cubrir. Te paso esos criterios (en formato Gherkin cuando lo tienen) y el Caso de '
    'prueba (precondición y pasos). Por cada criterio, indicá si algún paso lo verifica o no, y si no, qué '
    'falta específicamente (un dato, una validación, un paso). No reescribas el caso ni propongas pasos nuevos '
    '— solo tu análisis, como una lista corta por criterio. Respondé en español, en texto plano (sin JSON, sin '
    'markdown pesado).')


def coherence_messages(criteria, case, instruction=''):
    if not criteria:
        raise LLMError('No hay criterios ligados para validar — marcá al menos uno en el panel «Criterios».')
    criteria_text = '\n'.join(f'- {_describe_criterion(c)}' for c in criteria)
    steps = case.get('steps') or []
    steps_text = '\n'.join(f'{i + 1}. {s.get("action", "")} → {s.get("expected", "")}' for i, s in enumerate(steps)) or '(sin pasos todavía)'
    parts = [f'Criterios de aceptación ligados a este Caso de prueba:\n{criteria_text}',
             f'Precondición: {case.get("preconditions", "") or "(ninguna)"}',
             f'Pasos del Caso de prueba:\n{steps_text}']
    if (instruction or '').strip():
        parts.append(f'Instrucción adicional: {instruction.strip()}')
    return COHERENCE_SYSTEM, redact(_clip('\n\n'.join(parts)))


def check_test_case_coherence(criteria, case, instruction='', config=None):
    """Texto plano (no JSON) — análisis de cobertura criterio↔pasos; nunca modifica el Caso de prueba."""
    system, user = coherence_messages(criteria, case, instruction)
    return ask(system, user, config)


# --------------------------------------------------------------------------- importar: texto y/o imagen -> HU +
# Casos de prueba, en un solo round-trip (Fase 3). `image_b64` nunca pasa por redact()/_clip() (no es texto) —
# va aparte, directo a ask().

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
    'Usuario en su propio formato, respetá su contenido real, solo reordenalo a esta forma. Generá entre 1 y 6 '
    'Casos de prueba razonables (puede ser una lista vacía si la fuente no da para ninguno). Responde en español.')


def generate_from_source_messages(text=None, has_image=False):
    parts = []
    if (text or '').strip():
        parts.append(f'Texto fuente:\n{text.strip()}')
    if has_image:
        parts.append('Hay una imagen adjunta con información relevante (una captura, un diagrama, una Historia '
                     'escrita a mano, etc.) — analizala como parte de la fuente.')
    if not parts:
        raise LLMError('Pasá un texto, una imagen, o ambos.')
    return GENERATE_FROM_SOURCE_SYSTEM, redact(_clip('\n\n'.join(parts)))


def _validate_source_bundle(data):
    if not isinstance(data, dict) or not isinstance(data.get('story'), dict):
        return ['Falta "story"']
    errors = _validate_story_draft(data['story'])
    if 'test_cases' in data and not isinstance(data['test_cases'], list):
        errors.append('"test_cases" debe ser una lista')
    return errors


def generate_from_source(text=None, image_b64=None, image_media_type='image/png', config=None, attempts=2):
    """{'story': {...}|None, 'test_cases': [...], 'valid': bool, 'errors': [...], 'raw': str, 'attempts': int}.
    Necesita un modelo con visión si se pasa `image_b64` — si el modelo configurado no la soporta, el servicio
    responde con un error HTTP que ask() ya convierte en LLMError con su propio mensaje."""
    system, user = generate_from_source_messages(text, bool(image_b64))
    raw, errors, story, cases = '', [], None, []
    for attempt in range(1, attempts + 1):
        raw = ask(system, user, config, image_b64=image_b64, image_media_type=image_media_type)
        try:
            data = _extract_json(raw)
            errors = _validate_source_bundle(data)
            if not errors:
                story = _clean_story_draft(data['story'])
                cases = [_clean_test_case_draft(tc) for tc in (data.get('test_cases') or []) if isinstance(tc, dict)]
        except ValueError as exc:
            errors = [f'JSON no válido: {exc}']
        if not errors:
            return {'story': story, 'test_cases': cases, 'valid': True, 'errors': [], 'raw': raw, 'attempts': attempt}
        user = _retry_prompt(user, errors)
    return {'story': None, 'test_cases': [], 'valid': False, 'errors': errors, 'raw': raw, 'attempts': attempts}
