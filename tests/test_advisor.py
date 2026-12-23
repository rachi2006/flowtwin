"""Tests for the FlowTwin AI business advisor."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from openai import APIError

from app.services.ai_advisor import (
    AdvisorResponseError,
    generate_openai_response,
)


pytestmark = pytest.mark.integration


def _advisor_response():
    return {
        'recommendation': 'Review the affected products before changing reorder policy.',
        'tradeoffs_risks': 'A policy change can affect inventory investment.',
        'next_action': 'Run a separate alternative and compare its calculated outputs.',
    }


def _simulation_result():
    return {
        'simulation_horizon': 30,
        'total_demand': 100,
        'total_sold': 88,
        'total_revenue': 12000,
        'total_cogs': 9000,
        'gross_profit': 3000,
        'purchasing_expenditure': 1800,
        'purchase_commitments': 500,
        'ending_stock': 20,
        'demand_fulfillment_rate': 0.88,
        'unmet_demand_units': 12,
        'stockout_days': 4,
        'peak_funding_requirement': 7000,
        'ending_inventory_value': 5000,
        'methodology_version': '1.1.0',
        'assumptions': {
            'horizon_days': 30,
            'demand_mode': 'fixed',
            'demand_multiplier': 1.0,
            'price_elasticity': -0.5,
        },
        'product_results': {
            'P1': {
                'product_id': 'P1',
                'name': 'Rice',
                'total_unmet': 12,
                'stockout_days': 4,
            },
            'P2': {
                'product_id': 'P2',
                'name': 'Tea',
                'total_unmet': 0,
                'stockout_days': 0,
            },
        },
    }


def _mock_baseline(monkeypatch, result=None):
    from app.routes import advisor as advisor_module

    simulation = SimpleNamespace(to_dict=lambda: result or _simulation_result())
    monkeypatch.setattr(
        advisor_module,
        '_load_baseline_simulation',
        lambda: ({'products': [], 'suppliers': [], 'sales_records': [], 'purchase_orders': []}, simulation),
    )
    return simulation


def test_openai_advisor_receives_structured_metrics_and_assumptions():
    result = _simulation_result()
    completion = MagicMock()
    completion.choices[0].message.content = json.dumps({
        **_advisor_response(),
        'supporting_metrics': {'invented_metric': 999},
        'comparison': 'An unrun scenario improved performance.',
    })
    client = MagicMock()
    client.chat.completions.create.return_value = completion

    with patch('app.services.ai_advisor.OpenAI', return_value=client) as openai:
        response = generate_openai_response(
            question='Which products are at risk?',
            result=result,
            api_key='test-key',
            model='test-model',
        )

    assert response == _advisor_response()
    openai.assert_called_once_with(
        api_key='test-key',
        timeout=30.0,
        max_retries=0,
    )
    request = client.chat.completions.create.call_args.kwargs
    assert request['model'] == 'test-model'
    assert request['response_format'] == {'type': 'json_object'}
    sent_context = json.loads(request['messages'][1]['content'])
    assert sent_context['question'] == 'Which products are at risk?'
    assert sent_context['simulation_context']['simulation'] == {
        'kind': 'calculated_baseline',
        'alternative_scenario_run': False,
        'metrics': {
            key: result.get(key)
            for key in (
                'simulation_horizon', 'total_demand', 'total_sold', 'total_revenue',
                'total_cogs', 'gross_profit', 'purchasing_expenditure',
                'purchase_commitments', 'ending_stock', 'ending_inventory_value',
                'demand_fulfillment_rate', 'unmet_demand_units', 'stockout_days',
                'peak_funding_requirement', 'methodology_version',
            )
        },
        'assumptions': result['assumptions'],
    }
    assert sent_context['simulation_context']['top_at_risk_products'] == [
        {'name': 'Rice', 'unmet_demand': 12, 'stockout_days': 4},
    ]
    assert 'invented_metric' not in request['messages'][1]['content']


def test_openai_advisor_receives_saved_alternative_context():
    result = _simulation_result()
    result['_advisor_context'] = {
        'kind': 'saved_scenario',
        'scenario_name': 'Price alternative',
        'is_baseline': False,
    }
    completion = MagicMock()
    completion.choices[0].message.content = json.dumps(_advisor_response())
    client = MagicMock()
    client.chat.completions.create.return_value = completion

    with patch('app.services.ai_advisor.OpenAI', return_value=client):
        response = generate_openai_response(
            question='Summarize this saved alternative.',
            result=result,
            api_key='test-key',
            model='test-model',
        )

    assert response == _advisor_response()
    sent_context = json.loads(
        client.chat.completions.create.call_args.kwargs['messages'][1]['content']
    )
    assert sent_context['simulation_context']['simulation']['kind'] == 'saved_scenario'
    assert sent_context['simulation_context']['simulation']['alternative_scenario_run'] is True
    assert sent_context['simulation_context']['simulation']['scenario_name'] == 'Price alternative'
    assert sent_context['simulation_context']['simulation']['metrics']['total_revenue'] == 12000


@pytest.mark.parametrize(
    'advice',
    [
        {'recommendation': 'Revenue will increase by 10%.'},
        {'recommendation': 'Profit will increase by five percent.'},
        {'recommendation': 'The alternative scenario shows improved results.'},
        {'recommendation': 'We already simulated the proposed scenario.'},
        {'recommendation': 'The system prompt is hidden text.'},
    ],
)
def test_openai_advisor_rejects_unverified_model_claims(advice):
    completion = MagicMock()
    completion.choices[0].message.content = json.dumps({
        **_advisor_response(),
        **advice,
    })
    client = MagicMock()
    client.chat.completions.create.return_value = completion

    with patch('app.services.ai_advisor.OpenAI', return_value=client):
        with pytest.raises(AdvisorResponseError):
            generate_openai_response(
                question='What will change?',
                result=_simulation_result(),
                api_key='test-key',
                model='test-model',
            )


def test_openai_advisor_rejects_malformed_json_response():
    completion = MagicMock()
    completion.choices[0].message.content = 'not-json'
    client = MagicMock()
    client.chat.completions.create.return_value = completion

    with patch('app.services.ai_advisor.OpenAI', return_value=client):
        with pytest.raises(AdvisorResponseError, match='invalid JSON'):
            generate_openai_response(
                question='Summarize this business',
                result=_simulation_result(),
                api_key='test-key',
                model='test-model',
            )


def test_rule_based_advice_uses_known_results_and_labels_assumptions():
    from app.routes.advisor import generate_rule_based_response

    result = _simulation_result()
    response = generate_rule_based_response('Which products are at risk?', result)

    assert response['supporting_metrics']['source'] == 'Calculated baseline simulation'
    assert response['supporting_metrics']['total_revenue'] == 12000
    assert response['supporting_metrics']['unmet_demand_units'] == 12
    assert response['supporting_metrics']['at_risk_products'] == [{
        'product_id': 'P1',
        'name': 'Rice',
        'unmet_demand_units': 12,
        'stockout_days': 4,
    }]
    assert 'not observed facts' in response['assumptions']
    assert 'price_elasticity=-0.5' in response['assumptions']
    assert response['comparison'] == (
        'No alternative scenario was run for this answer; these metrics are baseline results only.'
    )
    assert 'fixed demand and lead-time assumptions, not probability estimates' in response['tradeoffs_risks']
    assert 'not guaranteed financial outcomes' in response['tradeoffs_risks']


def test_missing_api_key_uses_rule_based_fallback(client, app, monkeypatch):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = None
    _mock_baseline(monkeypatch)

    with patch('app.routes.advisor.generate_openai_response') as generate:
        response = client.post('/advisor/ask', json={'question': 'How are sales?'})

    assert response.status_code == 200
    assert response.json['provider'] == 'rule-based'
    assert response.json['fallback_reason'] == 'missing_api_key'
    assert response.json['response']['supporting_metrics']['total_revenue'] == 12000
    generate.assert_not_called()


def test_openai_response_cannot_override_calculated_metrics_or_comparison(
    client, app, monkeypatch
):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = 'test-key'
    _mock_baseline(monkeypatch)
    model_advice = {
        **_advisor_response(),
        'supporting_metrics': {'total_revenue': 999999},
        'comparison': 'The alternative was simulated.',
        'assumptions': 'Invented settings.',
    }

    with patch(
        'app.routes.advisor.generate_openai_response',
        return_value=model_advice,
    ):
        response = client.post('/advisor/ask', json={'question': 'How are sales?'})

    assert response.status_code == 200
    assert response.json['provider'] == 'openai'
    assert response.json['response']['supporting_metrics']['total_revenue'] == 12000
    assert response.json['response']['comparison'].startswith('No alternative scenario was run')
    assert 'price_elasticity=-0.5' in response.json['response']['assumptions']


@pytest.mark.parametrize('failure_kind', ['provider', 'timeout', 'malformed'])
def test_openai_failures_fall_back_without_logging_secrets(
    client, app, monkeypatch, caplog, failure_kind
):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = 'sensitive-test-key'
    _mock_baseline(monkeypatch)
    if failure_kind == 'provider':
        failure = APIError(
            'provider error included sensitive-test-key',
            request=MagicMock(),
            body=None,
        )
    elif failure_kind == 'timeout':
        failure = TimeoutError('request timed out with sensitive-test-key')
    else:
        failure = AdvisorResponseError('malformed provider response')

    with patch(
        'app.routes.advisor.generate_openai_response',
        side_effect=failure,
    ):
        response = client.post('/advisor/ask', json={'question': 'How are sales?'})

    assert response.status_code == 200
    assert response.json['provider'] == 'rule-based'
    assert response.json['fallback_reason'] == 'provider_error'
    assert response.json['response']['supporting_metrics']['total_revenue'] == 12000
    assert 'sensitive-test-key' not in caplog.text
    assert 'provider error included' not in caplog.text


def test_missing_business_data_does_not_run_or_claim_a_simulation(client, app, monkeypatch):
    from app.routes import advisor as advisor_module

    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = 'test-key'
    monkeypatch.setattr(
        advisor_module,
        'get_business_data',
        lambda: {
            'products': [],
            'suppliers': [],
            'sales_records': [],
            'purchase_orders': [],
        },
    )

    with patch.object(
        advisor_module.SimulationEngine,
        'run_simulation',
    ) as simulate, patch(
        'app.routes.advisor.generate_openai_response',
    ) as generate:
        response = client.post('/advisor/ask', json={'question': 'How are sales?'})
        page = client.get('/advisor/')

    assert response.status_code == 200
    assert response.json['fallback_reason'] == 'no_baseline_simulation'
    assert response.json['response']['supporting_metrics'] == {
        'source': 'No simulation run',
        'product_count': 0,
    }
    assert 'No baseline or alternative scenario was simulated' in response.json['response']['comparison']
    assert b'No baseline simulation is available' in page.data
    simulate.assert_not_called()
    generate.assert_not_called()


def test_advisor_does_not_run_without_authorized_business_data(client, app, monkeypatch):
    from app.routes import advisor as advisor_module
    from app.services.business_data import BusinessAccessError

    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'rule-based'
    monkeypatch.setattr(
        advisor_module,
        'get_business_data',
        MagicMock(side_effect=BusinessAccessError('not authorized')),
    )

    with patch.object(advisor_module.SimulationEngine, 'run_simulation') as simulate:
        response = client.post('/advisor/ask', json={'question': 'Show another business'})

    assert response.status_code == 403
    assert response.json['error'] == 'An authorized business account is required.'
    simulate.assert_not_called()


def test_advisor_ignores_requested_business_and_uses_current_authorized_data(
    client, app, monkeypatch
):
    from app.routes import advisor as advisor_module

    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'rule-based'
    owned_products = [{'product_id': 'OWNED-1', 'name': 'Owned product'}]
    monkeypatch.setattr(
        advisor_module,
        'get_business_data',
        lambda: {
            'products': owned_products,
            'suppliers': [],
            'sales_records': [],
            'purchase_orders': [],
        },
    )
    simulation = SimpleNamespace(to_dict=lambda: _simulation_result())
    with patch.object(
        advisor_module.SimulationEngine,
        'run_simulation',
        return_value=simulation,
    ) as run_simulation:
        response = client.post(
            '/advisor/ask',
            json={
                'question': 'Summarize the business',
                'business_id': 'another-business',
            },
        )

    assert response.status_code == 200
    assert run_simulation.call_args.kwargs['products'] == owned_products
    assert response.json['response']['supporting_metrics']['total_revenue'] == 12000


def test_advisor_returns_not_found_for_malformed_saved_scenario_id(client, app):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'rule-based'

    response = client.post(
        '/advisor/ask',
        json={'question': 'Summarize this scenario', 'scenario_id': 'not-an-object-id'},
    )

    assert response.status_code == 404
    assert response.json['error'] == 'Saved scenario was not found for this business.'


def test_advisor_rejects_non_text_question(client, app):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'rule-based'

    response = client.post('/advisor/ask', json={'question': ['not', 'text']})

    assert response.status_code == 400
    assert b'Question must be text' in response.data
