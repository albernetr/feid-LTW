"""The people of the installation (CR-27): registering, signing in, changing their own data and leaving."""
from __future__ import annotations

import dataclasses
import datetime as dt
import functools
import uuid
from typing import Protocol

from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound, PreconditionFailed

from ..domain.account import Account, SignIn, checked_password, key_of
from .passwords import hash_password, verify_password

REFUSED = 'Correo o contraseña incorrectos'


@functools.lru_cache(maxsize=1)
def _nobody() -> str:
    """What is checked when there is no such account: it takes the same time."""
    return hash_password(str(uuid.uuid4()))


class AccountRepository(Protocol):
    def get(self, account_id: str) -> Account | None: ...

    def by_email(self, email_key: str) -> Account | None: ...

    def by_windows(self, windows_key: str) -> Account | None: ...

    def list(self) -> list[Account]: ...

    def add(self, account: Account) -> None: ...

    def update(self, account: Account) -> None: ...

    def delete(self, account_id: str) -> None: ...


def get(repository: AccountRepository, account_id: str) -> Account:
    found = repository.get(account_id)
    if found is None:
        raise NotFound('Esa cuenta ya no existe', account_id=account_id)
    return found


def _nobody_else(repository: AccountRepository, account: Account) -> Account:
    other = repository.by_email(account.email_key)
    if other is not None and other.id != account.id:
        raise Conflict(f'Ya existe una cuenta con el correo «{account.email}»')
    other = repository.by_windows(account.windows_key) if account.windows_key else None
    if other is not None and other.id != account.id:
        raise Conflict(f'Ya existe una cuenta para el usuario de Windows «{account.windows_username}»')
    return account


def register(repository: AccountRepository, *, first_name: str, last_name: str, email: str, sign_in: SignIn,
             password: str | None, windows_username: str | None, by: str, at: dt.datetime) -> Account:
    by_password = sign_in is SignIn.PASSWORD
    account = Account(id=str(uuid.uuid4()), first_name=first_name, last_name=last_name, email=email, sign_in=sign_in,
                      password_hash=hash_password(checked_password(password)) if by_password else None,
                      windows_username=None if by_password else windows_username, created_by=by, created_at=at,
                      updated_by=by, updated_at=at).checked()
    repository.add(_nobody_else(repository, account))
    return account


def with_password(repository: AccountRepository, email: str, password: str) -> Account:
    found = repository.by_email(key_of(email))
    usable = found is not None and found.sign_in is SignIn.PASSWORD
    if not verify_password(password, found.password_hash if usable else _nobody()) or not usable:
        raise InvalidValue(REFUSED)
    return found


def as_os_user(repository: AccountRepository, username: str) -> Account:
    found = repository.by_windows(key_of(username))
    if found is None:
        raise NotFound(f'Todavía no hay una cuenta para el usuario de Windows «{username}»')
    return found


def update(repository: AccountRepository, account_id: str, *, by: str, at: dt.datetime, **fields) -> Account:
    current = get(repository, account_id)
    changed = dataclasses.replace(current, **fields, updated_by=by, updated_at=at, revision=current.revision + 1).checked()
    repository.update(_nobody_else(repository, changed))
    return changed


def change_password(repository: AccountRepository, account_id: str, *, current: str, new: str, by: str, at: dt.datetime) -> Account:
    account = get(repository, account_id)
    if account.sign_in is not SignIn.PASSWORD:
        raise PreconditionFailed('Esta cuenta entra con el usuario de Windows: no tiene contraseña')
    if not verify_password(current, account.password_hash):
        raise InvalidValue('La contraseña actual no es esa')
    return update(repository, account_id, by=by, at=at, password_hash=hash_password(checked_password(new)))


def delete(repository: AccountRepository, account_id: str) -> Account:
    found = get(repository, account_id)
    if len(repository.list()) <= 1:
        raise PreconditionFailed('No se puede eliminar la última cuenta: nadie podría volver a entrar')
    repository.delete(account_id)
    return found


def put(repository: AccountRepository, account: Account) -> bool:
    """One that comes from a previous installation, as it was; False if it is already here."""
    if repository.get(account.id) is not None:
        return False
    repository.add(_nobody_else(repository, account.checked()))
    return True
