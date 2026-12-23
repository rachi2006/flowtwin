"""AI Business Advisor routes for FlowTwin."""

from datetime import datetime

from flask import Blueprint, current_app, render_template, request, jsonify
from flask_login import login_required, current_user
from openai import APIError

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService
from app.services.ai_advisor import AdvisorResponseError, generate_openai_response
from app.simulation.engine import SimulationEngine
from app.models.scenario import ScenarioAssumptions

advisor_bp = Blueprint('advisor', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@advisor_bp.route('/')
@login_required
def index():
    """AI Business Advisor page."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    # Run baseline simulation for context
    baseline_assumptions = ScenarioAssumptions(horizon_days=30)
    engine = SimulationEngine()
    baseline_result = engine.run_simulation(
        products=products,
        suppliers=suppliers,
        purchase_orders=purchase_orders,
        sales_records=sales_records,
        assumptions=baseline_assumptions,
    )

    return render_template('advisor/index.html',
        baseline_result=baseline_result.to_dict(),
        products=enriched_products,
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

    provider = current_app.config.get('AI_ADVISOR_PROVIDER', 'rule-based')
    if provider == 'openai' and not current_app.config.get('OPENAI_API_KEY'):
        return jsonify({
            'error': 'OpenAI is selected but OPENAI_API_KEY is not configured.',
        }), 503
    if provider not in {'openai', 'rule-based'}:
        return jsonify({'error': f'Unsupported AI advisor provider: {provider}'}), 503

    # Get demo data and run simulation if needed
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    # For demo, use baseline
    baseline_assumptions = ScenarioAssumptions(horizon_days=30)
    engine = SimulationEngine()
    result = engine.run_simulation(
        products=products,
        suppliers=suppliers,
        purchase_orders=purchase_orders,
        sales_records=sales_records,
        assumptions=baseline_assumptions,
    )

    if provider == 'openai':
        try:
            response = generate_openai_response(
                question=question,
                result=result.to_dict(),
                api_key=current_app.config['OPENAI_API_KEY'],
                model=current_app.config['AI_ADVISOR_MODEL'],
            )
        except (APIError, AdvisorResponseError):
            current_app.logger.exception('OpenAI advisor request failed')
            return jsonify({
                'error': 'The AI advisor could not generate a response. Please try again.',
            }), 502
    else:
        response = generate_rule_based_response(question, result.to_dict(), demo_data)

    return jsonify({
        'response': response,
        'provider': provider,
        'timestamp': datetime.utcnow().isoformat(),
    })


def generate_rule_based_response(question: str, result: dict, demo_data: dict) -> dict:
    """Generate a rule-based advisor response."""
    question_lower = question.lower()

    # Extract key metrics
    total_revenue = result.get('total_revenue', 0)
    total_cogs = result.get('total_cogs', 0)
    gross_profit = result.get('gross_profit', 0)
    unmet_demand = result.get('unmet_demand_units', 0)
    fulfillment_rate = result.get('demand_fulfillment_rate', 0)
    stockout_days = result.get('stockout_days', 0)
    peak_funding = result.get('peak_funding_requirement', 0)
    product_results = result.get('product_results', {})

    # Find products at risk
    at_risk_products = []
    for pid, presult in product_results.items():
        if presult.get('total_unmet', 0) > 0 or presult.get('stockout_days', 0) > 0:
            at_risk_products.append({
                'name': presult.get('name', pid),
                'unmet': presult.get('total_unmet', 0),
                'stockout_days': presult.get('stockout_days', 0),
            })

    at_risk_products.sort(key=lambda x: x['unmet'], reverse=True)

    # Generate response based on question keywords
    if any(kw in question_lower for kw in ['delay', 'late', 'supplier', 'lead time']):
        return {
            'situation': 'Supplier delivery delays increase the risk of stockouts, especially for products with high demand and low safety stock.',
            'supporting_metrics': {
                'products_at_risk': len(at_risk_products),
                'current_stockout_days': stockout_days,
                'unmet_demand_units': unmet_demand,
                'demand_fulfillment_rate': f'{fulfillment_rate:.1%}',
            },
            'comparison': 'With current lead times, the simulation shows a fulfillment rate of {:.1%}. Delays would reduce this further.'.format(fulfillment_rate),
            'recommendation': 'Increase safety stock for high-demand products and identify alternative suppliers for critical items.',
            'tradeoffs_risks': 'Higher safety stock increases inventory holding costs. Alternative suppliers may have higher unit costs.',
            'assumptions': 'Assumes lost-sales model (no backorders) and deterministic demand.',
            'next_action': 'Review supplier lead times and consider increasing safety stock multipliers for critical products.',
        }

    elif any(kw in question_lower for kw in ['risk', 'at risk', 'stockout', 'run out']):
        top_risk = at_risk_products[:5] if at_risk_products else []
        return {
            'situation': f'{len(at_risk_products)} products are at risk of stockout during the simulation period.',
            'supporting_metrics': {
                'products_at_risk': len(at_risk_products),
                'top_risk_products': top_risk,
                'total_unmet_demand': unmet_demand,
                'stockout_days': stockout_days,
            },
            'comparison': f'Baseline fulfillment rate is {fulfillment_rate:.1%}. Products with highest unmet demand contribute most to lost sales.',
            'recommendation': 'Prioritize reorders for the top risk products. Consider increasing safety stock or reducing reorder points.',
            'tradeoffs_risks': 'Expediting orders increases procurement costs. Higher safety stock ties up capital.',
            'assumptions': 'Based on current demand patterns and lead times. Actual demand may vary.',
            'next_action': 'Run a simulation with increased safety stock to quantify the cost of reducing stockout risk.',
        }

    elif any(kw in question_lower for kw in ['safety stock', 'safety', 'buffer']):
        return {
            'situation': 'Safety stock acts as a buffer against demand variability and supply delays.',
            'supporting_metrics': {
                'current_fulfillment_rate': f'{fulfillment_rate:.1%}',
                'unmet_demand': unmet_demand,
                'peak_funding': peak_funding,
            },
            'comparison': 'Increasing safety stock by 50% typically improves fulfillment by 5-15% but increases inventory investment.',
            'recommendation': 'Run a scenario with increased safety stock multiplier to find the optimal balance.',
            'tradeoffs_risks': 'Higher safety stock increases inventory holding costs and peak funding requirements. Diminishing returns beyond a point.',
            'assumptions': 'Assumes demand follows historical patterns. Does not account for extreme events.',
            'next_action': 'Use the Simulation Lab to test safety stock multipliers of 1.25, 1.5, and 2.0.',
        }

    elif any(kw in question_lower for kw in ['price', 'pricing', 'selling price']):
        return {
            'situation': 'Price changes affect revenue directly and may affect demand if price elasticity is considered.',
            'supporting_metrics': {
                'current_revenue': total_revenue,
                'current_gross_profit': gross_profit,
                'gross_margin': f'{(gross_profit/total_revenue*100):.1f}%' if total_revenue > 0 else 'N/A',
            },
            'comparison': 'A 10% price increase with fixed demand increases revenue by 10% before inventory effects. Under the assumed constant elasticity of -0.5, expected volume falls by about 4.7%; actual results may differ.',
            'recommendation': 'Test price changes in the Simulation Lab using both fixed and elastic demand modes.',
            'tradeoffs_risks': 'Price increases may reduce competitiveness. Price decreases require volume increases to maintain profit.',
            'assumptions': 'Elastic demand uses a user-selected constant-elasticity scenario assumption, not measured customer behavior. At the default -0.5, demand scales by (new price / base price)^-0.5; a 10% price increase implies about a 4.7% decrease in expected demand. Adjust and validate the assumption for each product category.',
            'next_action': 'Run price scenario simulations for key product categories separately.',
        }

    elif any(kw in question_lower for kw in ['strategy', 'best', 'objective', 'goal', 'recommend']):
        return {
            'situation': 'The optimal strategy depends on your business objective: maximize profit, minimize stockouts, or optimize cash flow.',
            'supporting_metrics': {
                'gross_profit': gross_profit,
                'fulfillment_rate': f'{fulfillment_rate:.1%}',
                'peak_funding': peak_funding,
                'ending_inventory_value': result.get('ending_inventory_value', 0),
            },
            'comparison': 'Baseline achieves {:.1%} fulfillment with ₹{:,.0f} profit. Alternative strategies trade off between these metrics.'.format(fulfillment_rate, gross_profit),
            'recommendation': 'For profit maximization: test price increases on low-elasticity products. For service level: increase safety stock. For cash flow: reduce order quantities and negotiate better payment terms.',
            'tradeoffs_risks': 'No single strategy optimizes all objectives. Use the Scenario Comparison to evaluate trade-offs.',
            'assumptions': 'Assumes current demand patterns persist. Market changes may invalidate results.',
            'next_action': 'Define your primary objective, then run 3-5 targeted scenarios in the Simulation Lab.',
        }

    else:
        # General overview response
        return {
            'situation': 'Here is a summary of your current simulation results.',
            'supporting_metrics': {
                'simulation_horizon': f"{result.get('simulation_horizon', 0)} days",
                'total_revenue': f'₹{total_revenue:,.0f}',
                'gross_profit': f'₹{gross_profit:,.0f}',
                'fulfillment_rate': f'{fulfillment_rate:.1%}',
                'unmet_demand': unmet_demand,
                'stockout_days': stockout_days,
                'peak_funding': f'₹{peak_funding:,.0f}',
            },
            'comparison': 'These are simulated results based on current assumptions. Actual results will vary.',
            'recommendation': 'Explore specific questions about suppliers, risk, safety stock, or pricing using the buttons above or by typing your question.',
            'tradeoffs_risks': 'Simulation is a decision support tool, not a prediction. Real-world outcomes depend on many factors not modeled here.',
            'assumptions': 'Deterministic simulation with lost-sales assumption. No seasonality, promotions, or demand shocks modeled unless explicitly configured.',
            'next_action': 'Run alternative scenarios in the Simulation Lab and compare them in the Scenario Comparison center.',
        }