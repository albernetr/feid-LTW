"""Who is signed in to the operating system that runs the application."""
from __future__ import annotations

import getpass


def current() -> str:
    try:
        return getpass.getuser()
    except Exception:    # a service without a user
        return ''
