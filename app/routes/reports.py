"""Reports and exports routes for FlowTwin."""

from flask import Blueprint, current_app, flash, redirect, render_template, send_file, url_for
from flask_login import login_required
import io
import csv
from datetime import datetime

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService
from app.simulation.engine import SimulationEngine
from app.models.scenario import ScenarioAssumptions

reports_bp = Blueprint('reports', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@reports_bp.route('/')
@login_required
def index():
    """Reports and exports page."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    has_products = bool(products)
    baseline_assumptions = ScenarioAssumptions(horizon_days=30)
    baseline_result = None
    if has_products:
        engine = SimulationEngine()
        baseline_result = engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=purchase_orders,
            sales_records=sales_records,
            assumptions=baseline_assumptions,
        ).to_dict()

    return render_template('reports/index.html',
        baseline_result=baseline_result,
        business_name=demo_data['business']['name'],
        has_products=has_products,
        generated_at=datetime.now(),
        total_products=len(enriched_products),
        total_units=InventoryService.calculate_total_units(enriched_products),
        inventory_value=InventoryService.calculate_inventory_value(enriched_products),
        methodology_version=current_app.config['SIMULATION_METHODOLOGY_VERSION'],
    )


@reports_bp.route('/export/comparison')
@login_required
def export_comparison():
    """Export scenario comparison as CSV."""
    demo_data = get_business_data()
    products = demo_data['products']
    if not products:
        flash('Import at least one product before generating a scenario comparison.', 'warning')
        return redirect(url_for('reports.index'))

    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    # Run multiple scenarios
    scenarios = [
        ('Baseline', ScenarioAssumptions(horizon_days=30)),
        ('Demand +20%', ScenarioAssumptions(horizon_days=30, demand_multiplier=1.2)),
        ('Lead Time 2x', ScenarioAssumptions(horizon_days=30, lead_time_multiplier=2.0)),
        ('Safety Stock 1.5x', ScenarioAssumptions(horizon_days=30, safety_stock_multiplier=1.5)),
    ]

    engine = SimulationEngine()
    results = []
    comparison_start = datetime.now().replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    for name, assumptions in scenarios:
        result = engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=purchase_orders,
            sales_records=sales_records,
            assumptions=assumptions,
            start_date=comparison_start,
        )
        results.append((name, result.to_dict()))

    # Generate CSV
    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow(['FlowTwin Scenario Comparison Report'])
    writer.writerow(['Business:', demo_data['business']['name']])
    writer.writerow(['Generated:', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
    writer.writerow([
        'Methodology Version:',
        current_app.config['SIMULATION_METHODOLOGY_VERSION'],
    ])
    writer.writerow([])
    writer.writerow([
        'Scenario', 'Horizon (Days)', 'Revenue (₹)', 'COGS (₹)', 'Gross Profit (₹)',
        'Supplier Cash Payments (₹)', 'Purchase Commitments (₹)', 'Ending Stock', 'Ending Inventory Value (₹)',
        'Stockout Days', 'Unmet Demand', 'Fulfillment Rate (%)', 'Peak Funding (₹)'
    ])

    baseline_result = results[0][1]
    for name, result in results:
        fulfillment_pct = result['demand_fulfillment_rate'] * 100
        row = [
            name,
            result['simulation_horizon'],
            f"{result['total_revenue']:,.2f}",
            f"{result['total_cogs']:,.2f}",
            f"{result['gross_profit']:,.2f}",
            f"{result['purchasing_expenditure']:,.2f}",
            f"{result['purchase_commitments']:,.2f}",
            result['ending_stock'],
            f"{result['ending_inventory_value']:,.2f}",
            result['stockout_days'],
            result['unmet_demand_units'],
            f"{fulfillment_pct:.1f}",
            f"{result['peak_funding_requirement']:,.2f}",
        ]
        writer.writerow(row)

    # Add comparison vs baseline
    writer.writerow([])
    writer.writerow(['Comparison vs Baseline'])
    writer.writerow([
        'Scenario', 'Revenue Diff (₹)', 'Revenue %', 'Profit Diff (₹)', 'Profit %',
        'Unmet Demand Diff', 'Fulfillment Rate Diff (%)',
        'Supplier Cash Payments Diff (₹)', 'Purchase Commitments Diff (₹)'
    ])

    for name, result in results[1:]:
        rev_diff = result['total_revenue'] - baseline_result['total_revenue']
        rev_pct = (rev_diff / baseline_result['total_revenue'] * 100) if baseline_result['total_revenue'] else 0
        profit_diff = result['gross_profit'] - baseline_result['gross_profit']
        profit_pct = (profit_diff / baseline_result['gross_profit'] * 100) if baseline_result['gross_profit'] else 0
        unmet_diff = result['unmet_demand_units'] - baseline_result['unmet_demand_units']
        fulfill_diff = (result['demand_fulfillment_rate'] - baseline_result['demand_fulfillment_rate']) * 100
        payments_diff = result['purchasing_expenditure'] - baseline_result['purchasing_expenditure']
        commitments_diff = result['purchase_commitments'] - baseline_result['purchase_commitments']

        writer.writerow([
            name,
            f"{rev_diff:,.2f}",
            f"{rev_pct:.1f}%",
            f"{profit_diff:,.2f}",
            f"{profit_pct:.1f}%",
            unmet_diff,
            f"{fulfill_diff:.1f}%",
            f"{payments_diff:,.2f}",
            f"{commitments_diff:,.2f}",
        ])

    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'flowtwin_comparison_{datetime.now().strftime("%Y%m%d")}.csv'
    )


@reports_bp.route('/export/inventory')
@login_required
def export_inventory():
    """Export current inventory as CSV."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(['FlowTwin Inventory Export'])
    writer.writerow(['Business:', demo_data['business']['name']])
    writer.writerow(['Generated:', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
    writer.writerow([])
    writer.writerow([
        'Product ID', 'Name', 'Category', 'Supplier', 'Current Stock',
        'Avg Daily Demand', 'Stock Coverage (Days)', 'Reorder Point',
        'Safety Stock', 'Suggested Reorder Qty', 'Risk Status',
        'Unit Cost (₹)', 'Selling Price (₹)', 'Inventory Value (₹)'
    ])

    for p in enriched_products:
        writer.writerow([
            p['product_id'],
            p['name'],
            p['category'],
            p['supplier_name'],
            p['current_stock'],
            f"{p['avg_daily_demand']:.2f}",
            f"{p['stock_coverage_days']:.1f}" if p['stock_coverage_days'] else 'N/A',
            p['calculated_reorder_point'],
            p['safety_stock'],
            p['suggested_reorder_qty'],
            p['risk_status'].replace('_', ' ').title(),
            f"{p['unit_purchase_cost']:,.2f}",
            f"{p['selling_price']:,.2f}",
            f"{p['inventory_value']:,.2f}",
        ])

    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'flowtwin_inventory_{datetime.now().strftime("%Y%m%d")}.csv'
    )


@reports_bp.route('/print')
@login_required
def print_report():
    """Generate printable report page."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    baseline_assumptions = ScenarioAssumptions(horizon_days=30)
    baseline_result = None
    if products:
        engine = SimulationEngine()
        baseline_result = engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=purchase_orders,
            sales_records=sales_records,
            assumptions=baseline_assumptions,
        ).to_dict()

    financials = InventoryService.calculate_revenue_and_profit(sales_records, enriched_products, 30)

    return render_template('reports/print.html',
        business_name=demo_data['business']['name'],
        demo_session=BusinessDataService.is_demo_session(),
        baseline_result=baseline_result,
        baseline_assumptions=baseline_assumptions,
        financials=financials,
        total_products=len(enriched_products),
        total_units=InventoryService.calculate_total_units(enriched_products),
        inventory_value=InventoryService.calculate_inventory_value(enriched_products),
        generated_at=datetime.now(),
        methodology_version=current_app.config['SIMULATION_METHODOLOGY_VERSION'],
    )