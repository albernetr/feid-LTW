"""Capability descriptors, one file per context. Each handler is a thin adapter over the module facade."""
from . import governance, projects, representation, requirements

ALL = [*governance.CAPABILITIES, *projects.CAPABILITIES, *representation.CAPABILITIES, *requirements.CAPABILITIES]
