"""Who acts: a person, an agent, a service or an automation. Every capability call carries one."""
from __future__ import annotations

import dataclasses
from enum import Enum


class ActorKind(str, Enum):
    HUMAN = 'HUMAN'
    AGENT = 'AGENT'
    SERVICE = 'SERVICE'
    AUTOMATION = 'AUTOMATION'


class AutonomyLevel(str, Enum):
    """How far a non-human actor may go on its own (agents.autonomy_level). See `autonomy.decide`."""
    READ_ONLY = 'READ_ONLY'
    PROPOSE = 'PROPOSE'
    ACT_WITH_APPROVAL = 'ACT_WITH_APPROVAL'
    ACT_REVERSIBLE = 'ACT_REVERSIBLE'


@dataclasses.dataclass(frozen=True)
class Actor:
    id: str
    kind: ActorKind
    display_name: str
    autonomy_level: AutonomyLevel | None = None           # non-human only; None means PROPOSE
    allowed_capabilities: frozenset[str] | None = None    # non-human only; None means no allow-list

    @property
    def is_human(self) -> bool:
        return self.kind is ActorKind.HUMAN

    @property
    def effective_autonomy(self) -> AutonomyLevel | None:
        return None if self.is_human else (self.autonomy_level or AutonomyLevel.PROPOSE)


# what acts without being a person's account
SYSTEM_ACTORS = {'v1-local': 'usuario local', 'feid-quality': 'sistema', 'v1-migration': 'migración de la v1',
                 'scheduler': 'Programación automática', 'agent': 'Agente (CLI / API)'}


@dataclasses.dataclass(frozen=True)
class ActorNames:
    """How a screen names whoever did something."""
    accounts: dict[str, str]

    def of(self, actor_id: str | None) -> str:
        if not actor_id:
            return ''
        return SYSTEM_ACTORS.get(actor_id) or self.accounts.get(actor_id) or '(usuario eliminado)'
