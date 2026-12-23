"""API routes for FlowTwin - JSON endpoints for frontend interactions."""

from datetime import datetime

from flask import Blueprint, jsonify, request
from flask_login import login_required

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService
from app.services.simulation_validation import (
    MAX_SIMULATION_SCENARIOS_PER_REQUEST,
    validate_simulation_assumptions,
)
from app.simulation.engine import SimulationEngine
from app.models.scenario import ScenarioAssumptions

api_bp = Blueprint('api', __name__)
_ASSUMPTION_KEYS = set(ScenarioAssumptions().to_dict())


def _api_assumptions(payload):
    unknown = set(payload) - (_ASSUMPTION_KEYS | {'horizon'})
    if unknown:
        raise ValueError(f"Unknown simulation field: {sorted(unknown)[0]}.")
    if 'horizon' in payload and 'horizon_days' in payload:
        raise ValueError('Provide only one of horizon or horizon_days.')
    assumptions = {
        key: value for key, value in payload.items()
        if key in _ASSUMPTION_KEYS
    }
    if 'horizon' in payload:
        assumptions['horizon_days'] = payload['horizon']
    return validate_simulation_assumptions(assumptions)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@api_bp.route('/dashboard/kpis')
@login_required
def dashboard_kpis():
    """Get dashboard KPIs as JSON."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    financials = InventoryService.calculate_revenue_and_profit(sales_records, enriched_products, 30)
    below_reorder = InventoryService.get_products_below_reorder(enriched_products)
    at_risk = InventoryService.get_products_at_risk(enriched_products)
    out_of_stock = InventoryService.get_out_of_stock(enriched_products)
    pending_pos = InventoryService.get_pending_purchase_orders(purchase_orders)

    return jsonify({
        'total_units': InventoryService.calculate_total_units(enriched_products),
        'inventory_value': InventoryService.calculate_inventory_value(enriched_products),
        'revenue_30d': financials['revenue'],
        'cogs_30d': financials['cogs'],
        'gross_profit_30d': financials['gross_profit'],
        'below_reorder_count': len(below_reorder),
        'at_risk_count': len(at_risk),
        'out_of_stock_count': len(out_of_stock),
        'pending_po_count': len(pending_pos),
    })


@api_bp.route('/dashboard/charts')
@login_required
def dashboard_charts():
    """Get dashboard chart data as JSON."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    daily_sales = InventoryService.get_daily_sales_chart_data(sales_records, enriched_products, 30)
    inventory_chart = InventoryService.get_inventory_chart_data(enriched_products)
    category_breakdown = InventoryService.get_category_breakdown(enriched_products)
    supplier_breakdown = InventoryService.get_supplier_breakdown(enriched_products, suppliers)
    risk_distribution = InventoryService.get_risk_distribution(enriched_products)

    return jsonify({
        'daily_sales': daily_sales,
        'inventory_chart': inventory_chart,
        'category_breakdown': category_breakdown,
        'supplier_breakdown': supplier_breakdown,
        'risk_distribution': risk_distribution,
    })


@api_bp.route('/inventory/products')
@login_required
def inventory_products():
    """Get enriched product list as JSON."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    # Apply filters
    category = request.args.get('category')
    supplier = request.args.get('supplier')
    risk = request.args.get('risk')
    below_reorder = request.args.get('below_reorder') == '1'
    search = request.args.get('search', '').lower()

    filtered = enriched_products
    if category:
        filtered = [p for p in filtered if p['category'] == category]
    if supplier:
        filtered = [p for p in filtered if p['supplier_id'] == supplier]
    if risk:
        filtered = [p for p in filtered if p['risk_status'] == risk]
    if below_reorder:
        filtered = [
            p for p in filtered if p['current_stock'] <= p['reorder_point']
        ]
    if search:
        filtered = [p for p in filtered if
            search in p['product_id'].lower() or
            search in p['name'].lower() or
            search in p['category'].lower()]

    return jsonify({'products': filtered})


@api_bp.route('/simulation/run', methods=['POST'])
@login_required
def api_run_simulation():
    """Run simulation via API."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object.'}), 400

    try:
        assumptions = _api_assumptions(data)
    except ValueError as error:
        return jsonify({'error': f'Invalid assumptions: {error}'}), 400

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

    return jsonify({'success': True, 'result': result.to_dict()})


