import pytest


from app.models.scenario import ScenarioAssumptions
from app.services.simulation_validation import (
    MAX_IMPORT_ROWS,
    MAX_SIMULATION_HORIZON_DAYS,
    MAX_SIMULATION_OVERRIDE_DAYS,
    validate_simulation_assumptions,
    validate_simulation_collection_sizes,
)


pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ('field', 'value'),
    [
        ('horizon_days', 0),
        ('horizon_days', MAX_SIMULATION_HORIZON_DAYS + 1),
        ('horizon_days', '2.5'),
        ('demand_multiplier', -0.1),
        ('demand_multiplier', 101),
        ('demand_multiplier', float('nan')),
        ('price_elasticity', float('inf')),
        ('lead_time_override', -1),
        ('lead_time_override', MAX_SIMULATION_OVERRIDE_DAYS + 1),
        ('demand_mode', 'unknown'),
        ('unknown', 1),
    ],
)
def test_simulation_assumptions_reject_invalid_values(field, value):
    with pytest.raises(ValueError):
        validate_simulation_assumptions({field: value})


def test_simulation_assumptions_accept_boundaries_and_normalize_spikes():
    assumptions = validate_simulation_assumptions({
        'horizon_days': MAX_SIMULATION_HORIZON_DAYS,
        'demand_multiplier': 100,
        'lead_time_override': MAX_SIMULATION_OVERRIDE_DAYS,
        'demand_spike_days': {
            '1': 0,
            str(MAX_SIMULATION_HORIZON_DAYS): 100,
        },
    })

    assert assumptions.horizon_days == MAX_SIMULATION_HORIZON_DAYS
    assert assumptions.demand_spike_days == {
        1: 0.0,
        MAX_SIMULATION_HORIZON_DAYS: 100.0,
    }


def test_simulation_assumptions_reject_invalid_spike_day_and_multiplier():
    with pytest.raises(ValueError, match='Demand spike day'):
        validate_simulation_assumptions({
            'horizon_days': 2,
            'demand_spike_days': {'3': 2},
        })
    with pytest.raises(ValueError, match='Demand spike multiplier'):
        validate_simulation_assumptions({
            'horizon_days': 2,
            'demand_spike_days': {'1': float('nan')},
        })


def test_simulation_collection_limits_are_enforced():
    product = {'product_id': 'P1'}
    supplier = {'supplier_id': 'S1'}
    with pytest.raises(ValueError, match='Products cannot exceed'):
        validate_simulation_collection_sizes(
            [product] * 1001, [supplier], [], []
        )
    with pytest.raises(ValueError, match='product-days'):
        validate_simulation_collection_sizes(
            [product] * 200,
            [supplier],
            [],
            [],
            horizon_days=365,
        )
    with pytest.raises(ValueError, match='At least one product'):
        validate_simulation_collection_sizes([], [], [], [])


def test_api_simulation_rejects_bad_json_and_conflicting_horizons(
    app, client, monkeypatch
):
    from app.routes import api as api_routes

    app.config['DEMO_MODE_ENABLED'] = True
    client.post('/auth/demo')
    monkeypatch.setattr(
        api_routes,
        'get_business_data',
        lambda: pytest.fail('Invalid requests must be rejected before data access.'),
    )

    assert client.post('/api/simulation/run', json=[]).status_code == 400
    response = client.post(
        '/api/simulation/run',
        json={'horizon': 10, 'horizon_days': 20},
    )
    assert response.status_code == 400
    assert 'only one' in response.json['error']


def test_api_comparison_rejects_malformed_and_oversized_requests(
    app, client, monkeypatch
):
    from app.routes import api as api_routes
    from app.services.simulation_validation import MAX_SIMULATION_SCENARIOS_PER_REQUEST

    app.config['DEMO_MODE_ENABLED'] = True
    client.post('/auth/demo')
    monkeypatch.setattr(
        api_routes,
        'get_business_data',
        lambda: pytest.fail('Invalid requests must be rejected before data access.'),
    )

    malformed = client.post(
        '/api/scenarios/compare',
        json={'scenarios': [{'name': 'Broken', 'assumptions': {'horizon_days': 'NaN'}}]},
    )
    oversized = client.post(
        '/api/scenarios/compare',
        json={'scenarios': [{}] * (MAX_SIMULATION_SCENARIOS_PER_REQUEST + 1)},
    )
    assert malformed.status_code == 400
    assert oversized.status_code == 400
    assert 'no more than' in oversized.json['error']


