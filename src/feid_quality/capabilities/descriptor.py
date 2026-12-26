"""What defines a capability (capability-registry.md section 1)."""
from __future__ import annotations

import dataclasses
import re
from typing import TYPE_CHECKING, Callable

from pydantic import BaseModel

from feid_quality.shared_kernel.effects import EffectClass

if TYPE_CHECKING:
    from .context import CapabilityContext

CAPABILITY_ID = re.compile(r'^[a-z][a-z_]*(\.[a-z][a-z_]*)+$')

Handler = Callable[['CapabilityContext', BaseModel], 'BaseModel | dict']


@dataclasses.dataclass(frozen=True)
class Capability:
    """`id` is `<context>.<verb>` (stable, English). The handler receives the validated input model and returns
    the output model or a dict that validates against it. It does its work through module facades only."""
    id: str
    purpose: str
    effect: EffectClass
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Handler
    events: tuple[str, ...] = ()
    requires_project: bool = False

    def __post_init__(self) -> None:
        if not CAPABILITY_ID.match(self.id):
            raise ValueError(f'Invalid capability id: {self.id!r} (expected <context>.<verb>)')
        if self.events and not self.effect.writes:
            raise ValueError(f'{self.id}: a {self.effect.value} capability cannot publish events')

    def describe(self) -> dict:
        return {'id': self.id, 'purpose': self.purpose, 'effect': self.effect.value, 'events': list(self.events),
                'requires_project': self.requires_project,
                'input_schema': self.input_model.model_json_schema(),
                'output_schema': self.output_model.model_json_schema()}
