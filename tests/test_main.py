import pytest


pytestmark = pytest.mark.integration


def test_public_homepage_shows_clear_paths_to_start(client, app):
    app.config['DEMO_MODE_ENABLED'] = True

    response = client.get('/')

    assert response.status_code == 200
    assert b'Explore the sample store' in response.data
    assert b'Create a free account' in response.data
    assert b'Sign in' in response.data
    assert b'Main navigation' not in response.data
    assert b'Student Competition Project' not in response.data


def test_public_homepage_hides_demo_entry_when_demo_is_disabled(client, app):
    app.config['DEMO_MODE_ENABLED'] = False

    response = client.get('/')

    assert response.status_code == 200
    assert b'Explore the sample store' not in response.data
    assert b'Create a free account' in response.data
