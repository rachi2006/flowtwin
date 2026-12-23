"""Demo data service for FlowTwin - Indian grocery store dataset."""

from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import random

from app.models.product import Product
from app.models.supplier import Supplier
from app.models.sales import SalesRecord
from app.models.purchase_order import PurchaseOrder


class DemoDataService:
    """Provides a complete demo dataset for an Indian grocery store."""

    BUSINESS_NAME = "Sharma's Grocery Store"
    BUSINESS_ID = "demo_business_001"
    BUSINESS_SLUG = 'flowtwin-demo'
    RANDOM_SEED = 20240512

    # Product categories for Indian grocery
    CATEGORIES = [
        'Cooking Essentials',
        'Snacks & Beverages',
        'Personal Care',
        'Household Items',
        'Dairy & Frozen',
        'Staples & Grains',
    ]

    @classmethod
    def get_products(cls) -> List[Dict[str, Any]]:
        """Get demo products for Indian grocery store."""
        return [
            {
                'product_id': 'OIL001',
                'name': 'Sunflower Cooking Oil 1L',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 120.00,
                'selling_price': 150.00,
                'current_stock': 100,
                'reorder_point': 20,
                'safety_stock': 10,
                'avg_daily_demand': 10.0,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'OIL002',
                'name': 'Mustard Oil 1L',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 140.00,
                'selling_price': 175.00,
                'current_stock': 50,
                'reorder_point': 15,
                'safety_stock': 8,
                'avg_daily_demand': 5.0,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'OIL003',
                'name': 'Coconut Oil 500ml',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 180.00,
                'selling_price': 225.00,
                'current_stock': 30,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 3.0,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'RICE001',
                'name': 'Basmati Rice 5kg',
                'category': 'Staples & Grains',
                'supplier_id': 'SUP002',
                'unit_purchase_cost': 450.00,
                'selling_price': 550.00,
                'current_stock': 40,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 4.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'RICE002',
                'name': 'Sona Masoori Rice 10kg',
                'category': 'Staples & Grains',
                'supplier_id': 'SUP002',
                'unit_purchase_cost': 550.00,
                'selling_price': 680.00,
                'current_stock': 25,
                'reorder_point': 8,
                'safety_stock': 4,
                'avg_daily_demand': 2.5,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'DAL001',
                'name': 'Toor Dal 1kg',
                'category': 'Staples & Grains',
                'supplier_id': 'SUP002',
                'unit_purchase_cost': 110.00,
                'selling_price': 140.00,
                'current_stock': 60,
                'reorder_point': 15,
                'safety_stock': 8,
                'avg_daily_demand': 6.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'DAL002',
                'name': 'Moong Dal 1kg',
                'category': 'Staples & Grains',
                'supplier_id': 'SUP002',
                'unit_purchase_cost': 120.00,
                'selling_price': 150.00,
                'current_stock': 45,
                'reorder_point': 12,
                'safety_stock': 6,
                'avg_daily_demand': 4.5,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'SUG001',
                'name': 'White Sugar 1kg',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP003',
                'unit_purchase_cost': 42.00,
                'selling_price': 52.00,
                'current_stock': 80,
                'reorder_point': 20,
                'safety_stock': 10,
                'avg_daily_demand': 8.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'SUG002',
                'name': 'Brown Sugar 500g',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP003',
                'unit_purchase_cost': 55.00,
                'selling_price': 70.00,
                'current_stock': 35,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 2.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'SNK001',
                'name': 'Potato Chips 50g',
                'category': 'Snacks & Beverages',
                'supplier_id': 'SUP004',
                'unit_purchase_cost': 15.00,
                'selling_price': 20.00,
                'current_stock': 200,
                'reorder_point': 50,
                'safety_stock': 25,
                'avg_daily_demand': 25.0,
                'unit_of_measure': 'packets',
            },
            {
                'product_id': 'SNK002',
                'name': 'Namkeen Mix 200g',
                'category': 'Snacks & Beverages',
                'supplier_id': 'SUP004',
                'unit_purchase_cost': 45.00,
                'selling_price': 60.00,
                'current_stock': 80,
                'reorder_point': 20,
                'safety_stock': 10,
                'avg_daily_demand': 8.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'SNK003',
                'name': 'Biscuits Assorted 100g',
                'category': 'Snacks & Beverages',
                'supplier_id': 'SUP004',
                'unit_purchase_cost': 18.00,
                'selling_price': 25.00,
                'current_stock': 150,
                'reorder_point': 40,
                'safety_stock': 20,
                'avg_daily_demand': 15.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'BEV001',
                'name': 'Cola Soft Drink 750ml',
                'category': 'Snacks & Beverages',
                'supplier_id': 'SUP005',
                'unit_purchase_cost': 35.00,
                'selling_price': 45.00,
                'current_stock': 120,
                'reorder_point': 30,
                'safety_stock': 15,
                'avg_daily_demand': 12.0,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'BEV002',
                'name': 'Mango Juice 1L',
                'category': 'Snacks & Beverages',
                'supplier_id': 'SUP005',
                'unit_purchase_cost': 85.00,
                'selling_price': 110.00,
                'current_stock': 60,
                'reorder_point': 15,
                'safety_stock': 8,
                'avg_daily_demand': 5.0,
                'unit_of_measure': 'cartons',
            },
            {
                'product_id': 'BEV003',
                'name': 'Green Tea 25 Bags',
                'category': 'Snacks & Beverages',
                'supplier_id': 'SUP005',
                'unit_purchase_cost': 120.00,
                'selling_price': 160.00,
                'current_stock': 40,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 3.0,
                'unit_of_measure': 'boxes',
            },
            {
                'product_id': 'PC001',
                'name': 'Toothpaste 100g',
                'category': 'Personal Care',
                'supplier_id': 'SUP006',
                'unit_purchase_cost': 45.00,
                'selling_price': 60.00,
                'current_stock': 70,
                'reorder_point': 15,
                'safety_stock': 8,
                'avg_daily_demand': 5.0,
                'unit_of_measure': 'tubes',
            },
            {
                'product_id': 'PC002',
                'name': 'Shampoo 180ml',
                'category': 'Personal Care',
                'supplier_id': 'SUP006',
                'unit_purchase_cost': 85.00,
                'selling_price': 115.00,
                'current_stock': 50,
                'reorder_point': 12,
                'safety_stock': 6,
                'avg_daily_demand': 3.5,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'PC003',
                'name': 'Bath Soap 125g',
                'category': 'Personal Care',
                'supplier_id': 'SUP006',
                'unit_purchase_cost': 25.00,
                'selling_price': 35.00,
                'current_stock': 100,
                'reorder_point': 25,
                'safety_stock': 12,
                'avg_daily_demand': 8.0,
                'unit_of_measure': 'bars',
            },
            {
                'product_id': 'HH001',
                'name': 'Dish Wash Liquid 500ml',
                'category': 'Household Items',
                'supplier_id': 'SUP007',
                'unit_purchase_cost': 65.00,
                'selling_price': 85.00,
                'current_stock': 55,
                'reorder_point': 15,
                'safety_stock': 8,
                'avg_daily_demand': 4.0,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'HH002',
                'name': 'Floor Cleaner 1L',
                'category': 'Household Items',
                'supplier_id': 'SUP007',
                'unit_purchase_cost': 75.00,
                'selling_price': 95.00,
                'current_stock': 40,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 2.5,
                'unit_of_measure': 'bottles',
            },
            {
                'product_id': 'DAI001',
                'name': 'Full Cream Milk 1L',
                'category': 'Dairy & Frozen',
                'supplier_id': 'SUP008',
                'unit_purchase_cost': 52.00,
                'selling_price': 62.00,
                'current_stock': 30,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 15.0,
                'unit_of_measure': 'cartons',
            },
            {
                'product_id': 'DAI002',
                'name': 'Butter 100g',
                'category': 'Dairy & Frozen',
                'supplier_id': 'SUP008',
                'unit_purchase_cost': 48.00,
                'selling_price': 60.00,
                'current_stock': 25,
                'reorder_point': 8,
                'safety_stock': 4,
                'avg_daily_demand': 3.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'DAI003',
                'name': 'Paneer 200g',
                'category': 'Dairy & Frozen',
                'supplier_id': 'SUP008',
                'unit_purchase_cost': 70.00,
                'selling_price': 90.00,
                'current_stock': 20,
                'reorder_point': 6,
                'safety_stock': 3,
                'avg_daily_demand': 2.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'DAI004',
                'name': 'Fresh Curd 500g',
                'category': 'Dairy & Frozen',
                'supplier_id': 'SUP008',
                'unit_purchase_cost': 30.00,
                'selling_price': 40.00,
                'current_stock': 35,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 4.0,
                'unit_of_measure': 'packs',
            },
            {
                'product_id': 'HH003',
                'name': 'Garbage Bags Large',
                'category': 'Household Items',
                'supplier_id': 'SUP007',
                'unit_purchase_cost': 65.00,
                'selling_price': 85.00,
                'current_stock': 45,
                'reorder_point': 12,
                'safety_stock': 6,
                'avg_daily_demand': 3.5,
                'unit_of_measure': 'packs',
            },
        ]

    @classmethod
    def get_suppliers(cls) -> List[Dict[str, Any]]:
        """Get demo suppliers."""
        return [
            {
                'supplier_id': 'SUP001',
                'name': 'Agro Foods Pvt Ltd',
                'contact_person': 'Ramesh Agrawal',
                'email': 'ramesh@agrofoods.in',
                'phone': '+91-9876543210',
                'address': 'Industrial Area, Phase 2, New Delhi',
                'lead_time_days': 3,
                'payment_terms': 'Net 15',
            },
            {
                'supplier_id': 'SUP002',
                'name': 'Grain Masters India',
                'contact_person': 'Priya Sharma',
                'email': 'priya@grainmasters.in',
                'phone': '+91-9876543211',
                'address': 'Food Park, Karnal, Haryana',
                'lead_time_days': 5,
                'payment_terms': 'Net 30',
            },
            {
                'supplier_id': 'SUP003',
                'name': 'Sweet Crystals Ltd',
                'contact_person': 'Amit Patel',
                'email': 'amit@sweetcrystals.in',
                'phone': '+91-9876543212',
                'address': 'Sugar Mill Road, Meerut, UP',
                'lead_time_days': 4,
                'payment_terms': 'Net 30',
            },
            {
                'supplier_id': 'SUP004',
                'name': 'Snack World Distributors',
                'contact_person': 'Neha Singh',
                'email': 'neha@snackworld.in',
                'phone': '+91-9876543213',
                'address': 'Sector 18, Noida, UP',
                'lead_time_days': 2,
                'payment_terms': 'Net 15',
            },
            {
                'supplier_id': 'SUP005',
                'name': 'Beverage Hub Pvt Ltd',
                'contact_person': 'Vikram Malhotra',
                'email': 'vikram@beveragehub.in',
                'phone': '+91-9876543214',
                'address': 'Beverage Park, Sonipat, Haryana',
                'lead_time_days': 3,
                'payment_terms': 'Net 30',
            },
            {
                'supplier_id': 'SUP006',
                'name': 'Personal Care Products Inc',
                'contact_person': 'Deepika Rao',
                'email': 'deepika@pcproducts.in',
                'phone': '+91-9876543215',
                'address': 'Pharma City, Hyderabad, Telangana',
                'lead_time_days': 7,
                'payment_terms': 'Net 45',
            },
            {
                'supplier_id': 'SUP007',
                'name': 'Home Essentials Ltd',
                'contact_person': 'Suresh Kumar',
                'email': 'suresh@homeessentials.in',
                'phone': '+91-9876543216',
                'address': 'Industrial Estate, Pune, Maharashtra',
                'lead_time_days': 5,
                'payment_terms': 'Net 30',
            },
            {
                'supplier_id': 'SUP008',
                'name': 'Fresh Dairy Farms',
                'contact_person': 'Anita Desai',
                'email': 'anita@freshdairy.in',
                'phone': '+91-9876543217',
                'address': 'Dairy Complex, Anand, Gujarat',
                'lead_time_days': 1,
                'payment_terms': 'Net 7',
            },
        ]

    @classmethod
    def get_sales_records(
        cls,
        days: int = 60,
        seed: int = RANDOM_SEED,
        end_date: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Generate historical sales records for the last N days."""
        records = []
        if end_date is None:
            end_date = datetime.now()
        end_date = end_date.replace(hour=0, minute=0, second=0, microsecond=0)
        rng = random.Random(seed)
        products = cls.get_products()

        for product in products:
            product_id = product['product_id']
            avg_demand = product['avg_daily_demand']
            selling_price = product['selling_price']

            for day_offset in range(days):
                date = end_date - timedelta(days=day_offset)

                # Add some realistic variation (±30%)
                variation = rng.uniform(0.7, 1.3)
                # Weekend boost for some categories
                if date.weekday() >= 5 and product['category'] in ['Snacks & Beverages', 'Dairy & Frozen']:
                    variation *= 1.2

                units_sold = max(0, int(round(avg_demand * variation)))

                records.append({
                    'product_id': product_id,
                    'date': date,
                    'units_sold': units_sold,
                    'unit_price': selling_price,
                    'revenue': units_sold * selling_price,
                })

        return records

    @classmethod
    def get_purchase_orders(
        cls,
        as_of: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Get demo purchase orders."""
        if as_of is None:
            as_of = datetime.now()
        today = as_of.replace(hour=0, minute=0, second=0, microsecond=0)
        orders = [
            {
                'order_id': 'PO001',
                'supplier_id': 'SUP001',
                'items': [
                    {'product_id': 'OIL001', 'quantity': 50, 'unit_cost': 120.00},
                    {'product_id': 'OIL002', 'quantity': 30, 'unit_cost': 140.00},
                ],
                'order_date': today - timedelta(days=2),
                'expected_date': today + timedelta(days=1),
                'status': PurchaseOrder.STATUS_ORDERED,
                'notes': 'Regular restock order',
            },
            {
                'order_id': 'PO002',
                'supplier_id': 'SUP002',
                'items': [
                    {'product_id': 'RICE001', 'quantity': 20, 'unit_cost': 450.00},
                    {'product_id': 'DAL001', 'quantity': 40, 'unit_cost': 110.00},
                ],
                'order_date': today - timedelta(days=3),
                'expected_date': today + timedelta(days=2),
                'status': PurchaseOrder.STATUS_ORDERED,
                'notes': 'Monthly staples order',
            },
            {
                'order_id': 'PO003',
                'supplier_id': 'SUP004',
                'items': [
                    {'product_id': 'SNK001', 'quantity': 100, 'unit_cost': 15.00},
                    {'product_id': 'SNK002', 'quantity': 50, 'unit_cost': 45.00},
                ],
                'order_date': today - timedelta(days=1),
                'expected_date': today + timedelta(days=1),
                'status': PurchaseOrder.STATUS_ORDERED,
                'notes': 'Weekend snack restock',
            },
            {
                'order_id': 'PO004',
                'supplier_id': 'SUP008',
                'items': [
                    {'product_id': 'DAI001', 'quantity': 50, 'unit_cost': 52.00},
                    {'product_id': 'DAI002', 'quantity': 20, 'unit_cost': 48.00},
                ],
                'order_date': today,
                'expected_date': today + timedelta(days=1),
                'status': PurchaseOrder.STATUS_ORDERED,
                'notes': 'Daily dairy delivery',
            },
        ]
        for order in orders:
            order['total_cost'] = sum(
                item['quantity'] * item['unit_cost'] for item in order['items']
            )
        return orders

    @classmethod
    def get_all_demo_data(
        cls,
        seed: int = RANDOM_SEED,
        as_of: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Get complete demo dataset with repeatable sales variation and date anchor."""
        if as_of is None:
            as_of = datetime.now()
        as_of = as_of.replace(hour=0, minute=0, second=0, microsecond=0)
        return {
            'business': {
                'name': cls.BUSINESS_NAME,
                'currency': 'INR',
                'locale': 'en-IN',
            },
            'products': cls.get_products(),
            'suppliers': cls.get_suppliers(),
            'sales_records': cls.get_sales_records(60, seed=seed, end_date=as_of),
            'purchase_orders': cls.get_purchase_orders(as_of=as_of),
        }


def create_demo_business_data() -> Dict[str, Any]:
    """Create complete demo data for a new business."""
    return DemoDataService.get_all_demo_data()