def test_simulation_form_rejects_invalid_horizon_and_unpaired_spike(
    app, client, monkeypatch
):
    from app.routes import simulation as simulation_routes

    app.config['DEMO_MODE_ENABLED'] = True
    client.post('/auth/demo')
    monkeypatch.setattr(
        simulation_routes,
        'get_business_data',
        lambda: pytest.fail('Invalid requests must be rejected before data access.'),
    )

    invalid_horizon = client.post('/simulation/run', data={'horizon': '1e100'})
    assert invalid_horizon.status_code == 400
    unpaired_spike = client.post(
        '/simulation/run',
        data={'horizon': '1', 'spike_day': '1'},
    )
    assert unpaired_spike.status_code == 400
    assert 'both' in unpaired_spike.json['error']


def test_quick_scenario_rejects_invalid_horizon_before_data_access(
    app, client, monkeypatch
):
    from app.routes import simulation as simulation_routes

    app.config['DEMO_MODE_ENABLED'] = True
    client.post('/auth/demo')
    monkeypatch.setattr(
        simulation_routes,
        'get_business_data',
        lambda: pytest.fail('Invalid requests must be rejected before data access.'),
    )

    response = client.get('/simulation/quick/baseline?horizon=366')
    assert response.status_code == 400


def test_oversized_simulation_json_returns_json_413(app, client):
    app.config['DEMO_MODE_ENABLED'] = True
    client.post('/auth/demo')

    response = client.post(
        '/api/simulation/run',
        data='{"payload":"' + ('x' * (16 * 1024 * 1024)) + '"}',
        content_type='application/json',
    )

    assert response.status_code == 413
    assert response.json == {'error': 'Request body exceeds the 16 MB limit.'}


def test_import_row_and_supplier_lead_time_limits_are_enforced():
    from app.services.import_service import ImportService

    service = ImportService('business')
    csv_content = (
        'supplier_id,name\n'
        + ''.join(f'S{i},Supplier {i}\n' for i in range(MAX_IMPORT_ROWS + 1))
    ).encode()
    rows, errors = service.parse_file(csv_content, 'suppliers.csv', 'suppliers')

    assert rows == []
    assert errors and str(MAX_IMPORT_ROWS) in errors[0]

    result = service.validate_and_preview(
        [{
            '_row_num': 2,
            'supplier_id': 'S1',
            'name': 'Supplier',
            'lead_time_days': str(MAX_SIMULATION_OVERRIDE_DAYS + 1),
        }],
        'suppliers',
    )
    assert result.rejected == 1
    assert any(error.field == 'lead_time_days' for error in result.errors)


def test_xlsx_parser_enforces_import_row_limit():
    from io import BytesIO

    from openpyxl import Workbook

    from app.services.import_service import ImportService

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(['supplier_id', 'name'])
    for index in range(MAX_IMPORT_ROWS + 1):
        sheet.append([f'S{index}', f'Supplier {index}'])
    content = BytesIO()
    workbook.save(content)

    rows, errors = ImportService('business').parse_file(
        content.getvalue(),
        'suppliers.xlsx',
        'suppliers',
    )

    assert rows == []
    assert errors and str(MAX_IMPORT_ROWS) in errors[0]


def test_import_validation_rejects_oversized_preparsed_rows():
    from app.services.import_service import ImportService

    result = ImportService('business').validate_and_preview(
        [{}] * (MAX_IMPORT_ROWS + 1),
        'suppliers',
    )

    assert result.accepted == 0
    assert result.rejected == MAX_IMPORT_ROWS + 1
    assert str(MAX_IMPORT_ROWS) in result.errors[0].message


def test_simulation_assumptions_reject_non_object():
    with pytest.raises(ValueError, match='Assumptions must be an object'):
        validate_simulation_assumptions(ScenarioAssumptions())
