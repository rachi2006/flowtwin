"""Inventory explorer routes for FlowTwin."""

from flask import Blueprint, render_template, request
from flask_login import login_required, current_user

from app.services.business_data import BusinessDataService
from app.services.inventory import InventoryService

inventory_bp = Blueprint('inventory', __name__)


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


@inventory_bp.route('/')
@login_required
def index():
    """Inventory explorer page with searchable, sortable table."""
    # Get data
    if current_app.config.get('DEMO_MODE_ENABLED', True) and not current_user.business_id:
        demo_data = get_business_data()
        products = demo_data['products']
        suppliers = demo_data['suppliers']
        sales_records = demo_data['sales_records']
        purchase_orders = demo_data['purchase_orders']
    else:
        demo_data = get_business_data()
        products = demo_data['products']
        suppliers = demo_data['suppliers']
        sales_records = demo_data['sales_records']
        purchase_orders = demo_data['purchase_orders']

    # Get filter parameters
    category_filter = request.args.get('category', '')
    supplier_filter = request.args.get('supplier', '')
    risk_filter = request.args.get('risk', '')
    below_reorder_filter = request.args.get('below_reorder') == '1'
    search_query = request.args.get('search', '').lower()

    # Enrich products with metrics
    enriched_products = InventoryService.enrich_products_with_metrics(
        products, suppliers, sales_records, purchase_orders
    )

    # Apply filters
    filtered_products = enriched_products
    if category_filter:
        filtered_products = [p for p in filtered_products if p['category'] == category_filter]
    if supplier_filter:
        filtered_products = [p for p in filtered_products if p['supplier_id'] == supplier_filter]
    if risk_filter:
        filtered_products = [p for p in filtered_products if p['risk_status'] == risk_filter]
    if below_reorder_filter:
        filtered_products = [
            p for p in filtered_products if p['current_stock'] <= p['reorder_point']
        ]
    if search_query:
        filtered_products = [
            p for p in filtered_products
            if search_query in p['product_id'].lower()
            or search_query in p['name'].lower()
            or search_query in p['category'].lower()
        ]

    # Get unique categories and suppliers for filter dropdowns
    categories = sorted(set(p['category'] for p in enriched_products))
    suppliers_list = sorted(set((p['supplier_id'], p['supplier_name']) for p in enriched_products))
    risk_statuses = ['healthy', 'medium', 'low', 'critical', 'out_of_stock']

    # Pagination
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        page = 1
    per_page = 25
    total = len(filtered_products)
    total_pages = (total + per_page - 1) // per_page
    page = min(page, total_pages) if total_pages else 1
    start = (page - 1) * per_page
    end = start + per_page
    paginated_products = filtered_products[start:end]

    return render_template('inventory/index.html',
        products=paginated_products,
        categories=categories,
        suppliers=suppliers_list,
        risk_statuses=risk_statuses,
        current_filters={
            'category': category_filter,
            'supplier': supplier_filter,
            'risk': risk_filter,
            'below_reorder': below_reorder_filter,
            'search': search_query,
        },
        pagination={
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': total_pages,
            'start': start + 1 if total > 0 else 0,
            'end': min(end, total),
        }
    )


@inventory_bp.route('/product/<product_id>')
@login_required
def product_detail(product_id):
    """Product detail page with historical sales and projections."""
    demo_data = get_business_data()
    products = demo_data['products']
    suppliers = demo_data['suppliers']
    sales_records = demo_data['sales_records']
    purchase_orders = demo_data['purchase_orders']

    # Find product
    product = next((p for p in products if p['product_id'] == product_id), None)
    if not product:
        return render_template('errors/404.html'), 404

    supplier = next((s for s in suppliers if s['supplier_id'] == product['supplier_id']), None)

    # Enrich product
    enriched = InventoryService.enrich_products_with_metrics(
        [product], suppliers, sales_records, purchase_orders
    )[0]

    # Get historical sales for this product
    product_sales = [r for r in sales_records if r['product_id'] == product_id]
    product_sales.sort(key=lambda x: x['date'])

    # Last 60 days for chart
    recent_sales = product_sales[-60:]

    sales_chart = {
        'labels': [r['date'].strftime('%d %b') for r in recent_sales],
        'display_dates': [r['date'].strftime('%d %b %Y') for r in recent_sales],
        'sort_dates': [r['date'].isoformat() for r in recent_sales],
        'units': [r['units_sold'] for r in recent_sales],
        'revenue': [r['revenue'] for r in recent_sales],
        'unit_prices': [
            r.get(
                'unit_price',
                r['revenue'] / r['units_sold'] if r['units_sold'] else product['selling_price'],
            )
            for r in recent_sales
        ],
    }

    # Get pending POs for this product
    pending_pos = [
        po for po in purchase_orders
        if po['status'] in ('ordered', 'draft')
        and any(item['product_id'] == product_id for item in po['items'])
    ]

    return render_template('inventory/detail.html',
        product=enriched,
        supplier=supplier,
        sales_chart=sales_chart,
        pending_pos=pending_pos,
    )


# Need to import current_app
from flask import current_app