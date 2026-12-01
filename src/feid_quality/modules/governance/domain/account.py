"""`Account` (CR-27): a person who signs in. Nobody has more rights than another: it says who did what. It is told apart by
its email, whatever its case, and signs in with a password or as the operating system's user of this machine."""
from __future__ import annotations

import dataclasses
import datetime as dt
import re
from enum import Enum

from feid_quality.shared_kernel.errors import InvalidValue

EMAIL = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')
MAX_NAME, MAX_EMAIL, MAX_OS_USER = 100, 255, 255
MIN_PASSWORD, MAX_PASSWORD = 8, 255


class SignIn(str, Enum):
    PASSWORD = 'PASSWORD'
    WINDOWS = 'WINDOWS'


def key_of(text: str | None) -> str:
    return (text or '').strip().casefold()


def checked_password(password: str | None) -> str:
    if not password or len(password) < MIN_PASSWORD:
        raise InvalidValue(f'La contraseña debe tener al menos {MIN_PASSWORD} caracteres')
    if len(password) > MAX_PASSWORD:
        raise InvalidValue(f'La contraseña admite hasta {MAX_PASSWORD} caracteres')
    return password


@dataclasses.dataclass(frozen=True)
class Account:
    id: str
    first_name: str
    last_name: str
    email: str
    sign_in: SignIn
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    password_hash: str | None = dataclasses.field(default=None, repr=False)
    windows_username: str | None = None
    revision: int = 1

    @property
    def name(self) -> str:
        return f'{self.first_name} {self.last_name}'.strip() or self.email

    @property
    def email_key(self) -> str:
        return key_of(self.email)

    @property
    def windows_key(self) -> str | None:
        return key_of(self.windows_username) or None

    def checked(self) -> 'Account':
        clean = dataclasses.replace(self, first_name=(self.first_name or '').strip(), last_name=(self.last_name or '').strip(),
                                    email=(self.email or '').strip(), windows_username=(self.windows_username or '').strip() or None)
        if not clean.first_name or not clean.last_name:
            raise InvalidValue('Nombre y apellidos son obligatorios')
        if len(clean.first_name) > MAX_NAME or len(clean.last_name) > MAX_NAME:
            raise InvalidValue(f'Nombre y apellidos admiten hasta {MAX_NAME} caracteres cada uno')
        if not EMAIL.fullmatch(clean.email) or len(clean.email) > MAX_EMAIL:
            raise InvalidValue('Correo inválido')
        if clean.sign_in is SignIn.PASSWORD and not clean.password_hash:
            raise InvalidValue('Falta la contraseña')
        if clean.sign_in is SignIn.WINDOWS and not clean.windows_username:
            raise InvalidValue('Falta el usuario de Windows')
        return clean
