"""Usability regressions for the main FlowTwin workflows."""

from io import BytesIO
from pathlib import Path
from copy import deepcopy
from datetime import datetime

import pytest

from app.routes import inventory as inventory_module
from app.routes import dashboard as dashboard_module
from app.routes import reports as reports_module
from app.services.demo_data import DemoDataService


pytestmark = pytest.mark.integration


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


def test_inventory_export_control_downloads_real_inventory(client):
    client.post('/auth/demo')

    page = client.get('/inventory/')
    export = client.get('/reports/export/inventory')

    assert page.status_code == 200
    assert b'/reports/export/inventory' in page.data
    assert b'/import/template/products' not in page.data
    assert export.status_code == 200
    assert b'FlowTwin Inventory Export' in export.data
    assert b'Product ID' in export.data


def test_inventory_table_exposes_mobile_scroll_and_product_details(client):
    client.post('/auth/demo')

    response = client.get('/inventory/')

    assert response.status_code == 200
    assert b'id="inventoryMobileHint"' in response.data
    assert b'tabindex="0"' in response.data
    assert b'aria-describedby="inventoryMobileHint"' in response.data
    assert b'class="numeric inventory-mobile-secondary"' in response.data
    assert b'class="inventory-product-link"' in response.data


def test_demo_dashboard_does_not_show_unsaved_placeholder_scenarios(client):
    client.post('/auth/demo')

    response = client.get('/dashboard/')

    assert response.status_code == 200
    assert b'No scenarios have been saved yet' in response.data
    assert b'Demand +20% Scenario' not in response.data
    assert b'Sample Data' in response.data
    assert b'Your Business Data' not in response.data


def test_empty_business_data_has_import_guidance_in_dashboard_and_reports(
    client, monkeypatch
):
    client.post('/auth/demo')
    data = deepcopy(DemoDataService.get_all_demo_data())
    data['products'] = []
    data['suppliers'] = []
    data['sales_records'] = []
    data['purchase_orders'] = []
    monkeypatch.setattr(dashboard_module, 'get_business_data', lambda: data)
    monkeypatch.setattr(reports_module, 'get_business_data', lambda: data)

    dashboard = client.get('/dashboard/')
    report = client.get('/reports/')
    printable_report = client.get('/reports/print')
    comparison_export = client.get('/reports/export/comparison')

    assert dashboard.status_code == 200
    assert b'Start with your inventory' in dashboard.data
    assert b'Import products' in dashboard.data
    assert b'id="dailySalesChart"' not in dashboard.data
    assert b'id="inventoryChart"' not in dashboard.data
    assert report.status_code == 200
    assert b'No product data to report yet' in report.data
    assert b'id="reportSalesChart"' not in report.data
    assert printable_report.status_code == 200
    assert b'No product data to report yet' in printable_report.data
    assert b'id="printSalesChart"' not in printable_report.data
    assert comparison_export.status_code == 302


def test_print_report_identifies_demo_dataset(client):
    client.post('/auth/demo')

    response = client.get('/reports/print')

    assert response.status_code == 200
    assert b'Sample demo dataset' in response.data
    assert b'Demo Dataset (Indian Grocery Store)' not in response.data


def test_below_reorder_filter_and_malformed_pagination_are_handled(client, monkeypatch):
    client.post('/auth/demo')
    data = deepcopy(DemoDataService.get_all_demo_data())
    first, second = data['products'][:2]
    first['current_stock'] = 0
    first['reorder_point'] = 1
    second['current_stock'] = 100
    second['reorder_point'] = 2
    monkeypatch.setattr(inventory_module, 'get_business_data', lambda: data)

    response = client.get('/inventory/?below_reorder=1&page=not-a-number')

    assert response.status_code == 200
    assert first['product_id'].encode() in response.data
    assert second['product_id'].encode() not in response.data
    assert b'name="below_reorder" value="1" checked' in response.data


def test_product_sales_history_shows_historical_unit_price(client, monkeypatch):
    client.post('/auth/demo')
    data = deepcopy(DemoDataService.get_all_demo_data())
    product = data['products'][0]
    product['selling_price'] = 99.99
    data['sales_records'] = [{
        'date': datetime.now(),
        'product_id': product['product_id'],
        'units_sold': 2,
        'unit_price': 12.34,
        'revenue': 24.68,
    }]
    monkeypatch.setattr(inventory_module, 'get_business_data', lambda: data)

    response = client.get(f"/inventory/product/{product['product_id']}")

    assert response.status_code == 200
    assert b'12.34' in response.data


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
    assert b'No saved scenario results yet' in response.data
    assert b'Metrics Comparison' not in response.data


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
