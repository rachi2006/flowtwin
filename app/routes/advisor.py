"""AI Business Advisor routes for FlowTwin."""

from datetime import datetime

from flask import Blueprint, abort, current_app, render_template, request, jsonify
from flask_login import login_required
from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.scenario import Scenario
from app.services.business_data import (
    BusinessAccessError,
    BusinessDataService,
    BusinessDataUnavailable,
)
from app.services.ai_advisor import generate_openai_response
from app.simulation.engine import SimulationEngine
from app.models.scenario import ScenarioAssumptions

advisor_bp = Blueprint('advisor', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


def _load_baseline_simulation():
    """Load authorized data and run the advisor's explicit baseline scenario."""
    try:
        data = get_business_data()
    except (BusinessAccessError, BusinessDataUnavailable):
        raise
    except Exception as error:
        current_app.logger.warning(
            'Advisor business data load failed (%s).',
            type(error).__name__,
        )
        raise BusinessDataUnavailable from error
    if not data.get('products'):
        return data, None

    assumptions = ScenarioAssumptions(horizon_days=30)
    try:
        result = SimulationEngine().run_simulation(
            products=data['products'],
            suppliers=data['suppliers'],
            purchase_orders=data['purchase_orders'],
            sales_records=data['sales_records'],
            assumptions=assumptions,
        )
    except (KeyError, TypeError, ValueError) as error:
        current_app.logger.warning(
            'Advisor baseline simulation could not run (%s).',
            type(error).__name__,
        )
        return data, None
    return data, result


def _load_saved_scenario(scenario_id):
    """Load a completed scenario only when it belongs to the current business."""
    if not isinstance(scenario_id, str) or not scenario_id:
        raise ValueError('A saved scenario ID is required.')

    try:
        scenario_object_id = ObjectId(scenario_id)
    except (InvalidId, TypeError, ValueError):
        raise LookupError('Saved scenario was not found.')

    try:
        business_id, _ = BusinessDataService.require_current_business()
    except PyMongoError as error:
        current_app.logger.error(
            'Advisor business access check failed (%s).',
            type(error).__name__,
        )
        raise BusinessDataUnavailable from error

    try:
        document = mongo.db.scenarios.find_one({
            '_id': scenario_object_id,
            'business_id': business_id,
        })
    except PyMongoError as error:
        current_app.logger.error(
            'Advisor scenario lookup failed (%s).',
            type(error).__name__,
        )
        raise BusinessDataUnavailable from error

    if (
        document is None
        or document.get('status') != Scenario.STATUS_COMPLETED
        or not document.get('result')
    ):
        raise LookupError('Saved scenario was not found.')

    return Scenario.from_dict(document)


@advisor_bp.route('/')
@login_required
def index():
    """AI Business Advisor page."""
    scenario_id = request.args.get('scenario_id')
    scenario_context = None
    if scenario_id:
        try:
            scenario = _load_saved_scenario(scenario_id)
        except ValueError:
            abort(400)
        except LookupError:
            abort(404)
        except BusinessAccessError:
            abort(403)
        except BusinessDataUnavailable:
            abort(503)
        baseline_result = scenario.result
        scenario_context = {
            'id': scenario.id,
            'name': scenario.name,
            'is_baseline': scenario.is_baseline,
        }
    else:
        try:
            _, baseline_result = _load_baseline_simulation()
        except BusinessAccessError:
            abort(403)
        except BusinessDataUnavailable:
            abort(503)

    return render_template('advisor/index.html',
        baseline_result=baseline_result.to_dict() if baseline_result else None,
        scenario_context=scenario_context,
        advisor_provider=current_app.config.get('AI_ADVISOR_PROVIDER', 'rule-based'),
    )


@advisor_bp.route('/ask', methods=['POST'])
@login_required
def ask_advisor():
    """Ask the AI advisor a question."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'error': 'A JSON request body is required'}), 400

    question = payload.get('question', '')
    if not isinstance(question, str):
        return jsonify({'error': 'Question must be text'}), 400
    question = question.strip()

    if not question:
        return jsonify({'error': 'Question is required'}), 400
    if len(question) > 1000:
        return jsonify({'error': 'Question must be 1000 characters or fewer'}), 400

    scenario_id = payload.get('scenario_id')
    if scenario_id is not None and not isinstance(scenario_id, str):
        return jsonify({'error': 'Scenario ID must be text.'}), 400

    provider = current_app.config.get('AI_ADVISOR_PROVIDER', 'rule-based')
    if provider not in {'openai', 'rule-based'}:
        return jsonify({'error': 'The configured advisor provider is unsupported.'}), 503

    selected_scenario = None
    if scenario_id:
        try:
            selected_scenario = _load_saved_scenario(scenario_id)
        except ValueError:
            return jsonify({'error': 'A saved scenario ID is required.'}), 400
        except LookupError:
            return jsonify({'error': 'Saved scenario was not found for this business.'}), 404
        except BusinessAccessError:
            return jsonify({'error': 'An authorized business account is required.'}), 403
        except BusinessDataUnavailable:
            return jsonify({'error': 'Saved scenario data is currently unavailable.'}), 503
        result = selected_scenario.result.to_dict()
        result['_advisor_context'] = {
            'kind': 'saved_scenario',
            'scenario_name': selected_scenario.name,
            'is_baseline': selected_scenario.is_baseline,
        }
    else:
        try:
            _, simulation_result = _load_baseline_simulation()
        except BusinessAccessError:
            return jsonify({'error': 'An authorized business account is required.'}), 403
        except BusinessDataUnavailable:
            return jsonify({'error': 'Business data is currently unavailable.'}), 503

        if simulation_result is None:
            return jsonify({
                'response': generate_rule_based_response(question, None),
                'provider': 'rule-based',
                'fallback_reason': 'no_baseline_simulation',
                'timestamp': datetime.utcnow().isoformat(),
            })
        result = simulation_result.to_dict()

    response = generate_rule_based_response(question, result)
    response_provider = 'rule-based'
    fallback_reason = None

    if provider == 'openai':
        api_key = current_app.config.get('OPENAI_API_KEY')
        if not api_key:
            fallback_reason = 'missing_api_key'
        else:
            try:
                model_advice = generate_openai_response(
                    question=question,
                    result=result,
                    api_key=api_key,
                    model=current_app.config.get('AI_ADVISOR_MODEL', 'gpt-4o-mini'),
                )
                for field in ('recommendation', 'tradeoffs_risks', 'next_action'):
                    response[field] = model_advice[field]
                response_provider = 'openai'
            except Exception as error:
                current_app.logger.warning(
                    'OpenAI advisor request failed (%s); using rule-based advice.',
                    type(error).__name__,
                )
                fallback_reason = 'provider_error'

    response_payload = {
        'response': response,
        'provider': response_provider,
        'timestamp': datetime.utcnow().isoformat(),
    }
    if fallback_reason:
        response_payload['fallback_reason'] = fallback_reason
    return jsonify(response_payload)


def generate_rule_based_response(question: str, result: dict = None) -> dict:
    """Return trusted simulation metrics and clearly labeled, conditional advice."""
    if not isinstance(result, dict) or not result.get('simulation_horizon'):
        return {
            'situation': 'No baseline simulation was run because business product data is unavailable.',
            'supporting_metrics': {
                'source': 'No simulation run',
                'product_count': 0,
            },
            'comparison': 'No baseline or alternative scenario was simulated.',
            'recommendation': 'Add or verify product records before requesting simulation-based advice.',
            'tradeoffs_risks': 'There are no calculated outcomes to guide a business decision.',
            'assumptions': 'No simulation assumptions or results are available.',
            'next_action': 'Add product and supplier data, then request advice again.',
        }

    question_lower = question.lower()
    product_results = result.get('product_results') or {}
    at_risk_products = [
        {
            'product_id': product.get('product_id', product_id),
            'name': product.get('name', product_id),
            'unmet_demand_units': product.get('total_unmet', 0),
            'stockout_days': product.get('stockout_days', 0),
        }
        for product_id, product in product_results.items()
        if product.get('total_unmet', 0) > 0 or product.get('stockout_days', 0) > 0
    ]
    at_risk_products.sort(
        key=lambda product: product['unmet_demand_units'],
        reverse=True,
    )
    assumptions = result.get('assumptions')
    if assumptions:
        assumptions_text = (
            'Simulation inputs (not observed facts): '
            + ', '.join(f'{key}={value}' for key, value in sorted(assumptions.items()))
        )
    else:
        assumptions_text = 'Assumption details were not recorded; do not infer them.'

    response = {
        'situation': (
            f"The calculated baseline simulation completed for "
            f"{result['simulation_horizon']} days."
        ),
        'supporting_metrics': {
            'source': 'Calculated baseline simulation',
            'simulation_horizon_days': result['simulation_horizon'],
            'total_demand_units': result.get('total_demand', 0),
            'total_sold_units': result.get('total_sold', 0),
            'total_revenue': result.get('total_revenue', 0),
            'total_cogs': result.get('total_cogs', 0),
            'gross_profit': result.get('gross_profit', 0),
            'fulfillment_rate': result.get('demand_fulfillment_rate', 0),
            'unmet_demand_units': result.get('unmet_demand_units', 0),
            'stockout_days': result.get('stockout_days', 0),
            'peak_funding_requirement': result.get('peak_funding_requirement', 0),
            'ending_inventory_value': result.get('ending_inventory_value', 0),
            'at_risk_products': at_risk_products[:10],
        },
        'comparison': 'No alternative scenario was run for this answer; these metrics are baseline results only.',
        'recommendation': 'Use the baseline as a reference and test a focused alternative before changing policy.',
        'tradeoffs_risks': 'Simulation outputs depend on the listed assumptions and are not guaranteed financial outcomes.',
        'assumptions': assumptions_text,
        'next_action': 'Run and compare an alternative scenario relevant to your question.',
    }

    if any(kw in question_lower for kw in ('supplier', 'delay', 'late', 'lead time')):
        response.update({
            'situation': (
                f"The baseline recorded {len(at_risk_products)} products with unmet demand "
                "or stockout days; no supplier-delay scenario was run."
            ),
            'recommendation': 'If delivery delays are a concern, test a longer lead-time assumption and review the resulting product risks.',
            'tradeoffs_risks': 'The baseline does not quantify delay effects. Faster or alternate supply may change procurement cost and availability.',
            'next_action': 'Run an alternative with the lead-time assumption you want to evaluate.',
        })
    elif any(kw in question_lower for kw in ('risk', 'at risk', 'stockout', 'run out')):
        response.update({
            'situation': (
                f"{len(at_risk_products)} products had unmet demand or stockout days "
                "in the calculated baseline."
            ),
            'recommendation': 'Review the listed baseline risks, then test reorder-point or safety-stock changes for the affected products.',
            'tradeoffs_risks': 'Inventory policy changes can affect funding and ending inventory; this response does not estimate those effects.',
            'next_action': 'Run an alternative inventory-policy scenario and compare its calculated metrics with this baseline.',
        })
    elif any(kw in question_lower for kw in ('safety stock', 'safety', 'buffer')):
        response.update({
            'recommendation': 'Test a safety-stock change in a separate scenario; this baseline does not measure its effect.',
            'tradeoffs_risks': 'Additional safety stock may increase inventory investment. The size of that effect has not been simulated here.',
            'next_action': 'Run a safety-stock alternative and compare funding, fulfillment, and ending inventory with the baseline.',
        })
    elif any(kw in question_lower for kw in ('price', 'pricing', 'selling price')):
        response.update({
            'recommendation': 'Test the proposed price change as a separate scenario, with a demand mode and elasticity assumption appropriate to your business.',
            'tradeoffs_risks': 'No price-change scenario was run. Elastic-demand results depend on the selected elasticity assumption and are not measured customer behavior.',
            'next_action': 'Run fixed-demand and elastic-demand price alternatives, then compare their calculated outputs.',
        })
    elif any(kw in question_lower for kw in ('strategy', 'best', 'objective', 'goal', 'recommend')):
        response.update({
            'recommendation': 'Choose the business objective you want to prioritize, then compare focused alternatives against the calculated baseline.',
            'tradeoffs_risks': 'A change that favors fulfillment may affect funding or inventory value; no alternative trade-off has been calculated yet.',
            'next_action': 'Run separate alternatives for your chosen objective and compare their results.',
        })

    saved_context = result.get('_advisor_context') or {}
    if saved_context.get('kind') == 'saved_scenario':
        scenario_name = saved_context.get('scenario_name') or 'Saved scenario'
        scenario_kind = 'baseline' if saved_context.get('is_baseline') else 'alternative'
        response.update({
            'situation': (
                f"These are stored simulation results for the {scenario_kind} "
                f"scenario '{scenario_name}', covering {result['simulation_horizon']} days."
            ),
            'supporting_metrics': {
                **response['supporting_metrics'],
                'source': f'Saved {scenario_kind} scenario results',
                'scenario_name': scenario_name,
            },
            'comparison': (
                'This advice uses the selected saved scenario only; no new baseline-to-scenario '
                'comparison was calculated for this advisor response.'
            ),
            'recommendation': (
                'Treat these stored results as one scenario outcome, not a forecast or guarantee; '
                'review its comparison with the baseline before changing business policy.'
            ),
            'tradeoffs_risks': (
                'The saved output reflects its recorded assumptions and may not predict actual '
                'business outcomes. Review those assumptions before acting.'
            ),
            'next_action': 'Open the scenario comparison to review this run against its saved baseline.',
        })

    disclaimer = (
        'These deterministic results use fixed demand and lead-time assumptions, not '
        'probability estimates. Simulated outputs are not guaranteed financial outcomes.'
    )
    if disclaimer not in response['tradeoffs_risks']:
        response['tradeoffs_risks'] += ' ' + disclaimer
    return response