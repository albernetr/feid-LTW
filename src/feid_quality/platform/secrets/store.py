"""Secret store: the operating system credential store (keyring), with an environment variable of the same name
as fallback. Only secret *names* are ever persisted elsewhere; values live here (P12, SecretRef)."""
from __future__ import annotations

import os
import re

SECRET_NAME = re.compile(r'[\w.-]{1,64}')
DEFAULT_SERVICE = 'local-test-workspace'   # the credential store service the v1 also uses: one set of secrets


def validate_secret_name(name: str) -> str:
    if not SECRET_NAME.fullmatch(name or ''):
        raise ValueError('Nombre de secreto inválido (letras, números, . _ -)')
    return name


def _keyring():
    import keyring  # imported lazily: environments without a keyring backend still start
    return keyring


class SecretStore:
    def __init__(self, service: str) -> None:
        self.service = service

    def get(self, name: str) -> str | None:
        """Credential store first; environment variable with the same name as fallback."""
        try:
            value = _keyring().get_password(self.service, name)
        except Exception:
            value = None
        return value or os.environ.get(name) or None

    def set(self, name: str, value: str) -> None:
        validate_secret_name(name)
        if not value:
            raise ValueError('El valor del secreto no puede estar vacío')
        _keyring().set_password(self.service, name, value)

    def delete(self, name: str) -> None:
        try:
            _keyring().delete_password(self.service, name)
        except Exception:
            pass
