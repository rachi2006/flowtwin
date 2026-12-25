from datetime import datetime, timedelta

import pytest

from app.services.demand_forecast import (
    daily_demand_series,
    evaluate_forecast,
    forecast_next_day,
)


pytestmark = pytest.mark.integration


def _sales(values, start=datetime(2025, 1, 1)):
    return [
        {
            'product_id': 'P1',
            'date': start + timedelta(days=offset),
            'units_sold': units,
        }
        for offset, units in enumerate(values)
        if units is not None
    ]


def test_daily_series_fills_missing_calendar_days_and_aggregates_duplicates():
    records = [
        {'product_id': 'P1', 'date': '2025-01-01', 'units_sold': 2},
        {'product_id': 'P1', 'date': '2025-01-03', 'units_sold': 0},
        {'product_id': 'P1', 'date': '2025-01-03', 'units_sold': 1},
        {'product_id': 'OTHER', 'date': 'not-a-date', 'units_sold': 99},
    ]

    assert daily_demand_series(records, 'P1') == [
        (datetime(2025, 1, 1).date(), 2.0),
        (datetime(2025, 1, 2).date(), 0.0),
        (datetime(2025, 1, 3).date(), 1.0),
    ]


def test_moving_average_forecast_uses_last_complete_calendar_window():
    records = _sales([2, None, 0, 6])

    forecast = forecast_next_day(records, 'P1', window_days=3)

    assert forecast == {
        'product_id': 'P1',
        'method': 'trailing_moving_average',
        'window_days': 3,
        'history_days': 4,
        'status': 'ok',
        'forecast': 2.0,
        'as_of_date': '2025-01-04',
        'forecast_date': '2025-01-05',
    }


def test_chronological_holdout_metrics_match_hand_calculation():
    records = _sales([2, 4, None, 6, 8])

    evaluation = evaluate_forecast(
        records,
        'P1',
        window_days=2,
        test_days=2,
    )

    assert evaluation['status'] == 'evaluated'
    assert evaluation['holdout_start'] == '2025-01-04'
    assert evaluation['holdout_end'] == '2025-01-05'
    assert evaluation['evaluated_days'] == 2
    assert evaluation['moving_average']['mae'] == pytest.approx(4.5)
    assert evaluation['moving_average']['wape'] == pytest.approx(9 / 14 * 100)
    assert evaluation['naive_last_day']['mae'] == pytest.approx(4.0)
    assert evaluation['naive_last_day']['wape'] == pytest.approx(8 / 14 * 100)


def test_new_product_and_insufficient_history_do_not_create_forecasts():
    assert forecast_next_day([], 'NEW', window_days=3)['status'] == 'insufficient_history'
    assert forecast_next_day(_sales([3, 4]), 'P1', window_days=3)['forecast'] is None

    evaluation = evaluate_forecast(_sales([3, 4, 5]), 'P1', window_days=2, test_days=2)
    assert evaluation['status'] == 'insufficient_history'
    assert evaluation['evaluated_days'] == 0


def test_forecast_and_holdout_history_boundaries_are_explicit_and_repeatable():
    seven_days = _sales([2, 4, 3, 5, 4, 6, 5])
    forecast = forecast_next_day(seven_days, 'P1')
    evaluation = evaluate_forecast(seven_days, 'P1')

    assert forecast['status'] == 'ok'
    assert forecast['forecast'] == pytest.approx(29 / 7)
    assert evaluation['status'] == 'insufficient_history'
    assert evaluation['evaluated_days'] == 0
    assert forecast_next_day(seven_days, 'P1') == forecast
    assert evaluate_forecast(seven_days, 'P1') == evaluation

    fourteen_days = _sales([2, 4, 3, 5, 4, 6, 5] * 2)
    complete_evaluation = evaluate_forecast(fourteen_days, 'P1')
    assert complete_evaluation['status'] == 'evaluated'
    assert complete_evaluation['evaluated_days'] == 7
    assert complete_evaluation['holdout_start'] == '2025-01-08'


def test_zero_actuals_have_valid_mae_but_undefined_wape():
    evaluation = evaluate_forecast(_sales([0, 0, 0, 0]), 'P1', window_days=2, test_days=2)

    assert evaluation['status'] == 'evaluated'
    assert evaluation['moving_average'] == {'mae': 0.0, 'wape': None}
    assert evaluation['naive_last_day'] == {'mae': 0.0, 'wape': None}


def test_unusual_spike_is_kept_in_the_forecast_window():
    forecast = forecast_next_day(_sales([2, 2, 100]), 'P1', window_days=3)

    assert forecast['forecast'] == pytest.approx(104 / 3)


@pytest.mark.parametrize('units', [-1, float('inf'), float('nan')])
def test_invalid_sales_values_are_rejected(units):
    with pytest.raises(ValueError, match='finite non-negative'):
        forecast_next_day(_sales([units]), 'P1', window_days=1)


