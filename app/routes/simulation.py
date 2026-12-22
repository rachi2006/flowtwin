"""Simulation lab routes for FlowTwin."""

from flask import Blueprint, render_template, request, jsonify
from flask_login import login_required
from datetime import datetime

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService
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
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    # Parse assumptions from request
    try:
        horizon = int(request.form.get('horizon', 30))
        demand_multiplier = float(request.form.get('demand_multiplier', 1.0))
        lead_time_multiplier = float(request.form.get('lead_time_multiplier', 1.0))
        selling_price_multiplier = float(request.form.get('selling_price_multiplier', 1.0))
        purchase_cost_multiplier = float(request.form.get('purchase_cost_multiplier', 1.0))
        safety_stock_multiplier = float(request.form.get('safety_stock_multiplier', 1.0))
        reorder_point_multiplier = float(request.form.get('reorder_point_multiplier', 1.0))
        order_quantity_multiplier = float(request.form.get('order_quantity_multiplier', 1.0))
        demand_mode = request.form.get('demand_mode', 'fixed')
        price_elasticity = float(request.form.get('price_elasticity', -0.5))

        # Parse demand spikes
        demand_spike_days = {}
        spike_day = request.form.get('spike_day')
        spike_multiplier = request.form.get('spike_multiplier')
        if spike_day and spike_multiplier:
            demand_spike_days[int(spike_day)] = float(spike_multiplier)

        assumptions = ScenarioAssumptions(
            horizon_days=horizon,
            demand_multiplier=demand_multiplier,
            lead_time_multiplier=lead_time_multiplier,
            selling_price_multiplier=selling_price_multiplier,
            purchase_cost_multiplier=purchase_cost_multiplier,
            safety_stock_multiplier=safety_stock_multiplier,
            reorder_point_multiplier=reorder_point_multiplier,
            order_quantity_multiplier=order_quantity_multiplier,
            demand_mode=demand_mode,
            price_elasticity=price_elasticity,
            demand_spike_days=demand_spike_days,
        )
    except ValueError as e:
        return jsonify({'error': f'Invalid input: {str(e)}'}), 400

    # Run simulation
    engine = SimulationEngine()
    result = engine.run_simulation(
        products=products,
        suppliers=suppliers,
        purchase_orders=purchase_orders,
        sales_records=sales_records,
        assumptions=assumptions,
    )

    return jsonify({
        'success': True,
        'result': result.to_dict(),
    })


@simulation_bp.route('/quick/<scenario_type>')
@login_required
def quick_scenario(scenario_type):
    """Run a predefined quick scenario."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    horizon = int(request.args.get('horizon', 30))

    scenario_map = {
        'baseline': create_baseline_assumptions,
        'demand_increase': lambda h: create_demand_increase_assumptions(h, 1.2),
        'demand_decrease': lambda h: create_demand_increase_assumptions(h, 0.8),
        'lead_time_delay': lambda h: create_lead_time_delay_assumptions(h, 2.0),
        'safety_stock_increase': lambda h: create_safety_stock_assumptions(h, 1.5),
    }

    if scenario_type not in scenario_map:
        return jsonify({'error': 'Unknown scenario type'}), 400

    assumptions = scenario_map[scenario_type](horizon)

    engine = SimulationEngine()
    result = engine.run_simulation(
        products=products,
        suppliers=suppliers,
        purchase_orders=purchase_orders,
        sales_records=sales_records,
        assumptions=assumptions,
    )

    return jsonify({
        'success': True,
        'result': result.to_dict(),
        'scenario_type': scenario_type,
    })


# Need to import current_app
from flask import current_app