"""Secret store: the operating system credential store (keyring), with an environment variable of the same name
as fallback. Only secret *names* are ever persisted elsewhere; values live here (P12, SecretRef)."""
from __future__ import annotations

import os
import re

SECRET_NAME = re.compile(r'[\w.-]{1,64}')
PART_SIZE = 600          # Windows Credential Manager takes 2560 bytes per entry: a longer value (a session) goes in parts
PARTS = 'ltw-parts:'     # what the entry of a value in parts says, with how many; a part is `name#n` (never a valid name)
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

    def _stored(self, name: str) -> str | None:
        return _keyring().get_password(self.service, name)

    def _parts(self, name: str) -> int:
        """How many parts the stored value is in; 0 when it is a single entry or there is none."""
        head = self._stored(name) or ''
        return int(head[len(PARTS):]) if head.startswith(PARTS) else 0

    def get(self, name: str) -> str | None:
        """Credential store first; environment variable with the same name as fallback."""
        try:
            count = self._parts(name)
            if count:
                parts = [self._stored(f'{name}#{n}') for n in range(count)]
                value = None if None in parts else ''.join(parts)
            else:
                value = self._stored(name)
        except Exception:
            value = None
        return value or os.environ.get(name) or None

    def set(self, name: str, value: str) -> None:
        validate_secret_name(name)
        if not value:
            raise ValueError('El valor del secreto no puede estar vacío')
        before = self._parts(name)
        parts = [value[i:i + PART_SIZE] for i in range(0, len(value), PART_SIZE)]             if len(value) > PART_SIZE or value.startswith(PARTS) else []
        for n, part in enumerate(parts):
            _keyring().set_password(self.service, f'{name}#{n}', part)
        _keyring().set_password(self.service, name, f'{PARTS}{len(parts)}' if parts else value)
        for n in range(len(parts), before):
            self._forget(f'{name}#{n}')

    def delete(self, name: str) -> None:
        try:
            count = self._parts(name)
        except Exception:
            count = 0
        for entry in [name, *(f'{name}#{n}' for n in range(count))]:
            self._forget(entry)

    def _forget(self, entry: str) -> None:
        try:
            _keyring().delete_password(self.service, entry)
        except Exception:
            pass
