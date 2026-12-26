"""Language model transport: two wire protocols cover every provider (OpenAI-compatible chat completions:
Ollama, Docker Model Runner, LM Studio, vLLM, llama.cpp, OpenAI, Azure AI Foundry...; and Anthropic Messages).
Plain httpx through the platform HTTP client, no SDKs.

This module only moves text to a model and back. Which model may be used, by whom and with which data is
decided by governance (`Connector`, `ConnectivityPolicy`), never here."""
from __future__ import annotations

import dataclasses
import re
from urllib.parse import urlsplit

import httpx

from feid_quality.platform.http.client import http_client

PROTOCOLS = {'openai': 'Compatible con OpenAI (/chat/completions)', 'anthropic': 'Anthropic (/v1/messages)'}
AUTH_STYLES = {'none': 'Sin clave', 'bearer': 'Authorization: Bearer', 'api-key': 'Cabecera api-key (Azure)',
               'x-api-key': 'Cabecera x-api-key (Anthropic)'}
LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1', 'host.docker.internal', 'host.containers.internal'}
MAX_OUTPUT_TOKENS = 4096

PRESETS = {
    'ollama': {'label': 'Ollama (local)', 'protocol': 'openai', 'base_url': 'http://127.0.0.1:11434/v1', 'model': 'llama3.1', 'auth': 'none'},
    'docker': {'label': 'Docker Model Runner (local)', 'protocol': 'openai', 'base_url': 'http://127.0.0.1:12434/engines/v1', 'model': 'ai/llama3.2', 'auth': 'none'},
    'lmstudio': {'label': 'LM Studio (local)', 'protocol': 'openai', 'base_url': 'http://127.0.0.1:1234/v1', 'model': '', 'auth': 'none'},
    'local': {'label': 'Otro servidor local (Podman, vLLM, llama.cpp…)', 'protocol': 'openai', 'base_url': 'http://127.0.0.1:8000/v1', 'model': '', 'auth': 'none'},
    'foundry': {'label': 'Azure AI Foundry / Azure OpenAI', 'protocol': 'openai', 'base_url': 'https://<recurso>.openai.azure.com/openai/v1', 'model': '<nombre del despliegue>', 'auth': 'api-key'},
    'openai': {'label': 'OpenAI (clave de API)', 'protocol': 'openai', 'base_url': 'https://api.openai.com/v1', 'model': '', 'auth': 'bearer'},
    'anthropic': {'label': 'Anthropic (clave de API)', 'protocol': 'anthropic', 'base_url': 'https://api.anthropic.com', 'model': 'claude-sonnet-5-5', 'auth': 'x-api-key'},
    'custom': {'label': 'Personalizado', 'protocol': 'openai', 'base_url': '', 'model': '', 'auth': 'bearer'},
}


class ModelError(RuntimeError):
    """Anything that stops a model call: unreachable, rejected credentials, unusable answer."""


@dataclasses.dataclass(frozen=True)
class ModelEndpoint:
    protocol: str
    base_url: str
    model: str
    auth: str = 'none'
    timeout: float = 120.0

    @classmethod
    def from_config(cls, config: dict) -> 'ModelEndpoint':
        return cls(protocol=config['protocol'], base_url=config['base_url'], model=config['model'],
                   auth=config.get('auth', 'none'), timeout=float(config.get('timeout') or 120))


def is_local(base_url: str) -> bool:
    host = (urlsplit(base_url or '').hostname or '').lower()
    return host in LOCAL_HOSTS or host.endswith('.localhost')


def endpoint_url(endpoint: ModelEndpoint) -> str:
    base = endpoint.base_url.rstrip('/')
    if endpoint.protocol == 'anthropic':
        return base + ('/messages' if base.endswith('/v1') else '/v1/messages')
    return base + '/chat/completions'


def request_headers(endpoint: ModelEndpoint, key: str | None) -> dict:
    headers = {'Content-Type': 'application/json'}
    if endpoint.protocol == 'anthropic':
        headers['anthropic-version'] = '2023-06-01'
    if endpoint.auth != 'none' and key:
        if endpoint.auth == 'bearer':
            headers['Authorization'] = f'Bearer {key}'
        else:
            headers['x-api-key' if endpoint.auth == 'x-api-key' else 'api-key'] = key
    return headers