def test_simulation_route_uses_opt_in_forecast_and_reports_holdout(app, client, monkeypatch):
    from app.routes import simulation as simulation_routes

    app.config['DEMO_MODE_ENABLED'] = True
    product = {
        'product_id': 'P1',
        'name': 'Forecast product',
        'category': 'Test',
        'supplier_id': 'S1',
        'unit_purchase_cost': 1,
        'selling_price': 2,
        'current_stock': 100,
        'reorder_point': 0,
        'safety_stock': 0,
        'avg_daily_demand': 1,
        'unit_of_measure': 'units',
    }
    data = {
        'products': [product],
        'suppliers': [{'supplier_id': 'S1', 'lead_time_days': 1}],
        'purchase_orders': [],
        'sales_records': _sales([10] * 14),
    }
    monkeypatch.setattr(simulation_routes, 'get_business_data', lambda: data)
    client.post('/auth/demo')

    page = client.get('/simulation/')
    assert page.status_code == 200
    assert b'not a probability forecast' in page.data
    assert b'not evidence that it is reliable' in page.data
    assert b'Stockout product-days' in page.data
    assert b'Peak funding shortfall' in page.data

    response = client.post(
        '/simulation/run',
        data={
            'horizon': '1',
            'demand_method': 'moving_average',
            'demand_mode': 'elastic',
            'selling_price_multiplier': '2',
            'price_elasticity': '-1',
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload['result']['total_demand'] == 5
    assert payload['demand_forecast']['products'][0]['applied'] is True
    assert payload['demand_forecast']['products'][0]['forecast'] == 10
    assert payload['demand_forecast']['products'][0]['evaluation']['moving_average']['mae'] == 0
    daily = payload['result']['daily_results']
    assert sum(day['total_demand'] for day in daily) == payload['result']['total_demand']
    assert sum(day['total_unmet'] for day in daily) == payload['result']['unmet_demand_units']
    assert sum(day['total_revenue'] for day in daily) == pytest.approx(
        payload['result']['total_revenue']
    )
    assert sum(
        product_result['total_revenue']
        for product_result in payload['result']['product_results'].values()
    ) == pytest.approx(payload['result']['total_revenue'])

    repeated = client.post(
        '/simulation/run',
        data={
            'horizon': '1',
            'demand_method': 'moving_average',
            'demand_mode': 'elastic',
            'selling_price_multiplier': '2',
            'price_elasticity': '-1',
        },
    ).get_json()
    assert repeated['demand_forecast'] == payload['demand_forecast']
    for metric in ('total_demand', 'total_sold', 'total_revenue', 'gross_profit', 'unmet_demand_units'):
        assert repeated['result'][metric] == payload['result'][metric]


def test_simulation_route_rejects_zero_prices_in_elastic_mode(app, client, monkeypatch):
    from app.routes import simulation as simulation_routes

    app.config['DEMO_MODE_ENABLED'] = True
    data = {
        'products': [{
            'product_id': 'FREE',
            'name': 'Free product',
            'category': 'Test',
            'supplier_id': 'S1',
            'unit_purchase_cost': 1,
            'selling_price': 0,
            'current_stock': 10,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 1,
            'unit_of_measure': 'units',
        }],
        'suppliers': [{'supplier_id': 'S1', 'lead_time_days': 1}],
        'purchase_orders': [],
        'sales_records': [],
    }
    monkeypatch.setattr(simulation_routes, 'get_business_data', lambda: data)
    client.post('/auth/demo')

    response = client.post(
        '/simulation/run',
        data={'horizon': '1', 'demand_mode': 'elastic'},
    )

    assert response.status_code == 400
    assert 'positive base and adjusted selling prices' in response.get_json()['error']


def test_api_simulation_returns_validation_error_for_invalid_elastic_price(
    app, client, monkeypatch
):
    from app.routes import api as api_routes

    app.config['DEMO_MODE_ENABLED'] = True
    data = {
        'products': [{
            'product_id': 'FREE',
            'name': 'Free product',
            'category': 'Test',
            'supplier_id': 'S1',
            'unit_purchase_cost': 1,
            'selling_price': 0,
            'current_stock': 10,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 1,
            'unit_of_measure': 'units',
        }],
        'suppliers': [{'supplier_id': 'S1', 'lead_time_days': 1}],
        'purchase_orders': [],
        'sales_records': [],
    }
    monkeypatch.setattr(api_routes, 'get_business_data', lambda: data)
    client.post('/auth/demo')

    response = client.post('/api/simulation/run', json={'demand_mode': 'elastic'})

    assert response.status_code == 400
    assert 'positive base and adjusted selling prices' in response.get_json()['error']


def test_simulation_route_falls_back_to_configured_demand_for_new_products(
    app, client, monkeypatch
):
    from app.routes import simulation as simulation_routes

    app.config['DEMO_MODE_ENABLED'] = True
    data = {
        'products': [{
            'product_id': 'NEW',
            'name': 'New product',
            'category': 'Test',
            'supplier_id': 'S1',
            'unit_purchase_cost': 1,
            'selling_price': 2,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 4,
            'unit_of_measure': 'units',
        }],
        'suppliers': [{'supplier_id': 'S1', 'lead_time_days': 1}],
        'purchase_orders': [],
        'sales_records': [],
    }
    monkeypatch.setattr(simulation_routes, 'get_business_data', lambda: data)
    client.post('/auth/demo')

    response = client.post(
        '/simulation/run',
        data={'horizon': '1', 'demand_method': 'moving_average'},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload['result']['total_demand'] == 4
    assert payload['demand_forecast']['products'][0]['applied'] is False
    assert payload['demand_forecast']['products'][0]['fallback_demand'] == 4


def test_simulation_route_keeps_configured_demand_as_the_default(app, client, monkeypatch):
    from app.routes import simulation as simulation_routes

    app.config['DEMO_MODE_ENABLED'] = True
    data = {
        'products': [{
            'product_id': 'P1',
            'name': 'Configured demand product',
            'category': 'Test',
            'supplier_id': 'S1',
            'unit_purchase_cost': 1,
            'selling_price': 2,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 3,
            'unit_of_measure': 'units',
        }],
        'suppliers': [{'supplier_id': 'S1', 'lead_time_days': 1}],
        'purchase_orders': [],
        'sales_records': _sales([10] * 14),
    }
    monkeypatch.setattr(simulation_routes, 'get_business_data', lambda: data)
    client.post('/auth/demo')

    response = client.post('/simulation/run', data={'horizon': '1'})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload['result']['total_demand'] == 3
    assert payload['demand_forecast'] is None
