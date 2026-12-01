"""Capability descriptors, one file per context. Each handler is a thin adapter over the module facade."""
from . import (agents, components, connectors, contract_exploration, datasets, defect_dispatch, defect_documents, defects, drafting, environment_sessions, environments, execution, exploration, features, governance, health_reports, history, history_list, materialization, models, observer, portable, projects, records, reports, representation, requests, requirements,
               runs, schedules, sequences, specification_automation, specification_records, specification_reports, status, storage, suites, team_config, test_design, test_items, workflows)

ALL = [*governance.CAPABILITIES, *connectors.CAPABILITIES, *models.CAPABILITIES, *storage.CAPABILITIES, *team_config.CAPABILITIES, *projects.CAPABILITIES, *test_items.CAPABILITIES, *components.CAPABILITIES, *environments.CAPABILITIES, *environment_sessions.CAPABILITIES, *representation.CAPABILITIES, *requirements.CAPABILITIES,
       *test_design.CAPABILITIES, *materialization.CAPABILITIES,
       *specification_records.CAPABILITIES, *specification_automation.CAPABILITIES, *specification_reports.CAPABILITIES, *drafting.CAPABILITIES,
       *workflows.CAPABILITIES, *suites.CAPABILITIES, *execution.CAPABILITIES, *datasets.CAPABILITIES, *history.CAPABILITIES, *history_list.CAPABILITIES, *requests.CAPABILITIES, *runs.CAPABILITIES,
       *schedules.CAPABILITIES, *sequences.CAPABILITIES, *status.CAPABILITIES, *exploration.CAPABILITIES, *contract_exploration.CAPABILITIES, *defects.CAPABILITIES, *defect_documents.CAPABILITIES, *defect_dispatch.CAPABILITIES, *records.CAPABILITIES, *observer.CAPABILITIES, *portable.CAPABILITIES, *health_reports.CAPABILITIES, *reports.CAPABILITIES, *features.CAPABILITIES, *agents.CAPABILITIES]
