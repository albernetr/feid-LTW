"""Capability descriptors, one file per context. Each handler is a thin adapter over the module facade."""
from . import (defects, execution, exploration, governance, materialization, projects, representation, requirements, schedules, status,
               suites, test_design, workflows)

ALL = [*governance.CAPABILITIES, *projects.CAPABILITIES, *representation.CAPABILITIES, *requirements.CAPABILITIES,
       *test_design.CAPABILITIES, *materialization.CAPABILITIES,
       *workflows.CAPABILITIES, *suites.CAPABILITIES, *execution.CAPABILITIES,
       *schedules.CAPABILITIES, *status.CAPABILITIES, *exploration.CAPABILITIES, *defects.CAPABILITIES]
