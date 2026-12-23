"""Load business-scoped records in the shape used by inventory workflows."""

from bson import ObjectId
from flask import current_app
from flask_login import current_user

from app.extensions import mongo
from app.services.demo_data import DemoDataService


class BusinessAccessError(Exception):
    """Raised when the current user has no authorized business."""


class BusinessDataUnavailable(Exception):
    """Raised when business data cannot be loaded from MongoDB."""


class BusinessDataService:
    """Resolve the current user's data without mixing demo and tenant records."""

    @staticmethod
    def is_demo_session():
        return (
            current_app.config.get('DEMO_MODE_ENABLED', False)
            and current_user.is_authenticated
            and current_user.get_id() == 'demo-user'
        )

    @classmethod
    def require_current_business(cls, for_import=False):
        if mongo.db is None:
            raise BusinessDataUnavailable('MongoDB is not configured.')
        if not current_user.is_authenticated or not current_user.business_id:
            raise BusinessAccessError('An authorized business account is required.')

        try:
            business_id = ObjectId(current_user.business_id)
        except (TypeError, ValueError):
            raise BusinessAccessError('The account has no valid business association.')

        business = mongo.db.businesses.find_one({
            '_id': business_id,
            'is_active': {'$ne': False},
        })
        if business is None:
            raise BusinessAccessError('The business is unavailable.')

        owner_id = business.get('owner_id')
        user_id = current_user.get_id()
        if current_user.role == 'owner' and owner_id and str(owner_id) != user_id:
            raise BusinessAccessError('The account is not authorized for this business.')
        if current_user.role not in {'owner', 'manager', 'viewer'}:
            raise BusinessAccessError('The account role is not authorized.')
        if for_import and current_user.role not in {'owner', 'manager'}:
            raise BusinessAccessError('This account is not allowed to import business data.')

        return business_id, business

    @classmethod
    def require_mutation_access(cls):
        """Require an owner or manager before mutating private business data."""
        business_id, business = cls.require_current_business()
        if current_user.role not in {'owner', 'manager'}:
            raise BusinessAccessError('This account is not allowed to modify business data.')
        return business_id, business

    @classmethod
    def get_current_data(cls):
        if cls.is_demo_session():
            return DemoDataService.get_all_demo_data()

        business_id, business = cls.require_current_business()
        database = mongo.db
        query = {'business_id': business_id}
        suppliers = list(database.suppliers.find(query))
        products = list(database.products.find(query))
        sales_records = list(database.sales_records.find(query))
        purchase_orders = list(database.purchase_orders.find(query))

        supplier_ids = {str(item['_id']): item['supplier_id'] for item in suppliers}
        product_ids = {str(item['_id']): item['product_id'] for item in products}

        normalized_suppliers = [{
            'supplier_id': item['supplier_id'],
            'name': item['name'],
            'lead_time_days': item.get('lead_time_days', 7),
            'contact_person': item.get('contact_person', ''),
            'email': item.get('email', ''),
            'phone': item.get('phone', ''),
            'address': item.get('address', ''),
            'payment_terms': item.get('payment_terms', 'Net 30'),
            'is_active': item.get('is_active', True),
        } for item in suppliers]
        normalized_products = [
            {
                'product_id': item['product_id'],
                'name': item['name'],
                'category': item['category'],
                'supplier_id': supplier_ids.get(
                    str(item.get('supplier_id')), str(item.get('supplier_id', ''))
                ),
                'unit_purchase_cost': item['unit_purchase_cost'],
                'selling_price': item['selling_price'],
                'current_stock': item['current_stock'],
                'reorder_point': item['reorder_point'],
                'safety_stock': item.get('safety_stock', 0),
                'avg_daily_demand': item.get('avg_daily_demand', 0),
                'unit_of_measure': item.get('unit_of_measure', 'units'),
            }
            for item in products
        ]
        normalized_sales = [
            {
                'date': item['date'],
                'product_id': product_ids.get(
                    str(item.get('product_id')), str(item.get('product_id', ''))
                ),
                'units_sold': item['units_sold'],
                'unit_price': item.get('unit_price', 0),
                'revenue': item.get('revenue', 0),
            }
            for item in sales_records
        ]
        normalized_orders = []
        for order in purchase_orders:
            normalized_orders.append({
                'order_id': order['order_id'],
                'supplier_id': supplier_ids.get(
                    str(order.get('supplier_id')),
                    str(order.get('supplier_id', '')),
                ),
                'order_date': order.get('order_date'),
                'expected_date': order.get('expected_date'),
                'status': order['status'],
                'notes': order.get('notes', ''),
                'items': [
                    {
                        'product_id': product_ids.get(
                            str(item.get('product_id')),
                            str(item.get('product_id', '')),
                        ),
                        'quantity': item['quantity'],
                        'unit_cost': item['unit_cost'],
                    }
                    for item in order.get('items', [])
                ],
            })

        return {
            'business': {
                'name': business['name'],
                'currency': business.get('currency', 'INR'),
                'locale': business.get('locale', 'en-IN'),
            },
            'products': normalized_products,
            'suppliers': normalized_suppliers,
            'sales_records': normalized_sales,
            'purchase_orders': normalized_orders,
        }
