"""Simulation lab routes for FlowTwin."""

from flask import Blueprint, render_template, request, jsonify
from flask_login import login_required
from datetime import datetime

from app.services.business_data import BusinessDataService
from app.services.demand_forecast import evaluate_forecast, forecast_next_day
from app.services.inventory import InventoryService
from app.services.simulation_validation import (
    validate_simulation_assumptions,
    validate_simulation_collection_sizes,
)
from app.simulation.engine import (
    SimulationEngine,
    create_baseline_assumptions,
    create_demand_increase_assumptions,
    create_lead_time_delay_assumptions,
    create_safety_stock_assumptions,
)
from app.models.scenario import ScenarioAssumptions

simulation_bp = Blueprint('simulation', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@simulation_bp.route('/')
@login_required
def index():
    """Simulation lab page with control panel."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    # Enrich products for display
    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    # Default horizons
    horizons = [7, 14, 30, 60]

    return render_template('simulation/index.html',
        products=enriched_products,
        horizons=horizons,
        default_horizon=30,
    )


@simulation_bp.route('/run', methods=['POST'])
@login_required
def run_simulation():
    """Run a simulation with the given assumptions."""
    try:
        allowed_fields = (
            set(ScenarioAssumptions().to_dict())
            | {'horizon', 'demand_method', 'spike_day', 'spike_multiplier', 'csrf_token'}
        )
        unknown = set(request.form) - allowed_fields
        if unknown:
            raise ValueError(f"Unknown simulation field: {sorted(unknown)[0]}.")
        if any(len(values) > 1 for _, values in request.form.lists()):
            raise ValueError('Each simulation field must be provided only once.')
        if 'horizon' in request.form and 'horizon_days' in request.form:
            raise ValueError('Provide only one of horizon or horizon_days.')

        raw_assumptions = {}
        for field in ScenarioAssumptions().to_dict():
            form_field = 'horizon' if field == 'horizon_days' else field
            if form_field in request.form:
                raw_assumptions[field] = request.form.get(form_field)
        if 'horizon_days' in request.form:
            raw_assumptions['horizon_days'] = request.form.get('horizon_days')

        spike_day = request.form.get('spike_day', '').strip()
        spike_multiplier = request.form.get('spike_multiplier', '').strip()
        if bool(spike_day) != bool(spike_multiplier):
            raise ValueError('Enter both a demand spike day and its multiplier.')
        if spike_day:
            if 'demand_spike_days' in raw_assumptions:
                raise ValueError('Specify demand spikes only once.')
            raw_assumptions['demand_spike_days'] = {
                spike_day: spike_multiplier,
            }

        assumptions = validate_simulation_assumptions(raw_assumptions)
        demand_method = request.form.get('demand_method', 'configured')
        if demand_method not in {'configured', 'moving_average'}:
            raise ValueError('Choose a supported demand forecast method.')
    except ValueError as e:
        return jsonify({'error': f'Invalid input: {str(e)}'}), 400

    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']
    try:
        validate_simulation_collection_sizes(
            products,
            suppliers,
            purchase_orders,
            sales_records,
            horizon_days=assumptions.horizon_days,
        )
    except ValueError as error:
        return jsonify({'error': f'Invalid simulation data: {error}'}), 400

    # Run simulation
    demand_forecasts = {}
    forecast_report = None
    if demand_method == 'moving_average':
        forecast_products = []
        try:
            for product in products:
                product_id = product['product_id']
                prediction = forecast_next_day(sales_records, product_id)
                evaluation = evaluate_forecast(sales_records, product_id)
                applied = prediction['status'] == 'ok'
                if applied:
                    demand_forecasts[product_id] = prediction['forecast']
                forecast_products.append({
                    **prediction,
                    'applied': applied,
                    'fallback_demand': (
                        None if applied else product.get('avg_daily_demand', 0)
                    ),
                    'evaluation': evaluation,
                })
        except (TypeError, ValueError):
            return jsonify({'error': 'Historical sales data could not be forecast.'}), 422

        forecast_report = {
            'method': 'trailing_moving_average',
            'window_days': 7,
            'evaluation_test_days': 7,
            'products': forecast_products,
        }

    engine = SimulationEngine()
    try:
        result = engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=purchase_orders,
            sales_records=sales_records,
            assumptions=assumptions,
            demand_forecasts=demand_forecasts,
        )
    except ValueError as error:
        return jsonify({'error': f'Invalid simulation input: {error}'}), 400

    return jsonify({
        'success': True,
        'result': result.to_dict(),
        'demand_forecast': forecast_report,
    })


@simulation_bp.route('/quick/<scenario_type>')
@login_required
def quick_scenario(scenario_type):
    """Run a predefined quick scenario."""
    scenario_map = {
        'baseline': create_baseline_assumptions,
        'demand_increase': lambda h: create_demand_increase_assumptions(h, 1.2),
        'demand_decrease': lambda h: create_demand_increase_assumptions(h, 0.8),
        'lead_time_delay': lambda h: create_lead_time_delay_assumptions(h, 2.0),
        'safety_stock_increase': lambda h: create_safety_stock_assumptions(h, 1.5),
    }

    if scenario_type not in scenario_map:
        return jsonify({'error': 'Unknown scenario type'}), 400

    if set(request.args) - {'horizon'}:
        return jsonify({'error': 'Unknown quick-scenario query parameter.'}), 400
    try:
        horizon = validate_simulation_assumptions({
            'horizon_days': request.args.get('horizon', 30),
        }).horizon_days
        assumptions = scenario_map[scenario_type](horizon)
    except ValueError as error:
        return jsonify({'error': f'Invalid input: {error}'}), 400

    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    engine = SimulationEngine()
    try:
        result = engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=purchase_orders,
            sales_records=sales_records,
            assumptions=assumptions,
        )
    except ValueError as error:
        return jsonify({'error': f'Invalid simulation input: {error}'}), 400

    return jsonify({
        'success': True,
        'result': result.to_dict(),
        'scenario_type': scenario_type,
    })


# Need to import current_app
from flask import current_app