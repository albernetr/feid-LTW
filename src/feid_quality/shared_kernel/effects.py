"""Effect classes of a capability (capability-registry.md section 3). Shared because both the capability
pipeline and the governance autonomy policy reason about them."""
from enum import Enum


class EffectClass(str, Enum):
    READ = 'READ'                # reads, changes nothing
    SUGGEST = 'SUGGEST'          # AI proposal, never persists anything
    WRITE = 'WRITE'              # reversible create/modify (versioned)
    EXECUTE = 'EXECUTE'          # runs against a system under test
    APPROVE = 'APPROVE'          # moves a lifecycle to approved or decides a proposal
    DESTRUCTIVE = 'DESTRUCTIVE'  # archives or discards

    @property
    def writes(self) -> bool:
        return self not in (EffectClass.READ, EffectClass.SUGGEST)
