"""Passphrase-sealed envelope (PBKDF2 + Fernet) for configuration files that carry secrets and travel between
people: the passphrase goes through another channel, never next to the file."""
from __future__ import annotations

import base64
import json
import os

PBKDF2_ITERATIONS = 390_000


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=PBKDF2_ITERATIONS)
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode('utf-8')))


def seal(payload: dict, passphrase: str, *, format: str) -> bytes:
    """Encrypts `payload` with a key derived from `passphrase`; returns the bytes of the file to hand over."""
    from cryptography.fernet import Fernet
    salt = os.urandom(16)
    token = Fernet(_derive_key(passphrase, salt)).encrypt(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    envelope = {'format': format, 'salt': base64.b64encode(salt).decode('ascii'), 'ciphertext': token.decode('ascii')}
    return json.dumps(envelope, indent=2, ensure_ascii=False).encode('utf-8')


def unseal(data: bytes | str, passphrase: str, *, format: str,
           unrecognized: str = 'El archivo no es una configuración reconocible.') -> dict:
    """Inverse of `seal`. Every failure is a ValueError with a message meant for the person importing."""
    from cryptography.fernet import Fernet, InvalidToken
    try:
        envelope = json.loads(data)
    except ValueError:
        raise ValueError('El archivo no es una configuración válida (JSON inválido).')
    if not isinstance(envelope, dict) or envelope.get('format') != format:
        raise ValueError(unrecognized)
    try:
        salt = base64.b64decode(envelope['salt'])
        token = envelope['ciphertext'].encode('ascii')
    except (KeyError, ValueError, AttributeError):
        raise ValueError('El archivo está corrupto o incompleto.')
    try:
        plaintext = Fernet(_derive_key(passphrase, salt)).decrypt(token)
    except InvalidToken:
        raise ValueError('La frase no coincide con la que se usó para exportar este archivo.')
    return json.loads(plaintext)
