"""Where a browser test may go: its base URL and the hosts the environment trusts (SSO/MFA providers that
redirect elsewhere), never any other domain."""
from __future__ import annotations

from urllib.parse import urljoin, urlparse

__all__ = ['ui_base', 'allowed_hosts', 'resolve_url']


def ui_base(environment: dict) -> str:
    return environment.get('ui_base_url') or environment.get('base_url', '')


def allowed_hosts(environment: dict) -> set[str]:
    host = urlparse(ui_base(environment)).hostname
    if not host:
        raise ValueError('Configura la URL base del ambiente.')
    return {host} | {h for h in (environment.get('trusted_hosts') or []) if h}


def resolve_url(base: str, target: str, hosts: set[str]) -> str:
    url = target if urlparse(target).scheme else urljoin(base.rstrip('/') + '/', target.lstrip('/'))
    if urlparse(url).hostname not in hosts:
        raise ValueError('Navegación fuera del host autorizado.')
    return url
