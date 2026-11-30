"""Optional language-model assistant. Nothing here runs unless the user configures a connection; without valid credentials/URL the feature stays off.

Two wire protocols cover everything: OpenAI-compatible chat completions (Ollama, Docker Model Runner, LM Studio, vLLM, llama.cpp, Podman, OpenAI,
Azure AI Foundry...) and Anthropic Messages. Plain httpx, no SDKs. The API key lives in the OS credential store like every other secret.
Whatever the model returns is advice: generated specs go through the same validator as any agent spec and nothing is saved without a person accepting it."""
import re
from feid_quality.platform.llm import transport as _transport
from . import core, v2_bridge

SETTING = 'llm_config'
KEY_SECRET = 'LTW_LLM_API_KEY'
# Moved to feid_quality.platform.llm.transport (ADR-0004, M3): protocols, presets and the wire round trip.
PROTOCOLS, AUTH_STYLES, LOCAL_HOSTS, PRESETS = _transport.PROTOCOLS, _transport.AUTH_STYLES, _transport.LOCAL_HOSTS, _transport.PRESETS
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

def ask(system, user, config=None, max_tokens=MAX_OUTPUT_TOKENS, check=True, key_override=None):
    """One round trip to the configured model. check=False skips the cloud gate (only for the harmless connection test).
    key_override: use this key instead of the one stored for the active connection — for testing a registered model's
    own key before (or without) activating it."""
    config = config or get_config()
    state = status(config)
    if check and not state['ready']:
        raise LLMError(state['problem'])
    if not check and state['problem'] and 'clave' in state['problem'] and key_override is None:
        raise LLMError(state['problem'])
    key = key_override if key_override is not None else (core.secret_get(KEY_SECRET) if config['auth'] != 'none' else None)
    return _transport.complete(_transport.ModelEndpoint.from_config(config), key, system, user, max_tokens=max_tokens)


def test_connection(config=None, key_override=None):
    """Sends a one-word prompt; carries no workspace data, so it is allowed even when cloud use is not."""
    config = config or get_config()
    text = ask('Responde únicamente con la palabra OK.', 'ping', config, max_tokens=16, check=False, key_override=key_override)
    return {'ok': True, 'reply': text[:80], 'summary': status(config)['summary']}
