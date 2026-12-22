"""OpenAI-backed responses for the FlowTwin business advisor."""

import json

from openai import OpenAI


class AdvisorResponseError(ValueError):
    """Raised when the model response does not match the advisor contract."""


def generate_openai_response(question: str, result: dict, api_key: str, model: str) -> dict:
    """Ask OpenAI for advice grounded in a compact simulation summary."""
    product_results = result.get('product_results', {})
    at_risk_products = [
        {
            'name': product.get('name', product_id),
            'unmet_demand': product.get('total_unmet', 0),
            'stockout_days': product.get('stockout_days', 0),
        }
        for product_id, product in product_results.items()
        if product.get('total_unmet', 0) > 0 or product.get('stockout_days', 0) > 0
    ]
    at_risk_products.sort(
        key=lambda product: product['unmet_demand'],
        reverse=True,
    )

    context = {
        'simulation': {
            'horizon_days': result.get('simulation_horizon', 0),
            'revenue': result.get('total_revenue', 0),
            'gross_profit': result.get('gross_profit', 0),
            'fulfillment_rate': result.get('demand_fulfillment_rate', 0),
            'unmet_demand_units': result.get('unmet_demand_units', 0),
            'stockout_days': result.get('stockout_days', 0),
            'peak_funding_requirement': result.get('peak_funding_requirement', 0),
            'ending_inventory_value': result.get('ending_inventory_value', 0),
        },
        'top_at_risk_products': at_risk_products[:10],
    }

    completion = OpenAI(api_key=api_key, timeout=30.0).chat.completions.create(
        model=model,
        messages=[
            {
                'role': 'system',
                'content': (
                    'You are FlowTwin, a cautious business advisor for small retailers. '
                    'Use only the supplied simulation context for business facts. Do not '
                    'invent metrics, claim a hypothetical scenario was simulated, or present '
                    'simulations as guarantees. If the context does not answer something, '
                    'say so and suggest a relevant simulation. Return a JSON object with '
                    'string fields situation, comparison, recommendation, tradeoffs_risks, '
                    'assumptions, and next_action, plus a supporting_metrics object. '
                    'Keep advice concise and practical.'
                ),
            },
            {
                'role': 'user',
                'content': json.dumps({
                    'question': question,
                    'simulation_context': context,
                }),
            },
        ],
        response_format={'type': 'json_object'},
        max_tokens=700,
    )

    if not completion.choices:
        raise AdvisorResponseError('OpenAI returned no advisor response')
    content = completion.choices[0].message.content
    try:
        response = json.loads(content)
    except (json.JSONDecodeError, TypeError) as exc:
        raise AdvisorResponseError('OpenAI returned invalid JSON') from exc

    required_fields = {
        'situation',
        'supporting_metrics',
        'comparison',
        'recommendation',
        'tradeoffs_risks',
        'assumptions',
        'next_action',
    }
    if (
        not isinstance(response, dict)
        or not required_fields.issubset(response)
        or any(not isinstance(response[field], str) for field in required_fields - {'supporting_metrics'})
        or not isinstance(response['supporting_metrics'], dict)
    ):
        raise AdvisorResponseError('OpenAI returned an incomplete advisor response')

    return {field: response[field] for field in required_fields}
