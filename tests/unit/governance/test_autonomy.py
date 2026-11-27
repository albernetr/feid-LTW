"""P6: the AI proposes; a write capability disposes."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.modules.governance.domain.actor import Actor, ActorKind, AutonomyLevel  # noqa: E402
from feid_quality.modules.governance.domain.autonomy import Decision, decide  # noqa: E402
from feid_quality.shared_kernel.effects import EffectClass as E  # noqa: E402


def agent(level=None, allowed=None):
    return Actor('a', ActorKind.AGENT, 'Agente', autonomy_level=level, allowed_capabilities=allowed)


@pytest.mark.parametrize('level, effect, expected', [
    (AutonomyLevel.READ_ONLY, E.WRITE, Decision.DENY),
    (None, E.WRITE, Decision.ALLOW),                         # default PROPOSE: drafts only
    (None, E.EXECUTE, Decision.PROPOSE),
    (AutonomyLevel.ACT_WITH_APPROVAL, E.EXECUTE, Decision.ALLOW),
    (AutonomyLevel.ACT_REVERSIBLE, E.APPROVE, Decision.DENY),
    (AutonomyLevel.ACT_REVERSIBLE, E.DESTRUCTIVE, Decision.DENY),
    (AutonomyLevel.READ_ONLY, E.SUGGEST, Decision.ALLOW),
])
def test_autonomy_table(level, effect, expected):
    assert decide(agent(level), effect, 'x.y').decision is expected


def test_only_reversible_agents_and_people_may_change_approved_artifacts():
    assert not decide(agent(), E.WRITE, 'x.y').may_change_approved
    assert decide(agent(AutonomyLevel.ACT_REVERSIBLE), E.WRITE, 'x.y').may_change_approved
    assert decide(Actor('h', ActorKind.HUMAN, 'Persona'), E.DESTRUCTIVE, 'x.y').may_change_approved


def test_an_allow_list_only_narrows():
    assert decide(agent(allowed=frozenset({'x.read'})), E.READ, 'x.other').decision is Decision.DENY
    assert decide(agent(allowed=frozenset({'x.read'})), E.READ, 'x.read').decision is Decision.ALLOW
