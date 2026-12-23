import pytest


pytestmark = pytest.mark.integration


def test_reports_page_renders_inventory_summary(client):
    with client.session_transaction() as session:
        session['_user_id'] = 'demo-user'
        session['_fresh'] = True

    response = client.get('/reports/')

    assert response.status_code == 200
    assert b'Report Preview' in response.data
    assert b'Total Products' in response.data
    assert b'Total Units' in response.data
    assert b'Inventory Value' in response.data
