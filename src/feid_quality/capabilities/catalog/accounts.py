"""The people who sign in (CR-27). Nobody has more rights than another: an account says who did what. Letting someone in or
out, or changing their data, is always done by a person; a password is written here and never shown."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import ApprovalRequired, InvalidValue

from ..context import CapabilityContext
from ..descriptor import Capability
from .projects import ACTIVE_SETTING

ACCOUNT = ArtifactType.USER_ACCOUNT.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class AccountOut(BaseModel):
    id: str
    name: str
    first_name: str
    last_name: str
    email: str
    sign_in: governance.SignIn = Field(description='Con contraseña, o como el usuario de Windows de su equipo')
    windows_username: str | None
    created_at: dt.datetime


class AccountOutput(BaseModel):
    account: AccountOut


class ListOutput(BaseModel):
    accounts: list[AccountOut] = Field(description='Por nombre')


class AccountRef(_Input):
    account_id: str = Field(..., max_length=36)


def _out(a: governance.Account) -> AccountOut:
    return AccountOut(id=a.id, name=a.name, first_name=a.first_name, last_name=a.last_name, email=a.email, sign_in=a.sign_in,
                      windows_username=a.windows_username, created_at=a.created_at)


def _touched(ctx: CapabilityContext, account: governance.Account) -> AccountOutput:
    ctx.touch(ACCOUNT, account.id, account.revision)
    return AccountOutput(account=_out(account))


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(accounts=[_out(a) for a in governance.accounts(ctx.connection)])


def _get(ctx: CapabilityContext, data: AccountRef) -> AccountOutput:
    return AccountOutput(account=_out(governance.get_account(ctx.connection, data.account_id)))


class EntryOutput(BaseModel):
    any_account: bool = Field(description='false: hay que crear la primera')
    windows_username: str = Field(description='Quien tiene abierta la sesión de este equipo')
    windows_account: str | None = Field(description='El nombre de su cuenta, si la tiene')


def _entry(ctx: CapabilityContext, data: _Input) -> EntryOutput:
    own = governance.os_user_account(ctx.connection)
    return EntryOutput(any_account=bool(governance.accounts(ctx.connection)), windows_username=governance.os_username(),
                       windows_account=own.name if own else None)


class Person(_Input):
    first_name: str = Field(..., max_length=255)
    last_name: str = Field(..., max_length=255)
    email: str = Field(..., max_length=255)


class RegisterInput(Person):
    sign_in: governance.SignIn = governance.SignIn.PASSWORD
    password: str | None = Field(None, max_length=255, repr=False, description=f'{governance.MIN_PASSWORD} caracteres o más')


def _register(ctx: CapabilityContext, data: RegisterInput) -> AccountOutput:
    return _touched(ctx, governance.register_account(ctx.connection, **data.model_dump(), by=ctx.actor.id, at=utc_now()))


class SignInInput(_Input):
    sign_in: governance.SignIn = governance.SignIn.PASSWORD
    email: str = Field('', max_length=255)
    password: str = Field('', max_length=255, repr=False)


def _sign_in(ctx: CapabilityContext, data: SignInInput) -> AccountOutput:
    if not ctx.actor.is_human:
        raise ApprovalRequired('Entrar es de las personas')
    if data.sign_in is governance.SignIn.WINDOWS:
        return _touched(ctx, governance.account_as_os_user(ctx.connection))
    return _touched(ctx, governance.account_with_password(ctx.connection, data.email, data.password))


class UpdateInput(AccountRef):
    first_name: str | None = Field(None, max_length=255)
    last_name: str | None = Field(None, max_length=255)
    email: str | None = Field(None, max_length=255)


def _update(ctx: CapabilityContext, data: UpdateInput) -> AccountOutput:
    given = {k: getattr(data, k) or '' for k in data.model_fields_set - {'account_id'}}
    return _touched(ctx, governance.update_account(ctx.connection, data.account_id, **given, by=ctx.actor.id, at=utc_now()))


class PasswordInput(_Input):
    current: str = Field('', max_length=255, repr=False)
    new: str = Field('', max_length=255, repr=False)


def _change_password(ctx: CapabilityContext, data: PasswordInput) -> AccountOutput:
    """Only one's own, knowing it."""
    if governance.find_account(ctx.connection, ctx.actor.id) is None:
        raise InvalidValue('Entra con tu cuenta para cambiar su contraseña')
    return _touched(ctx, governance.change_password(ctx.connection, ctx.actor.id, current=data.current, new=data.new,
                                                    by=ctx.actor.id, at=utc_now()))


def _delete(ctx: CapabilityContext, data: AccountRef) -> AccountOutput:
    gone = governance.delete_account(ctx.connection, data.account_id)
    governance.forget_setting(ctx.connection, ACTIVE_SETTING + gone.id)
    governance.forget_threads_of(ctx.connection, gone.id)
    return _touched(ctx, gone)


CAPABILITIES = [
    Capability('governance.accounts.list', 'Las cuentas de la instalación.', EffectClass.READ, _Input, ListOutput, _list),
    Capability('governance.accounts.get', 'Una cuenta.', EffectClass.READ, AccountRef, AccountOutput, _get),
    Capability('governance.accounts.entry', 'Cómo se puede entrar en este equipo.', EffectClass.READ, _Input, EntryOutput, _entry),
    Capability('governance.accounts.register', 'Crea una cuenta: con contraseña, o para el usuario de Windows de este equipo.',
               EffectClass.APPROVE, RegisterInput, AccountOutput, _register),
    Capability('governance.accounts.sign_in', 'Comprueba quién entra.', EffectClass.EXECUTE, SignInInput, AccountOutput, _sign_in),
    Capability('governance.accounts.update', 'Cambia el nombre o el correo de una cuenta.', EffectClass.APPROVE, UpdateInput,
               AccountOutput, _update),
    Capability('governance.accounts.change_password', 'Cambia la contraseña propia, sabiendo la actual.', EffectClass.APPROVE,
               PasswordInput, AccountOutput, _change_password),
    Capability('governance.accounts.delete', 'Elimina una cuenta; lo que hizo queda. La última no se elimina.',
               EffectClass.DESTRUCTIVE, AccountRef, AccountOutput, _delete),
]
