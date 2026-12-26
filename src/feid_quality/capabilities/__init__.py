"""Single entry point for business operations: registry, contracts and the capability pipeline (see docs/architecture/capability-registry.md)."""
from .descriptor import Capability
from .errors import CapabilityError, ErrorCode
from .pipeline import CapabilityPipeline
from .registry import CapabilityRegistry

__all__ = ['Capability', 'CapabilityError', 'ErrorCode', 'CapabilityPipeline', 'CapabilityRegistry']
