"""How every screen of the web talks to FEID Quality: one `invoke` for the capabilities (R4), the person signed in
on this browser and the project they work on. Whoever starts the application configures it once (`configure`):
the invoke it hands in decides who the actor is and runs the capability pipeline."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from nicegui import app

from feid_quality.capabilities import CapabilityError

Invoke = Callable[..., dict]

_invoke: Invoke | None = None
_background: Callable[..., Callable[..., dict]] | None = None
_data_folder: Callable[[], Path] | None = None
EVIDENCE = 'evidence'   # inside the data folder: what executions keep (screenshots, traces, videos, views)


def configure(invoke: Invoke, *, data_folder: Callable[[], Path],
              background: Callable[..., Callable[..., dict]]) -> None:
    """`data_folder`: where the installation keeps its data, asked each time (it can change while running).
    `background(capability_id, payload, project_id=)`: the same call, bound now to the person on this browser, to
    run later in a thread (a thread has no browser session), with another payload if it is given one."""
    global _invoke, _background, _data_folder
    _invoke, _background, _data_folder = invoke, background, data_folder


def data_folder() -> Path:
    if _data_folder is None:
        raise RuntimeError('La web no está configurada: falta session.configure(...) al arrancar')
    return Path(_data_folder())


def evidence_folder() -> Path:
    return data_folder() / EVIDENCE


def invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
    """Runs a capability. A refusal arrives as `ValueError` with the message to show the person."""
    if _invoke is None:
        raise RuntimeError('La web no está configurada: falta session.configure(invoke) al arrancar')
    try:
        return _invoke(capability_id, payload, project_id=project_id)
    except CapabilityError as exc:
        raise ValueError(exc.message) from exc


def in_background(capability_id: str, payload: dict | None = None, *, project_id: str | None = None):
    """A call to hand to `run.io_bound`: whoever is on this browser now stays its actor in the thread. Called with a
    payload, that one goes instead (something that calls it again and again, like a tap)."""
    if _background is None:
        raise RuntimeError('La web no está configurada: falta session.configure(...) al arrancar')
    call = _background(capability_id, payload, project_id=project_id)

    def run_it(later: dict | None = None) -> dict:
        try:
            return call(later)
        except CapabilityError as exc:
            raise ValueError(exc.message) from exc
    return run_it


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


# --------------------------------------------------------------------------- what the next page tells them

NOTICES = 'notices'


def notify_next(message: str, **options) -> None:
    """A notice shown by the page they land on (one shown before leaving a page goes with it). `options`: as
    `ui.notify` takes them."""
    app.storage.user[NOTICES] = [*app.storage.user.get(NOTICES, []), {'message': message, **options}]


def take_notices() -> list[dict]:
    return app.storage.user.pop(NOTICES, [])


# --------------------------------------------------------------------------- the project they work on

def active_project_id() -> str | None:
    return invoke('projects.active.get')['project_id']


def set_active_project(project_id: str | None) -> None:
    invoke('projects.active.set', {'project_id': project_id})
