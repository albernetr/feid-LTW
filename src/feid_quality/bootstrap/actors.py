"""Who acts without being a person's account, and what each one may do."""
from __future__ import annotations

from feid_quality.modules.governance.api import Actor, ActorKind, AutonomyLevel

# Whoever runs this installation from the command line, or opened it before anybody signed in.
LOCAL = Actor('local', ActorKind.HUMAN, 'Usuario local')
# What runs a flow on its own may only run.
_RUNS = frozenset({'execution.runs.start', 'execution.runs.advance', 'execution.runs.cancel'})
SCHEDULER = Actor('scheduler', ActorKind.AUTOMATION, 'Programación automática', AutonomyLevel.ACT_REVERSIBLE,
                  _RUNS | {'execution.scheduler.take', 'execution.scheduler.report'})
# What the protocol needs: nothing of people, secrets, connections or approvals, and what a person approved is not changed.
AGENT = Actor('agent', ActorKind.AGENT, 'Agente (CLI / API)', AutonomyLevel.ACT_WITH_APPROVAL, _RUNS | {
    'projects.list', 'projects.create', 'agents.specs.schema', 'agents.specs.validate', 'agents.specs.digest', 'agents.specs.import',
    'agents.bundle.schema', 'agents.bundle.validate', 'agents.bundle.import', 'agents.bundle.export', 'agents.token.check',
    'execution.tests.run', 'execution.records.get', 'execution.failure.get'})
