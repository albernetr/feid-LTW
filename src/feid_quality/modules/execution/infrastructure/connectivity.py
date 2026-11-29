"""Is a base URL reachable (CR-7), moved from the v1 `core` as it was. Whoever calls it may pass a factory for its HTTP client."""
from __future__ import annotations

import copy
import ipaddress
import json
import re
from urllib.parse import urljoin, urlparse, urlunparse
import socket
import ssl
import time

import httpx

from feid_quality.platform.http.client import http_client as _httpx_client

from ..domain.urls import split_url


def check_connectivity(url, timeout=5.0, client_factory=_httpx_client):
    """DNS -> TCP -> TLS -> HTTP probe of a URL. Never raises for network failures; reports each step."""
    origin, path = split_url(url)
    parsed = urlparse(origin)
    host, https = parsed.hostname, parsed.scheme == 'https'
    port = parsed.port or (443 if https else 80)
    steps = []

    def step(name, ok, ms, detail):
        steps.append({'name': name, 'ok': ok, 'ms': round(ms, 1), 'detail': detail})
        return ok

    started = time.perf_counter()
    try:
        addresses = sorted({info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
        step('DNS', True, (time.perf_counter() - started) * 1000, ', '.join(addresses[:3]))
    except OSError as exc:
        step('DNS', False, (time.perf_counter() - started) * 1000, f'No se pudo resolver «{host}»: {exc}')
        return {'url': url, 'ok': False, 'steps': steps}
    started = time.perf_counter()
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        step('TCP', True, (time.perf_counter() - started) * 1000, f'Conexión al puerto {port}')
    except OSError as exc:
        step('TCP', False, (time.perf_counter() - started) * 1000, f'Puerto {port} inaccesible: {exc}')
        return {'url': url, 'ok': False, 'steps': steps}
    try:
        if https:
            started = time.perf_counter()
            try:
                with ssl.create_default_context().wrap_socket(sock, server_hostname=host) as tls:
                    cert = tls.getpeercert() or {}
                    step('TLS', True, (time.perf_counter() - started) * 1000, f'{tls.version()} · vence {cert.get("notAfter", "n/d")}')
            except (ssl.SSLError, OSError) as exc:
                step('TLS', False, (time.perf_counter() - started) * 1000, f'Certificado/handshake: {exc}')
                return {'url': url, 'ok': False, 'steps': steps}
    finally:
        sock.close()
    started = time.perf_counter()
    try:
        with client_factory(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = client.get(origin + path)
        step('HTTP', True, (time.perf_counter() - started) * 1000,
             f'{response.status_code} {response.reason_phrase} · {len(response.content)} bytes' + (f' · {response.headers["server"]}' if 'server' in response.headers else ''))
    except httpx.HTTPError as exc:
        step('HTTP', False, (time.perf_counter() - started) * 1000, str(exc)[:200] or type(exc).__name__)
    return {'url': url, 'ok': all(item['ok'] for item in steps), 'steps': steps}
