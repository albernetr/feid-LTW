"""Outbound HTTP clients. They use the operating system trust store by default (`truststore`), so calls keep
working behind corporate TLS inspection; callers can still pass their own `verify`."""
from __future__ import annotations

import ssl
from typing import Any

import httpx
import truststore


def system_trust_context() -> ssl.SSLContext:
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def http_client(**kwargs: Any) -> httpx.Client:
    kwargs.setdefault('verify', system_trust_context())
    return httpx.Client(**kwargs)
