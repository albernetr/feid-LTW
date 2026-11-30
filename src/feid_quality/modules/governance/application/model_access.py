"""The AI model the installation is connected to (the assistant's connection, CR-25): whether it may be used, one
round trip to it, and keeping every stored secret out of what is sent. The single place that decides it."""
from __future__ import annotations

from typing import Protocol

SETTING = 'llm_config'
KEY_SECRET = 'LTW_LLM_API_KEY'
DEFAULTS = {'preset': 'ollama', 'protocol': 'openai', 'base_url': '', 'model': '', 'auth': 'none',
            'allow_cloud': False, 'timeout': 120.0}


class ModelClient(Protocol):
    def is_local(self, base_url: str) -> bool: ...

    def complete(self, config: dict, key: str | None, system: str, user: str, *, max_tokens: int,
                 image_b64: str | None = None, image_media_type: str = 'image/png') -> str: ...


class ModelUnavailable(RuntimeError):
    """The model cannot be used now (not configured, no key, cloud not allowed) or it failed to answer."""


def connection(stored: dict | None) -> dict:
    stored = stored or {}
    config = {key: stored.get(key, default) for key, default in DEFAULTS.items()}
    config['allow_cloud'], config['timeout'] = bool(config['allow_cloud']), float(config['timeout'])
    return config


def status(config: dict, client: ModelClient, read_secret) -> dict:
    """{ready, local, problem, summary}."""
    if not config['base_url'] or not config['model']:
        return {'ready': False, 'local': None, 'problem': 'Sin configurar: indica la URL y el modelo.',
                'summary': 'Asistente sin configurar'}
    local = client.is_local(config['base_url'])
    summary = f'{config["model"]} · {"modelo local" if local else "servicio en la nube"}'
    if config['auth'] != 'none' and not read_secret(KEY_SECRET):
        return {'ready': False, 'local': local, 'summary': summary,
                'problem': 'Falta la clave de acceso (o la variable de entorno LTW_LLM_API_KEY).'}
    if not local and not config['allow_cloud']:
        return {'ready': False, 'local': local, 'summary': summary,
                'problem': 'Este destino no es local: activa «Permitir enviar datos fuera de esta máquina» para usarlo.'}
    return {'ready': True, 'local': local, 'problem': None, 'summary': summary}


def ask(config: dict, client: ModelClient, read_secret, system: str, user: str, *, max_tokens: int,
        image_b64: str | None = None, image_media_type: str = 'image/png') -> str:
    state = status(config, client, read_secret)
    if not state['ready']:
        raise ModelUnavailable(state['problem'])
    key = read_secret(KEY_SECRET) if config['auth'] != 'none' else None
    return client.complete(config, key, system, user, max_tokens=max_tokens, image_b64=image_b64,
                           image_media_type=image_media_type)


def redact(text: str, secret_names: list[str], read_secret) -> str:
    """Every stored secret value (and the model key) replaced before the text leaves this machine."""
    for name in list(secret_names) + [KEY_SECRET]:
        value = read_secret(name)
        if value and len(value) >= 4:
            text = text.replace(value, '«secreto»')
    return text
