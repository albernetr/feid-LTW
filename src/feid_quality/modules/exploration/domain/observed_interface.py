"""`ObservedInterface` (CR-16): one interface of a component as its real traffic shows it — method and path template —
with what it learnt (see `interface_shape`): the shape of its JSON, its codes, samples, baseline and drift. Its id says
which one it is (see `interfaces.interface_id`)."""
from __future__ import annotations

import dataclasses
import datetime as dt

IDENTITY = ('id', 'project_id', 'module', 'method', 'path_template', 'origin')


@dataclasses.dataclass(frozen=True)
class ObservedInterface:
    id: str
    project_id: str
    module: str
    method: str
    path_template: str
    origin: str | None           # the server it answers from
    learnt: dict
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    def document(self) -> dict:
        """All it knows as one document, the form `interface_shape` works with."""
        return {**self.learnt, **{name: getattr(self, name) for name in IDENTITY}}

    @staticmethod
    def parts(document: dict) -> dict:
        """The fields of a document: who it is, and what it learnt."""
        return {**{name: document.get(name) for name in IDENTITY},
                'learnt': {k: v for k, v in document.items() if k not in IDENTITY}}
