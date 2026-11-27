"""Autonomy policy (P6, capability-registry.md section 3): "AI proposes; a write capability disposes".

| Effect            | Human | READ_ONLY | PROPOSE  | ACT_WITH_APPROVAL | ACT_REVERSIBLE |
|-------------------|-------|-----------|----------|-------------------|----------------|
| READ, SUGGEST     | allow | allow     | allow    | allow             | allow          |
| WRITE             | allow | deny      | drafts   | drafts            | allow          |
| EXECUTE           | allow | deny      | propose  | allow             | allow          |
| APPROVE           | allow | deny      | deny     | deny              | deny           |
| DESTRUCTIVE       | allow | deny      | deny     | deny              | deny           |

"drafts": the write is allowed, but changing an APPROVED/ACTIVE artifact becomes a change proposal; the
capability checks that against the artifact state (`may_change_approved`). EXECUTE also requires the
environment to allow agents (`environments.agent_execution_allowed`), checked by the execution capability.
An allow-list on the actor can only narrow this table."""
from __future__ import annotations

import dataclasses
from enum import Enum

from feid_quality.shared_kernel.effects import EffectClass

from .actor import Actor, AutonomyLevel


class Decision(str, Enum):
    ALLOW = 'ALLOW'
    PROPOSE = 'PROPOSE'   # must become a ChangeProposal pending approval
    DENY = 'DENY'


@dataclasses.dataclass(frozen=True)
class AutonomyDecision:
    decision: Decision
    reason: str
    may_change_approved: bool = False


_ALWAYS_HUMAN = (EffectClass.APPROVE, EffectClass.DESTRUCTIVE)


def decide(actor: Actor, effect: EffectClass, capability_id: str) -> AutonomyDecision:
    if actor.is_human:
        return AutonomyDecision(Decision.ALLOW, 'Persona: todas las capacidades de sus proyectos.', True)
    if actor.allowed_capabilities is not None and capability_id not in actor.allowed_capabilities:
        return AutonomyDecision(Decision.DENY, f'El actor no tiene habilitada la capacidad {capability_id}.')
    if effect in (EffectClass.READ, EffectClass.SUGGEST):
        return AutonomyDecision(Decision.ALLOW, 'Leer y sugerir no cambia nada.')
    if effect in _ALWAYS_HUMAN:
        return AutonomyDecision(Decision.DENY, 'Aprobar, archivar o descartar lo decide siempre una persona.')
    level = actor.effective_autonomy
    if level is AutonomyLevel.READ_ONLY:
        return AutonomyDecision(Decision.DENY, 'El actor es de solo lectura.')
    if effect is EffectClass.WRITE:
        if level is AutonomyLevel.ACT_REVERSIBLE:
            return AutonomyDecision(Decision.ALLOW, 'Puede crear y modificar de forma reversible.', True)
        return AutonomyDecision(Decision.ALLOW, 'Puede crear borradores; cambiar algo aprobado requiere propuesta.')
    # EXECUTE
    if level is AutonomyLevel.PROPOSE:
        return AutonomyDecision(Decision.PROPOSE, 'Ejecutar requiere la aprobación de una persona.')
    return AutonomyDecision(Decision.ALLOW, 'Puede ejecutar en ambientes que lo permitan.',
                            level is AutonomyLevel.ACT_REVERSIBLE)
