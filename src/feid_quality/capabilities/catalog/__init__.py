"""Capability descriptors, one file per context. Each handler is a thin adapter over the module facade."""
from . import governance

ALL = [*governance.CAPABILITIES]
