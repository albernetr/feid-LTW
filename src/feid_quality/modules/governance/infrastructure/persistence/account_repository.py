"""SQL implementation of `AccountRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

import dataclasses

from sqlalchemy import Connection, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from feid_quality.shared_kernel.errors import Conflict

from ...domain.account import Account, SignIn
from .tables import USER_ACCOUNTS

A = USER_ACCOUNTS.c
_FIELDS = [f.name for f in dataclasses.fields(Account)]


class SqlAccountRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, account_id: str) -> Account | None:
        return self._one(A.id == account_id)

    def by_email(self, email_key: str) -> Account | None:
        return self._one(A.email_key == email_key)

    def by_windows(self, windows_key: str) -> Account | None:
        return self._one(A.windows_key == windows_key)

    def list(self) -> list[Account]:
        """By name."""
        query = select(USER_ACCOUNTS).order_by(A.first_name, A.last_name, A.email_key)
        return [_account(row) for row in self._connection.execute(query).mappings()]

    def add(self, account: Account) -> None:
        try:
            with self._connection.begin_nested():
                self._connection.execute(insert(USER_ACCOUNTS).values(**_row(account)))
        except IntegrityError as exc:
            raise Conflict('Otra persona acaba de registrar ese correo o ese usuario de Windows') from exc

    def update(self, account: Account) -> None:
        self._connection.execute(update(USER_ACCOUNTS).where(A.id == account.id).values(**_row(account)))

    def delete(self, account_id: str) -> None:
        self._connection.execute(delete(USER_ACCOUNTS).where(A.id == account_id))

    def _one(self, condition) -> Account | None:
        row = self._connection.execute(select(USER_ACCOUNTS).where(condition)).mappings().first()
        return _account(row) if row else None


def _row(account: Account) -> dict:
    return {**{name: getattr(account, name) for name in _FIELDS}, 'sign_in': account.sign_in.value,
            'email_key': account.email_key, 'windows_key': account.windows_key}


def _account(row) -> Account:
    return Account(**{**{name: row[name] for name in _FIELDS}, 'sign_in': SignIn(row['sign_in'])})
