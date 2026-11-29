"""OpenAPI / Swagger contracts of a component (CR-6), moved from the v1 `core` as they were: parsing a contract
(local `$ref` resolved, recursive models cut), its operations, servers and tags, and where a docs page says its
contract lives. Pure: reading the contract from the network is `infrastructure/openapi_fetch.py`."""
from __future__ import annotations

import copy
import re
from urllib.parse import urljoin, urlparse

import yaml


MAX_SPEC_BYTES = 10_000_000


MAX_REF_DEPTH = 200  # a non-cyclic $ref chain deeper than this would otherwise risk Python's own RecursionError


def parse_openapi(raw):
    if isinstance(raw, str) and len(raw.encode('utf-8', errors='ignore')) > MAX_SPEC_BYTES:
        raise ValueError(f'El contrato supera el límite de {MAX_SPEC_BYTES // 1_000_000} MB.')
    data = yaml.safe_load(raw)
    if not isinstance(data, dict) or not (data.get('openapi') or data.get('swagger')) or not isinstance(data.get('paths'), dict):
        raise ValueError('Se requiere un documento OpenAPI/Swagger válido con paths.')

    def resolve(value, stack=()):
        if len(stack) > MAX_REF_DEPTH:
            raise ValueError(f'La cadena de referencias $ref es demasiado profunda (más de {MAX_REF_DEPTH} niveles).')
        if isinstance(value, dict) and '$ref' in value:
            reference = value['$ref']
            if not isinstance(reference, str) or not reference.startswith('#/'):
                raise ValueError('Solo se permiten referencias $ref locales.')
            if reference in stack:                                                  # recursive models (trees, comments with replies…) are normal: cut the loop here
                return {'description': f'Estructura recursiva ({reference.rsplit("/", 1)[-1]}): se detiene aquí', 'x-ltw-recursive': reference}
            target = data
            try:
                for part in reference[2:].split('/'):
                    target = target[part.replace('~1', '/').replace('~0', '~')]
            except (KeyError, IndexError, TypeError):
                raise ValueError(f'Referencia $ref inexistente: {reference}')
            resolved = resolve(copy.deepcopy(target), stack + (reference,))
            extras = {key: resolve(item, stack) for key, item in value.items() if key != '$ref'}
            if isinstance(resolved, dict):
                resolved.update(extras)
            return resolved
        if isinstance(value, dict):
            return {key: resolve(item, stack) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item, stack) for item in value]
        return value

    data = resolve(data)
    operations = []
    for path, methods in data['paths'].items():
        if not isinstance(methods, dict):
            continue
        for method, spec in methods.items():
            if method.lower() not in ('get', 'post', 'put', 'patch', 'delete', 'head', 'options') or not isinstance(spec, dict):
                continue
            operations.append({'method': method.upper(), 'path': path, 'summary': spec.get('summary', ''), 'parameters': spec.get('parameters', []),
                               'requestBody': spec.get('requestBody', {}), 'responses': spec.get('responses', {}), 'tags': spec.get('tags') or []})
    servers = data.get('servers') or []
    if not servers and data.get('host'):                                              # Swagger 2.0 declares host + basePath + schemes instead of servers
        schemes = data.get('schemes') or ['https']
        servers = [{'url': f'{"https" if "https" in schemes else schemes[0]}://{data["host"]}{data.get("basePath", "")}'.rstrip('/')}]
    return {'name': data.get('info', {}).get('title', 'API importada'), 'version': str(data.get('info', {}).get('version', '')), 'operations': operations, 'servers': servers, 'source_spec': data}


SPEC_GUESSES = ('openapi.json', 'openapi.yaml', 'swagger.json', 'swagger.yaml', 'v3/api-docs', 'v2/api-docs', 'api-docs', 'swagger/v1/swagger.json',
                'docs/openapi.json', 'api/openapi.json', 'api/swagger.json')


SWAGGER_DEMO_SPEC = 'petstore.swagger.io/v2/swagger.json'                            # the default baked into an unconfigured Swagger UI distribution


MAX_SPEC_FETCHES = 14


def normalize_spec_url(url):
    """GitHub page links (…/blob/branch/file) become raw links; anything else is returned as typed."""
    url = (url or '').strip()
    match = re.match(r'^https?://github\.com/([^/]+)/([^/]+)/blob/(.+)$', url)
    if match:
        return f'https://raw.githubusercontent.com/{match.group(1)}/{match.group(2)}/{match.group(3)}'
    return url


def looks_like_openapi(text):
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return False
    return isinstance(data, dict) and bool(data.get('openapi') or data.get('swagger')) and isinstance(data.get('paths'), dict)


def spec_links_in_page(text, page_url):
    """Where a Swagger UI / Redoc / docs page says its contract lives (initializer scripts, `url:` settings, `spec-url`, links to .json/.yaml)."""
    found = []
    patterns = (r'["\']?url["\']?\s*:\s*["\']([^"\']+)["\']', r'spec-url\s*=\s*["\']([^"\']+)["\']', r'data-url\s*=\s*["\']([^"\']+)["\']',
                r'href\s*=\s*["\']([^"\']*(?:openapi|swagger|api-docs)[^"\']*)["\']', r'["\']([^"\'\s]+\.(?:json|ya?ml))["\']',
                r'(https?://[^\s"\'`,<>]+\.(?:json|ya?ml))')   # last two: scripts that name the file in a variable or in a host → URL map
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.I):
            candidate = urljoin(page_url, match.group(1).strip())
            if candidate.startswith(('http://', 'https://')) and candidate not in found and not re.search(r'\.(css|js|png|ico|html)(\?|$)', candidate):
                found.append(candidate)
    scripts = [urljoin(page_url, m.group(1)) for m in re.finditer(r'<script[^>]+src\s*=\s*["\']([^"\']*(?:initializer|swagger-config|config)[^"\']*)["\']', text, flags=re.I)]
    return found, scripts


def _rank_links(links, page_url):
    """Links on the page's own host first; the Swagger UI demo contract only as a last resort."""
    host = urlparse(page_url).netloc
    return sorted(links, key=lambda u: (urlparse(u).netloc != host, SWAGGER_DEMO_SPEC in u))


def contract_tags(raw):
    """Las etiquetas distintas que un contrato declara en sus operaciones, para poder elegir cuáles importar
    antes de guardar nada (p. ej. un contrato con 500 operaciones del que solo interesan 10)."""
    parsed = parse_openapi(raw)
    seen = []
    for op in parsed['operations']:
        for tag in op.get('tags') or []:
            if tag not in seen:
                seen.append(tag)
    return sorted(seen)


def module_base_url(module):
    """Absolute base URL a module declares (relative servers are resolved against where the contract came from); None if it cannot be known."""
    for server in module.get('servers') or []:
        target = (server or {}).get('url', '')
        if '{' in target:
            continue
        if target.startswith(('http://', 'https://')):
            return target.rstrip('/')
        if module.get('source_url') and target:
            return urljoin(module['source_url'], target).rstrip('/')
    if not module.get('servers') and module.get('source_url'):                       # e.g. FastAPI declares none: the service lives where its contract was served
        parts = urlparse(module['source_url'])
        return f'{parts.scheme}://{parts.netloc}'
    return None


def operation_response_schema(operation, status='200'):
    """JSON Schema declared by the contract for a response, if any (OpenAPI 3 / Swagger 2)."""
    response = (operation.get('responses') or {}).get(str(status)) or {}
    for media in (response.get('content') or {}).values():
        if isinstance(media, dict) and isinstance(media.get('schema'), dict):
            return media['schema']
    return response.get('schema') if isinstance(response.get('schema'), dict) else None
