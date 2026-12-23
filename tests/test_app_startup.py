"""Application startup smoke tests using the isolated testing configuration."""

import pytest


pytestmark = pytest.mark.integration


def test_health_endpoint_works_without_external_services(client):
    response = client.get('/health')

    assert response.status_code == 200
    assert response.get_json() == {'status': 'ok', 'service': 'FlowTwin'}
