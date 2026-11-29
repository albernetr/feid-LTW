"""Secrets of the installation: only their NAMES are ever stored or shown; the values live in the operating system
credential store (P12, SecretRef)."""
from __future__ import annotations

import re

from feid_quality.shared_kernel.errors import InvalidValue

SECRET_NAME = re.compile(r'[\w.-]{1,64}')


def clean_secret_name(name: str | None) -> str:
    name = (name or '').strip()
    if not SECRET_NAME.fullmatch(name):
        raise InvalidValue('Nombre de secreto inválido (letras, números, . _ -; hasta 64)')
    return name
