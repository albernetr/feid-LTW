"""P12 / Q-022: per-service authorization; a project can only restrict the installation policy."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.modules.governance.domain.connectivity import (  # noqa: E402
    Connector, ConnectorKind, ConnectivityPolicy, DataPolicy, PolicyScope, effective_access)

FOUNDRY = Connector(id='foundry', kind=ConnectorKind.MODEL, provider='azure_foundry', name='Foundry', is_local=False)
AZURE_SQL = Connector(id='sql', kind=ConnectorKind.STORAGE, provider='azure_sql', name='Azure SQL', is_local=False)
OLLAMA = Connector(id='ollama', kind=ConnectorKind.MODEL, provider='ollama', name='Ollama', is_local=True)


def install(connector, allowed, data=('requirements', 'test_specifications')):
    return ConnectivityPolicy(connector.id, PolicyScope.INSTALLATION, allowed, DataPolicy(frozenset(data)))


def project(connector, allowed, pid='p1', data=('requirements',)):
    return ConnectivityPolicy(connector.id, PolicyScope.PROJECT, allowed, DataPolicy(frozenset(data)), project_id=pid)


def test_each_service_is_authorized_separately():
    # The owner's real case: Foundry allowed, Azure SQL not.
    policies = [install(FOUNDRY, True), install(AZURE_SQL, False)]
    assert effective_access(FOUNDRY, policies).allowed
    assert not effective_access(AZURE_SQL, policies).allowed


def test_external_services_are_denied_without_an_installation_policy():
    assert not effective_access(FOUNDRY, []).allowed


def test_local_connectors_need_no_authorization():
    assert effective_access(OLLAMA, []).allowed


def test_a_project_can_restrict_but_never_widen():
    assert not effective_access(FOUNDRY, [install(FOUNDRY, True), project(FOUNDRY, False)], 'p1').allowed
    assert not effective_access(FOUNDRY, [install(FOUNDRY, False), project(FOUNDRY, True)], 'p1').allowed
    narrowed = effective_access(FOUNDRY, [install(FOUNDRY, True), project(FOUNDRY, True)], 'p1')
    assert narrowed.allowed and narrowed.data_policy.allowed_data == {'requirements'}


def test_a_project_policy_only_applies_to_its_project():
    policies = [install(FOUNDRY, True), project(FOUNDRY, False, pid='other')]
    assert effective_access(FOUNDRY, policies, 'p1').allowed


def test_policy_scope_and_project_must_match():
    with pytest.raises(ValueError):
        ConnectivityPolicy('x', PolicyScope.PROJECT, True)
    with pytest.raises(ValueError):
        ConnectivityPolicy('x', PolicyScope.INSTALLATION, True, project_id='p1')
