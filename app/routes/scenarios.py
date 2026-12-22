"""Scenario comparison routes for FlowTwin."""

from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for
from flask_login import login_required
from datetime import datetime

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService
from app.simulation.engine import SimulationEngine
from app.models.scenario import Scenario, ScenarioAssumptions

scenarios_bp = Blueprint('scenarios', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@scenarios_bp.route('/')
@login_required
def index():
    """Scenario comparison center."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    # Demo saved scenarios
    saved_scenarios = [
        {
            'id': 'scenario_1',
            'name': 'Baseline (Current Policy)',
            'description': 'Current inventory policy with no changes',
            'is_baseline': True,
            'assumptions': ScenarioAssumptions(horizon_days=30).to_dict(),
            'status': 'completed',
            'result': None,  # Will be computed
            'created_at': datetime.now(),
            'run_at': datetime.now(),
        },
        {
            'id': 'scenario_2',
            'name': 'Demand Surge +20%',
            'description': 'Simulate 20% demand increase across all products',
            'is_baseline': False,
            'assumptions': ScenarioAssumptions(horizon_days=30, demand_multiplier=1.2).to_dict(),
            'status': 'completed',
            'result': None,
            'created_at': datetime.now(),
            'run_at': datetime.now(),
        },
        {
            'id': 'scenario_3',
            'name': 'Supplier Delay 2x',
            'description': 'All supplier lead times doubled',
            'is_baseline': False,
            'assumptions': ScenarioAssumptions(horizon_days=30, lead_time_multiplier=2.0).to_dict(),
            'status': 'completed',
            'result': None,
            'created_at': datetime.now(),
            'run_at': datetime.now(),
        },
    ]

    # Run simulations for each scenario
    engine = SimulationEngine()
    for scenario in saved_scenarios:
        assumptions = ScenarioAssumptions.from_dict(scenario['assumptions'])
        result = engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=purchase_orders,
            sales_records=sales_records,
            assumptions=assumptions,
        )
        scenario['result'] = result.to_dict()

    # Find baseline for comparison
    baseline = next((s for s in saved_scenarios if s['is_baseline']), saved_scenarios[0])
    baseline_result = baseline['result']

    # Calculate comparisons
    for scenario in saved_scenarios:
        if scenario['is_baseline']:
            scenario['comparison'] = None
        else:
            scenario['comparison'] = calculate_comparison(baseline_result, scenario['result'])

    return render_template('scenarios/index.html',
        scenarios=saved_scenarios,
        baseline=baseline,
    )


def calculate_comparison(baseline: dict, alternative: dict) -> dict:
    """Calculate comparison metrics between baseline and alternative."""
    def safe_pct_diff(alt, base):
        if base == 0:
            return None
        return ((alt - base) / abs(base)) * 100

    return {
        'revenue': {
            'baseline': baseline['total_revenue'],
            'alternative': alternative['total_revenue'],
            'diff': alternative['total_revenue'] - baseline['total_revenue'],
            'pct': safe_pct_diff(alternative['total_revenue'], baseline['total_revenue']),
        },
        'cogs': {
            'baseline': baseline['total_cogs'],
            'alternative': alternative['total_cogs'],
            'diff': alternative['total_cogs'] - baseline['total_cogs'],
            'pct': safe_pct_diff(alternative['total_cogs'], baseline['total_cogs']),
        },
        'gross_profit': {
            'baseline': baseline['gross_profit'],
            'alternative': alternative['gross_profit'],
            'diff': alternative['gross_profit'] - baseline['gross_profit'],
            'pct': safe_pct_diff(alternative['gross_profit'], baseline['gross_profit']),
        },
        'purchasing_expenditure': {
            'baseline': baseline['purchasing_expenditure'],
            'alternative': alternative['purchasing_expenditure'],
            'diff': alternative['purchasing_expenditure'] - baseline['purchasing_expenditure'],
            'pct': safe_pct_diff(alternative['purchasing_expenditure'], baseline['purchasing_expenditure']),
        },
        'ending_stock': {
            'baseline': baseline['ending_stock'],
            'alternative': alternative['ending_stock'],
            'diff': alternative['ending_stock'] - baseline['ending_stock'],
            'pct': safe_pct_diff(alternative['ending_stock'], baseline['ending_stock']),
        },
        'ending_inventory_value': {
            'baseline': baseline['ending_inventory_value'],
            'alternative': alternative['ending_inventory_value'],
            'diff': alternative['ending_inventory_value'] - baseline['ending_inventory_value'],
            'pct': safe_pct_diff(alternative['ending_inventory_value'], baseline['ending_inventory_value']),
        },
        'stockout_days': {
            'baseline': baseline['stockout_days'],
            'alternative': alternative['stockout_days'],
            'diff': alternative['stockout_days'] - baseline['stockout_days'],
            'pct': safe_pct_diff(alternative['stockout_days'], baseline['stockout_days']),
        },
        'unmet_demand_units': {
            'baseline': baseline['unmet_demand_units'],
            'alternative': alternative['unmet_demand_units'],
            'diff': alternative['unmet_demand_units'] - baseline['unmet_demand_units'],
            'pct': safe_pct_diff(alternative['unmet_demand_units'], baseline['unmet_demand_units']),
        },
        'demand_fulfillment_rate': {
            'baseline': baseline['demand_fulfillment_rate'],
            'alternative': alternative['demand_fulfillment_rate'],
            'diff': alternative['demand_fulfillment_rate'] - baseline['demand_fulfillment_rate'],
            'pct': safe_pct_diff(alternative['demand_fulfillment_rate'], baseline['demand_fulfillment_rate']),
        },
        'peak_funding_requirement': {
            'baseline': baseline['peak_funding_requirement'],
            'alternative': alternative['peak_funding_requirement'],
            'diff': alternative['peak_funding_requirement'] - baseline['peak_funding_requirement'],
            'pct': safe_pct_diff(alternative['peak_funding_requirement'], baseline['peak_funding_requirement']),
        },
    }


@scenarios_bp.route('/compare', methods=['POST'])
@login_required
def compare_scenarios():
    """Compare selected scenarios."""
    scenario_ids = request.json.get('scenario_ids', [])
    # Implementation would load scenarios and compare
    return jsonify({'success': True, 'message': 'Comparison feature to be implemented'})


@scenarios_bp.route('/save', methods=['POST'])
@login_required
def save_scenario():
    """Save a new scenario."""
    # Implementation would save to database
    flash('Scenario save feature to be implemented with database.', 'info')
    return redirect(url_for('scenarios.index'))


@scenarios_bp.route('/delete/<scenario_id>', methods=['POST'])
@login_required
def delete_scenario(scenario_id):
    """Delete a scenario."""
    # Implementation would delete from database
    flash('Scenario deleted.', 'success')
    return redirect(url_for('scenarios.index'))