@api_bp.route('/scenarios/compare', methods=['POST'])
@login_required
def api_compare_scenarios():
    """Compare multiple scenarios via API."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object.'}), 400
    unknown = set(data) - {'scenarios'}
    if unknown:
        return jsonify({'error': f"Unknown comparison field: {sorted(unknown)[0]}."}), 400
    scenario_configs = data.get('scenarios')
    if not isinstance(scenario_configs, list) or not scenario_configs:
        return jsonify({'error': 'Provide scenarios as a non-empty JSON list.'}), 400
    if len(scenario_configs) > MAX_SIMULATION_SCENARIOS_PER_REQUEST:
        return jsonify({
            'error': (
                'Compare no more than '
                f'{MAX_SIMULATION_SCENARIOS_PER_REQUEST} scenarios per request.'
            ),
        }), 400

    prepared_scenarios = []
    try:
        for index, config in enumerate(scenario_configs, start=1):
            if not isinstance(config, dict):
                raise ValueError(f'Scenario {index} must be an object.')
            unknown = set(config) - {'name', 'assumptions'}
            if unknown:
                raise ValueError(
                    f"Unknown field in scenario {index}: {sorted(unknown)[0]}."
                )
            name = config.get('name', 'Scenario')
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise ValueError(
                    f'Scenario {index} name must be 1 to 100 characters.'
                )
            assumptions = validate_simulation_assumptions(
                config.get('assumptions', {})
            )
            prepared_scenarios.append((name.strip(), assumptions))
    except ValueError as error:
        return jsonify({'error': f'Invalid comparison request: {error}'}), 400

    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    engine = SimulationEngine()
    results = []
    start_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    for index, (name, assumptions) in enumerate(prepared_scenarios, start=1):
        try:
            result = engine.run_simulation(
                products=products,
                suppliers=suppliers,
                purchase_orders=purchase_orders,
                sales_records=sales_records,
                assumptions=assumptions,
                start_date=start_date,
            )
            results.append({
                'name': name,
                'assumptions': assumptions.to_dict(),
                'result': result.to_dict(),
            })
        except ValueError as error:
            return jsonify({
                'error': f'Simulation failed for scenario {index}: {error}',
            }), 400

    # Calculate comparisons if baseline provided
    if len(results) >= 2:
        baseline = results[0]['result']
        for r in results[1:]:
            r['comparison'] = calculate_comparison(baseline, r['result'])

    return jsonify({'success': True, 'scenarios': results})


def calculate_comparison(baseline: dict, alternative: dict) -> dict:
    """Calculate comparison metrics."""
    def safe_pct_diff(alt, base):
        if base == 0:
            return None
        return ((alt - base) / abs(base)) * 100

    return {
        'revenue': {'diff': alternative['total_revenue'] - baseline['total_revenue'], 'pct': safe_pct_diff(alternative['total_revenue'], baseline['total_revenue'])},
        'cogs': {'diff': alternative['total_cogs'] - baseline['total_cogs'], 'pct': safe_pct_diff(alternative['total_cogs'], baseline['total_cogs'])},
        'gross_profit': {'diff': alternative['gross_profit'] - baseline['gross_profit'], 'pct': safe_pct_diff(alternative['gross_profit'], baseline['gross_profit'])},
        'purchasing_expenditure': {'diff': alternative['purchasing_expenditure'] - baseline['purchasing_expenditure'], 'pct': safe_pct_diff(alternative['purchasing_expenditure'], baseline['purchasing_expenditure'])},
        'purchase_commitments': {'diff': alternative['purchase_commitments'] - baseline['purchase_commitments'], 'pct': safe_pct_diff(alternative['purchase_commitments'], baseline['purchase_commitments'])},
        'ending_stock': {'diff': alternative['ending_stock'] - baseline['ending_stock'], 'pct': safe_pct_diff(alternative['ending_stock'], baseline['ending_stock'])},
        'ending_inventory_value': {'diff': alternative['ending_inventory_value'] - baseline['ending_inventory_value'], 'pct': safe_pct_diff(alternative['ending_inventory_value'], baseline['ending_inventory_value'])},
        'stockout_days': {'diff': alternative['stockout_days'] - baseline['stockout_days'], 'pct': safe_pct_diff(alternative['stockout_days'], baseline['stockout_days'])},
        'unmet_demand_units': {'diff': alternative['unmet_demand_units'] - baseline['unmet_demand_units'], 'pct': safe_pct_diff(alternative['unmet_demand_units'], baseline['unmet_demand_units'])},
        'demand_fulfillment_rate': {'diff': alternative['demand_fulfillment_rate'] - baseline['demand_fulfillment_rate'], 'pct': safe_pct_diff(alternative['demand_fulfillment_rate'], baseline['demand_fulfillment_rate'])},
        'peak_funding_requirement': {'diff': alternative['peak_funding_requirement'] - baseline['peak_funding_requirement'], 'pct': safe_pct_diff(alternative['peak_funding_requirement'], baseline['peak_funding_requirement'])},
    }