"""Shared layout and widgets for every page."""
from .. import core, v2_bridge
from feid_quality.entrypoints.web.design_system.components import confirm

# The frame, the route guard and the session moved to the v2 web (CR-4/CR-30): the v1 screens that still live
# here use the same ones.
from feid_quality.entrypoints.web import session  # noqa: E402

session.configure(v2_bridge.invoke, data_folder=lambda: core.ROOT, background=v2_bridge.background_invoke)   # the v2 web uses the runtime and folder the v1 opened
from feid_quality.entrypoints.web.shell.frame import frame, protected_page  # noqa: E402,F401


def current_user():
    return session.current_user()


def current_user_id():
    return session.signed_in_id()


def login(user):
    session.sign_in(user['id'])


def confirm_with_phrase(message, phrase, on_yes, confirm_label='Confirmar'):
    confirm(message, on_yes, confirm_label, phrase=phrase)