def request_payload(endpoint: ModelEndpoint, system: str, user: str, max_tokens: int,
                    image_b64: str | None = None, image_media_type: str = 'image/png') -> dict:
    """With `image_b64` the user message becomes a list of blocks (text + image); both protocols accept it on
    the same endpoint, only the name of the image block changes."""
    user_content: object = user
    if image_b64:
        if endpoint.protocol == 'anthropic':
            user_content = [{'type': 'text', 'text': user},
                            {'type': 'image', 'source': {'type': 'base64', 'media_type': image_media_type, 'data': image_b64}}]
        else:
            user_content = [{'type': 'text', 'text': user},
                            {'type': 'image_url', 'image_url': {'url': f'data:{image_media_type};base64,{image_b64}'}}]
    if endpoint.protocol == 'anthropic':
        return {'model': endpoint.model, 'max_tokens': max_tokens, 'system': system,
                'messages': [{'role': 'user', 'content': user_content}]}
    return {'model': endpoint.model, 'max_tokens': max_tokens, 'temperature': 0.2, 'stream': False,
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_content}]}


def response_text(endpoint: ModelEndpoint, data: dict) -> str:
    if endpoint.protocol == 'anthropic':
        text = ''.join(block.get('text', '') for block in data.get('content', []) if isinstance(block, dict))
    else:
        choices = data.get('choices') or []
        text = ((choices[0].get('message') or {}).get('content') or '') if choices else ''
        if isinstance(text, list):  # some servers return content parts
            text = ''.join(part.get('text', '') for part in text if isinstance(part, dict))
    text = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S).strip()  # reasoning models that inline thoughts
    if not text:
        raise ModelError('El modelo respondió sin texto. Prueba con otro modelo o revisa su configuración.')
    return text


def explain_http_error(response: httpx.Response, endpoint: ModelEndpoint) -> str:
    code = response.status_code
    try:
        detail = response.json()
        detail = (detail.get('error') or detail) if isinstance(detail, dict) else detail
        detail = detail.get('message') if isinstance(detail, dict) else str(detail)
    except ValueError:
        detail = response.text
    detail = (detail or '')[:300]
    if code in (401, 403):
        return f'El servicio rechazó las credenciales (HTTP {code}). Revisa la clave y el tipo de autenticación. {detail}'
    if code == 404:
        return f'No se encontró la ruta o el modelo (HTTP 404). Revisa la URL y el nombre del modelo «{endpoint.model}». {detail}'
    if code == 429:
        return f'El servicio limitó las peticiones (HTTP 429). Espera un momento. {detail}'
    return f'El servicio respondió HTTP {code}. {detail}'


def complete(endpoint: ModelEndpoint, key: str | None, system: str, user: str, *,
             max_tokens: int = MAX_OUTPUT_TOKENS, image_b64: str | None = None,
             image_media_type: str = 'image/png') -> str:
    """One round trip to the model; returns its text. Newer OpenAI-family (reasoning) models reject parameters
    older ones accept and can spend the whole budget thinking invisibly, so the request adapts and retries."""
    headers = request_headers(endpoint, key)
    payload = request_payload(endpoint, system, user, max_tokens, image_b64, image_media_type)
    url = endpoint_url(endpoint)
    try:
        with http_client(timeout=endpoint.timeout) as client:
            response = client.post(url, headers=headers, json=payload)
            for _ in range(3):
                if endpoint.protocol != 'openai':
                    break
                if response.status_code == 400:
                    text = response.text
                    if 'max_tokens' in payload and 'max_completion_tokens' in text:
                        payload['max_completion_tokens'] = payload.pop('max_tokens')
                    elif 'temperature' in payload and "'temperature'" in text:
                        payload.pop('temperature')
                    else:
                        break
                elif response.status_code < 400:
                    try:
                        choices = (response.json() or {}).get('choices') or []
                    except ValueError:
                        break
                    cut_off_while_reasoning = (choices and choices[0].get('finish_reason') == 'length'
                                               and not (choices[0].get('message') or {}).get('content'))
                    token_field = 'max_completion_tokens' if 'max_completion_tokens' in payload else 'max_tokens'
                    if cut_off_while_reasoning and payload.get(token_field, 0) < MAX_OUTPUT_TOKENS:
                        payload[token_field] = MAX_OUTPUT_TOKENS
                    else:
                        break
                else:
                    break
                response = client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException:
        raise ModelError(f'El modelo no respondió en {int(endpoint.timeout)} s. Los modelos locales grandes pueden '
                         'tardar: sube el tiempo de espera.')
    except httpx.TransportError as exc:
        raise ModelError(f'No se pudo conectar con {endpoint.base_url}: ¿está el servidor o el modelo levantado? '
                         f'({type(exc).__name__})')
    if response.status_code >= 400:
        raise ModelError(explain_http_error(response, endpoint))
    try:
        return response_text(endpoint, response.json())
    except ValueError:
        raise ModelError('La respuesta del servicio no es JSON: ¿la URL apunta al endpoint correcto (termina en /v1)?')
