"""Dashboard routes for FlowTwin."""

from flask import Blueprint, render_template
from flask_login import login_required
from datetime import datetime

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService

dashboard_bp = Blueprint('dashboard', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@dashboard_bp.route('/')
@login_required
def index():
    """Main dashboard page with KPIs and charts."""
    data = get_business_data()
    products = data['products']
    suppliers = data['suppliers']
    sales_records = data['sales_records']
    purchase_orders = data['purchase_orders']
    business_name = data['business']['name']
    is_demo = BusinessDataService.is_demo_session()

    # Enrich products with calculated metrics
    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    # Calculate KPIs
    total_units = InventoryService.calculate_total_units(enriched_products)
    inventory_value = InventoryService.calculate_inventory_value(enriched_products)

    # Revenue and profit for last 30 days
    financials = InventoryService.calculate_revenue_and_profit(sales_records, enriched_products, 30)

    # Risk indicators
    below_reorder = InventoryService.get_products_below_reorder(enriched_products)
    at_risk = InventoryService.get_products_at_risk(enriched_products)
    out_of_stock = InventoryService.get_out_of_stock(enriched_products)

    # Pending purchase orders
    pending_pos = InventoryService.get_pending_purchase_orders(purchase_orders)

    # Chart data
    daily_sales = InventoryService.get_daily_sales_chart_data(sales_records, enriched_products, 30)
    inventory_chart = InventoryService.get_inventory_chart_data(enriched_products)
    category_breakdown = InventoryService.get_category_breakdown(enriched_products)
    supplier_breakdown = InventoryService.get_supplier_breakdown(enriched_products, suppliers)
    risk_distribution = InventoryService.get_risk_distribution(enriched_products)

    # Recent scenarios (demo - would come from database)
    recent_scenarios = [
        {
            'name': 'Baseline (Current Policy)',
            'horizon_days': 30,
            'status': 'completed',
            'gross_profit': financials['gross_profit'],
            'demand_fulfillment_rate': 0.95,
            'run_at': datetime.now(),
        },
        {
            'name': 'Demand +20% Scenario',
            'horizon_days': 30,
            'status': 'completed',
            'gross_profit': financials['gross_profit'] * 1.15,
            'demand_fulfillment_rate': 0.88,
            'run_at': datetime.now(),
        },
    ]

    return render_template('dashboard/index.html',
        business_name=business_name,
        is_demo=is_demo,
        total_units=total_units,
        inventory_value=inventory_value,
        revenue=financials['revenue'],
        gross_profit=financials['gross_profit'],
        cogs=financials['cogs'],
        period_days=financials['period_days'],
        below_reorder_count=len(below_reorder),
        at_risk_count=len(at_risk),
        out_of_stock_count=len(out_of_stock),
        pending_po_count=len(pending_pos),
        pending_pos=pending_pos[:5],
        daily_sales=daily_sales,
        inventory_chart=inventory_chart,
        category_breakdown=category_breakdown,
        supplier_breakdown=supplier_breakdown,
        risk_distribution=risk_distribution,
        recent_scenarios=recent_scenarios,
        last_updated=datetime.now(),
    )