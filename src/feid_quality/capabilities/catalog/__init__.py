"""Capability descriptors, one file per context. Each handler is a thin adapter over the module facade."""
from . import governance, projects, requirements

ALL = [*governance.CAPABILITIES, *projects.CAPABILITIES, *requirements.CAPABILITIES]
