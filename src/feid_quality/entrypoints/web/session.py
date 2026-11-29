"""How every screen of the web talks to FEID Quality: one `invoke` for the capabilities (R4), the person signed in
on this browser and the project they work on. Whoever starts the application configures it once (`configure`):
the invoke it hands in decides who the actor is and runs the capability pipeline."""
from __future__ import annotations

from typing import Callable

from nicegui import app

from feid_quality.capabilities import CapabilityError

Invoke = Callable[..., dict]

_invoke: Invoke | None = None


def configure(invoke: Invoke) -> None:
    global _invoke
    _invoke = invoke


def invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
    """Runs a capability. A refusal arrives as `ValueError` with the message to show the person."""
    if _invoke is None:
        raise RuntimeError('La web no está configurada: falta session.configure(invoke) al arrancar')
    try:
        return _invoke(capability_id, payload, project_id=project_id)
    except CapabilityError as exc:
        raise ValueError(exc.message) from exc


# --------------------------------------------------------------------------- the person on this browser

def signed_in_id() -> str | None:
    try:
        return app.storage.user.get('user_id')
    except Exception:   # outside a page (startup, tests) there is no browser storage
        return None


def current_user() -> dict | None:
    """The person signed in on this browser, as their account fields (secrets come masked), or None."""
    user_id = signed_in_id()
    if not user_id:
        return None
    try:
        record = invoke('governance.users.get', {'record_id': user_id})['record']
    except ValueError:   # the account was deleted while the session was open
        return None
    return {**record['attributes'], 'id': record['id']}


def display_name(user: dict) -> str:
    return f'{user.get("first_name", "")} {user.get("last_name", "")}'.strip() or user.get('email', '') or user['id']


def sign_in(user_id: str) -> None:
    app.storage.user['user_id'] = user_id


def sign_out() -> None:
    app.storage.user.clear()


# --------------------------------------------------------------------------- the project they work on

def active_project_id() -> str | None:
    return invoke('projects.active.get')['project_id']


def set_active_project(project_id: str | None) -> None:
    invoke('projects.active.set', {'project_id': project_id})
