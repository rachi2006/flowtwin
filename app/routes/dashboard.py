"""Dashboard routes for FlowTwin."""

from flask import Blueprint, abort, current_app, render_template
from flask_login import login_required
from datetime import datetime
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.scenario import Scenario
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

    recent_scenarios = []
    if not is_demo:
        business_id, _ = BusinessDataService.require_current_business()
        try:
            saved_scenarios = mongo.db.scenarios.find({
                'business_id': business_id,
                'status': Scenario.STATUS_COMPLETED,
                'result': {'$ne': None},
            })
            recent_scenarios = [
                Scenario.from_dict(document) for document in saved_scenarios
            ]
        except PyMongoError as error:
            current_app.logger.error(
                'Dashboard scenarios could not be loaded (%s).',
                type(error).__name__,
            )
            abort(503)
        recent_scenarios.sort(
            key=lambda scenario: str(
                scenario.run_at or scenario.updated_at or scenario.created_at
            ),
            reverse=True,
        )
        recent_scenarios = recent_scenarios[:5]

    return render_template('dashboard/index.html',
        business_name=business_name,
        is_demo=is_demo,
        has_products=bool(products),
        has_sales_records=bool(sales_records),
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