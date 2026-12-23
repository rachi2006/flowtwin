"""Tests for the FlowTwin AI business advisor."""

import json
from unittest.mock import MagicMock, patch

from openai import APIError

from app.services.ai_advisor import generate_openai_response


def _advisor_response():
    return {
        'situation': 'Current baseline summary.',
        'supporting_metrics': {'fulfillment_rate': 0.9},
        'comparison': 'No alternative scenario has been simulated.',
        'recommendation': 'Test a safety stock scenario.',
        'tradeoffs_risks': 'More inventory ties up cash.',
        'assumptions': 'Based on the supplied baseline.',
        'next_action': 'Run a comparison scenario.',
    }


def test_openai_advisor_uses_simulation_context_and_returns_structured_advice():
    result = {
        'simulation_horizon': 30,
        'total_revenue': 12000,
        'gross_profit': 3000,
        'demand_fulfillment_rate': 0.9,
        'unmet_demand_units': 12,
        'stockout_days': 4,
        'peak_funding_requirement': 7000,
        'ending_inventory_value': 5000,
        'product_results': {
            'P1': {'name': 'Rice', 'total_unmet': 12, 'stockout_days': 4},
            'P2': {'name': 'Tea', 'total_unmet': 0, 'stockout_days': 0},
        },
        'private_or_unrelated_data': 'must not be sent',
    }
    completion = MagicMock()
    completion.choices[0].message.content = json.dumps(_advisor_response())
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
    openai.assert_called_once_with(api_key='test-key', timeout=30.0)
    request = client.chat.completions.create.call_args.kwargs
    assert request['model'] == 'test-model'
    assert request['response_format'] == {'type': 'json_object'}
    sent_context = json.loads(request['messages'][1]['content'])
    assert sent_context['question'] == 'Which products are at risk?'
    assert sent_context['simulation_context']['top_at_risk_products'] == [
        {'name': 'Rice', 'unmet_demand': 12, 'stockout_days': 4},
    ]
    assert 'private_or_unrelated_data' not in request['messages'][1]['content']


def test_advisor_openai_provider_requires_api_key(client, app):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = None

    response = client.post('/advisor/ask', json={'question': 'How are sales?'})

    assert response.status_code == 503
    assert b'OPENAI_API_KEY is not configured' in response.data


def test_rule_based_price_advice_labels_elasticity_as_an_assumption():
    from app.routes.advisor import generate_rule_based_response

    response = generate_rule_based_response('How should I price products?', {}, {})

    assert 'not measured customer behavior' in response['assumptions']
    assert '(new price / base price)^-0.5' in response['assumptions']
    assert '4.7%' in response['assumptions']


def test_advisor_openai_provider_uses_configured_model(client, app):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = 'test-key'
    app.config['AI_ADVISOR_MODEL'] = 'test-model'
    expected = _advisor_response()

    with patch('app.routes.advisor.generate_openai_response', return_value=expected) as generate:
        response = client.post('/advisor/ask', json={'question': 'How are sales?'})

    assert response.status_code == 200
    assert response.json['provider'] == 'openai'
    assert response.json['response'] == expected
    assert generate.call_args.kwargs['api_key'] == 'test-key'
    assert generate.call_args.kwargs['model'] == 'test-model'


def test_advisor_reports_openai_failures_without_falling_back(client, app):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'openai'
    app.config['OPENAI_API_KEY'] = 'test-key'
    error = APIError(
        'provider unavailable',
        request=MagicMock(),
        body=None,
    )

    with patch('app.routes.advisor.generate_openai_response', side_effect=error):
        response = client.post('/advisor/ask', json={'question': 'How are sales?'})

    assert response.status_code == 502
    assert response.json['error'] == 'The AI advisor could not generate a response. Please try again.'


def test_advisor_rejects_non_text_question(client, app):
    client.post('/auth/demo')
    app.config['AI_ADVISOR_PROVIDER'] = 'rule-based'

    response = client.post('/advisor/ask', json={'question': ['not', 'text']})

    assert response.status_code == 400
    assert b'Question must be text' in response.data
