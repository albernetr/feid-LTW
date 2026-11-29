"""The screens of the web that stand on their own (no v1 host): each one registers its routes here, once, when the
application starts."""
from __future__ import annotations

from feid_quality.entrypoints.web.projects import screen as projects


def register() -> None:
    projects.register()
