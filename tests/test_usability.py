"""Usability regressions for the main FlowTwin workflows."""

from io import BytesIO
from pathlib import Path


def test_main_workspace_pages_share_accessible_navigation(client):
    client.post('/auth/demo')
    pages = (
        '/dashboard/',
        '/inventory/',
        '/import/',
        '/simulation/',
        '/scenarios/',
        '/advisor/',
        '/reports/',
    )

    for path in pages:
        response = client.get(path)

        assert response.status_code == 200, path
        assert b'Skip to main content' in response.data
        assert b'aria-current="page"' in response.data


def test_import_page_explains_demo_preview_only_and_no_save(client):
    client.post('/auth/demo')

    response = client.get('/import/')

    assert response.status_code == 200
    assert b'Demo mode is preview-only' in response.data
    assert b'id="chooseFileBtn"' in response.data
    assert b'id="confirmImportBtn"' not in response.data


def test_demo_user_cannot_confirm_import(client):
    client.post('/auth/demo')

    response = client.post('/import/confirm')

    assert response.status_code == 403
    assert response.json['error'] == 'An authorized business account is required.'


def test_scenario_comparison_selection_has_a_real_show_and_reset_flow(client):
    client.post('/auth/demo')

    response = client.get('/scenarios/')

    assert response.status_code == 200
    assert b'Show all scenarios' in response.data
    assert b'comparisonStatus' in response.data
    assert b'requires API implementation' not in response.data
    assert b'alert(' not in response.data


def test_sample_csv_files_pass_the_real_import_preview(client):
    client.post('/auth/demo')
    sample_dir = Path(__file__).parent.parent / 'sample_imports'

    for entity_type in ('suppliers', 'products', 'sales', 'purchase_orders'):
        filename = sample_dir / f'{entity_type}.csv'
        with filename.open('rb') as sample_file:
            response = client.post(
                '/import/preview',
                data={
                    'entity_type': entity_type,
                    'file': (BytesIO(sample_file.read()), filename.name),
                },
                content_type='multipart/form-data',
            )

        assert response.status_code == 200, entity_type
        assert response.json['accepted'] == 2, entity_type
        assert response.json['rejected'] == 0, entity_type
