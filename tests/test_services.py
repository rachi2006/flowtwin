"""Tests for FlowTwin services."""

import random
import pytest
from datetime import datetime, timedelta
from app.services.inventory import InventoryService
from app.services.import_service import ImportService, ImportError
from app.services.demo_data import DemoDataService


pytestmark = pytest.mark.unit


class TestInventoryService:
    """Tests for inventory calculations."""

    def setup_method(self):
        self.products = [
            {
                'product_id': 'TEST001',
                'name': 'Test Product 1',
                'category': 'Category A',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 100.0,
                'selling_price': 150.0,
                'current_stock': 50,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 5.0,
                'unit_of_measure': 'units',
            },
            {
                'product_id': 'TEST002',
                'name': 'Test Product 2',
                'category': 'Category B',
                'supplier_id': 'SUP002',
                'unit_purchase_cost': 200.0,
                'selling_price': 300.0,
                'current_stock': 0,
                'reorder_point': 5,
                'safety_stock': 2,
                'avg_daily_demand': 2.0,
                'unit_of_measure': 'units',
            },
            {
                'product_id': 'TEST003',
                'name': 'Test Product 3',
                'category': 'Category A',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 50.0,
                'selling_price': 80.0,
                'current_stock': 200,
                'reorder_point': 50,
                'safety_stock': 25,
                'avg_daily_demand': 10.0,
                'unit_of_measure': 'units',
            },
        ]

        self.suppliers = [
            {
                'supplier_id': 'SUP001',
                'name': 'Supplier One',
                'lead_time_days': 7,
            },
            {
                'supplier_id': 'SUP002',
                'name': 'Supplier Two',
                'lead_time_days': 14,
            },
        ]

        self.sales_records = [
            {'product_id': 'TEST001', 'date': datetime.now() - timedelta(days=i), 'units_sold': 5, 'revenue': 750.0}
            for i in range(30)
        ] + [
            {'product_id': 'TEST002', 'date': datetime.now() - timedelta(days=i), 'units_sold': 2, 'revenue': 600.0}
            for i in range(30)
        ] + [
            {'product_id': 'TEST003', 'date': datetime.now() - timedelta(days=i), 'units_sold': 10, 'revenue': 800.0}
            for i in range(30)
        ]

        self.purchase_orders = [
            {
                'order_id': 'PO001',
                'supplier_id': 'SUP001',
                'items': [{'product_id': 'TEST001', 'quantity': 100, 'unit_cost': 100.0}],
                'status': 'ordered',
                'expected_date': datetime.now() + timedelta(days=3),
            },
            {
                'order_id': 'PO002',
                'supplier_id': 'SUP002',
                'items': [{'product_id': 'TEST002', 'quantity': 50, 'unit_cost': 200.0}],
                'status': 'received',
                'expected_date': datetime.now() - timedelta(days=1),
            },
        ]

    def test_calculate_total_units(self):
        """Test total units calculation."""
        total = InventoryService.calculate_total_units(self.products)
        assert total == 250  # 50 + 0 + 200

    def test_calculate_inventory_value(self):
        """Test inventory value at purchase cost."""
        value = InventoryService.calculate_inventory_value(self.products)
        expected = 50 * 100 + 0 * 200 + 200 * 50  # 5000 + 0 + 10000 = 15000
        assert value == expected

    def test_calculate_stock_coverage(self):
        """Test stock coverage in days."""
        assert InventoryService.calculate_stock_coverage(100, 10.0) == 10.0
        assert InventoryService.calculate_stock_coverage(50, 5.0) == 10.0
        assert InventoryService.calculate_stock_coverage(100, 0) == float('inf')

    def test_calculate_reorder_point(self):
        """Test reorder point calculation."""
        # demand * lead_time + safety_stock
        rop = InventoryService.calculate_reorder_point(10.0, 7, 5)
        assert rop == 75  # 10 * 7 + 5

        rop = InventoryService.calculate_reorder_point(5.0, 14, 10)
        assert rop == 80  # 5 * 14 + 10

    def test_calculate_suggested_reorder_qty(self):
        """Test suggested reorder quantity."""
        # target = demand * (lead_time + review_period) + safety_stock
        # review_period defaults to 14
        qty = InventoryService.calculate_suggested_reorder_qty(
            avg_daily_demand=10.0,
            current_stock=50,
            safety_stock=5,
            lead_time_days=7,
        )
        # target = 10 * (7 + 14) + 5 = 215
        # qty = 215 - 50 = 165
        assert qty == 165

        # No order needed if stock above target
        qty = InventoryService.calculate_suggested_reorder_qty(
            avg_daily_demand=10.0,
            current_stock=300,
            safety_stock=5,
            lead_time_days=7,
        )
        assert qty == 0

        # Zero demand -> no order
        qty = InventoryService.calculate_suggested_reorder_qty(
            avg_daily_demand=0,
            current_stock=0,
            safety_stock=5,
            lead_time_days=7,
        )
        assert qty == 0

    def test_determine_risk_status(self):
        """Test risk status determination."""
        # Out of stock
        assert InventoryService.determine_risk_status(0, 10, 0, 10) == 'out_of_stock'
        assert InventoryService.determine_risk_status(-5, 10, 0, 10) == 'out_of_stock'

        # Critical (at or below reorder point)
        assert InventoryService.determine_risk_status(10, 10, 1.0, 10) == 'critical'
        assert InventoryService.determine_risk_status(5, 10, 0.5, 10) == 'critical'

        # Low (coverage <= 10 days)
        assert InventoryService.determine_risk_status(70, 10, 7.0, 10) == 'low'
        assert InventoryService.determine_risk_status(50, 10, 5.0, 10) == 'low'
        assert InventoryService.determine_risk_status(100, 10, 10.0, 10) == 'low'

        # Medium (coverage <= 14 days)
        assert InventoryService.determine_risk_status(140, 10, 14.0, 10) == 'medium'

        # Healthy (coverage > 14 days)
        assert InventoryService.determine_risk_status(200, 10, 20.0, 10) == 'healthy'

    def test_get_products_below_reorder(self):
        """Test getting products below reorder point."""
        below = InventoryService.get_products_below_reorder(self.products)
        assert len(below) == 1
        assert below[0]['product_id'] == 'TEST002'  # 0 stock <= 5 reorder

    def test_get_products_at_risk(self):
        """Test getting products at risk (coverage <= 14 days)."""
        at_risk = InventoryService.get_products_at_risk(self.products)
        # TEST001: coverage = 50/5 = 10 days -> at risk
        # TEST002: coverage = 0/2 = 0 days -> at risk (but also out of stock)
        # TEST003: coverage = 200/10 = 20 days -> healthy
        assert len(at_risk) == 2
        product_ids = {p['product_id'] for p in at_risk}
        assert product_ids == {'TEST001', 'TEST002'}

    def test_get_out_of_stock(self):
        """Test getting out of stock products."""
        oos = InventoryService.get_out_of_stock(self.products)
        assert len(oos) == 1
        assert oos[0]['product_id'] == 'TEST002'

    def test_enrich_products_with_metrics(self):
        """Test product enrichment with calculated metrics."""
        enriched = InventoryService.enrich_products_with_metrics(
            self.products, self.suppliers, self.sales_records, self.purchase_orders
        )

        assert len(enriched) == 3

        # Check TEST001
        p1 = next(p for p in enriched if p['product_id'] == 'TEST001')
        assert p1['supplier_name'] == 'Supplier One'
        assert p1['supplier_lead_time'] == 7
        assert p1['avg_daily_demand'] == 5.0  # From sales records
        assert p1['stock_coverage_days'] == 10.0  # 50/5
        assert p1['calculated_reorder_point'] == 40  # 5*7 + 5
        assert p1['suggested_reorder_qty'] == 60  # 5*(7+14)+5 - 50
        assert p1['incoming_qty'] == 100  # From PO
        assert p1['risk_status'] == 'low'  # 10 days coverage
        assert p1['inventory_value'] == 5000.0

        # Check TEST002
        p2 = next(p for p in enriched if p['product_id'] == 'TEST002')
        assert p2['supplier_name'] == 'Supplier Two'
        assert p2['supplier_lead_time'] == 14
        assert p2['incoming_qty'] == 0  # PO received, not pending

        # Check TEST003
        p3 = next(p for p in enriched if p['product_id'] == 'TEST003')
        assert p3['risk_status'] == 'healthy'  # 20 days coverage

    def test_calculate_revenue_and_profit(self):
        """Test revenue and profit calculation for a period."""
        financials = InventoryService.calculate_revenue_and_profit(
            self.sales_records, self.products, 30
        )

        # 30 days * (5*150 + 2*300 + 10*80) = 30 * (750 + 600 + 800) = 30 * 2150 = 64500
        assert financials['revenue'] == 64500.0

        # COGS = 30 * (5*100 + 2*200 + 10*50) = 30 * (500 + 400 + 500) = 30 * 1400 = 42000
        assert financials['cogs'] == 42000.0

        assert financials['gross_profit'] == 22500.0
        assert financials['period_days'] == 30

    def test_get_daily_sales_chart_data(self):
        """Test daily sales chart data generation."""
        chart_data = InventoryService.get_daily_sales_chart_data(
            self.sales_records, self.products, 7
        )

        assert len(chart_data['labels']) == 8  # 7 days + today? Actually 7 days back from max date
        assert len(chart_data['revenue']) == len(chart_data['labels'])
        assert len(chart_data['units']) == len(chart_data['labels'])
        assert len(chart_data['cogs']) == len(chart_data['labels'])
        assert len(chart_data['profit']) == len(chart_data['labels'])

    def test_get_inventory_chart_data(self):
        """Test inventory chart data."""
        chart_data = InventoryService.get_inventory_chart_data(self.products)

        assert len(chart_data['labels']) == 3
        assert len(chart_data['stock_values']) == 3
        assert len(chart_data['stock_units']) == 3
        # Sorted by inventory value descending
        assert chart_data['stock_values'][0] == 10000  # TEST003: 200*50
        assert chart_data['stock_values'][1] == 5000   # TEST001: 50*100
        assert chart_data['stock_values'][2] == 0      # TEST002: 0*200

    def test_get_category_breakdown(self):
        """Test category breakdown."""
        breakdown = InventoryService.get_category_breakdown(self.products)

        assert len(breakdown['categories']) == 2
        assert 'Category A' in breakdown['categories']
        assert 'Category B' in breakdown['categories']

        # Category A: TEST001 (5000) + TEST003 (10000) = 15000 value, 250 units, 2 products
        # Category B: TEST002 (0) = 0 value, 0 units, 1 product
        cat_a_idx = breakdown['categories'].index('Category A')
        assert breakdown['values'][cat_a_idx] == 15000
        assert breakdown['units'][cat_a_idx] == 250
        assert breakdown['counts'][cat_a_idx] == 2

    def test_get_supplier_breakdown(self):
        """Test supplier breakdown."""
        breakdown = InventoryService.get_supplier_breakdown(self.products, self.suppliers)

        assert len(breakdown['suppliers']) == 2
        assert 'SUP001' in breakdown['suppliers']
        assert 'SUP002' in breakdown['suppliers']

        # SUP001: TEST001 + TEST003 = 250 units, 15000 value, 2 products
        # SUP002: TEST002 = 0 units, 0 value, 1 product
        sup1_idx = breakdown['suppliers'].index('SUP001')
        assert breakdown['units'][sup1_idx] == 250
        assert breakdown['values'][sup1_idx] == 15000
        assert breakdown['product_counts'][sup1_idx] == 2

    def test_get_risk_distribution(self):
        """Test risk distribution."""
        enriched = InventoryService.enrich_products_with_metrics(
            self.products, self.suppliers, self.sales_records, self.purchase_orders
        )
        dist = InventoryService.get_risk_distribution(enriched)

        assert dist['low'] == 1  # TEST001
        assert dist['out_of_stock'] == 1  # TEST002
        assert dist['healthy'] == 1  # TEST003

    def test_get_pending_purchase_orders(self):
        """Test pending purchase orders."""
        pending = InventoryService.get_pending_purchase_orders(self.purchase_orders)

        assert len(pending) == 1
        assert pending[0]['order_id'] == 'PO001'
        assert pending[0]['status'] == 'ordered'


class TestImportService:
    """Tests for data import validation."""

    def setup_method(self):
        self.import_service = ImportService(business_id='test_business')
        self.existing_products = [
            {'product_id': 'EXIST001', 'name': 'Existing Product', 'supplier_id': 'SUP001'},
        ]
        self.existing_suppliers = [
            {'supplier_id': 'SUP001', 'name': 'Existing Supplier'},
        ]

    def test_validate_valid_product_row(self):
        """Test validation of valid product row."""
        row = {
            'product_id': 'NEW001',
            'name': 'New Product',
            'category': 'Test Category',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '100.0',
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
            'safety_stock': '5',
            'avg_daily_demand': '5.0',
            'unit_of_measure': 'units',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(p['product_id'] for p in self.existing_products),
            set(s['supplier_id'] for s in self.existing_suppliers),
            set(),
        )

        assert len(errors) == 0
        assert validated['product_id'] == 'NEW001'
        assert validated['unit_purchase_cost'] == 100.0
        assert validated['selling_price'] == 150.0
        assert validated['current_stock'] == 50

    def test_validate_missing_required_field(self):
        """Test validation fails for missing required field."""
        row = {
            'product_id': 'NEW001',
            'name': 'New Product',
            # Missing category
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '100.0',
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), set(), set(),
        )

        assert len(errors) == 1
        assert errors[0].field == 'category'
        assert 'Required field is missing' in errors[0].message

    def test_validate_invalid_numeric(self):
        """Test validation fails for invalid numeric values."""
        row = {
            'product_id': 'NEW001',
            'name': 'New Product',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 'not_a_number',
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), set(), set(),
        )

        assert len(errors) >= 1
        assert any(e.field == 'unit_purchase_cost' for e in errors)

    def test_validate_negative_values(self):
        """Test validation fails for negative values where not allowed."""
        row = {
            'product_id': 'NEW001',
            'name': 'New Product',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '-100.0',  # Negative not allowed
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), set(), set(),
        )

        assert len(errors) >= 1
        assert any('must be >=' in e.message for e in errors)

    def test_validate_duplicate_product_id_in_import(self):
        """Test duplicate detection within import."""
        row1 = {
            'product_id': 'DUP001',
            'name': 'Product 1',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '100.0',
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
        }
        row2 = {
            'product_id': 'DUP001',  # Duplicate
            'name': 'Product 2',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '200.0',
            'selling_price': '250.0',
            'current_stock': '30',
            'reorder_point': '5',
        }

        seen = set()
        validated1, errors1 = self.import_service._validate_row(
            row1, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), {'SUP001'}, seen,
        )
        validated2, errors2 = self.import_service._validate_row(
            row2, 2, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), {'SUP001'}, seen,
        )

        assert len(errors1) == 0
        assert len(errors2) == 1
        assert 'Duplicate product_id in import' in errors2[0].message

    def test_validate_existing_product_id(self):
        """Test detection of existing product IDs."""
        row = {
            'product_id': 'EXIST001',  # Already exists
            'name': 'New Product',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '100.0',
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
        }

        existing_pids = {'EXIST001'}
        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            existing_pids, {'SUP001'}, set(),
        )

        assert len(errors) == 1
        assert 'already exists' in errors[0].message

    def test_validate_missing_supplier_reference(self):
        """Test validation fails for missing supplier reference."""
        row = {
            'product_id': 'NEW001',
            'name': 'New Product',
            'category': 'Test',
            'supplier_id': 'NONEXISTENT',  # Doesn't exist
            'unit_purchase_cost': '100.0',
            'selling_price': '150.0',
            'current_stock': '50',
            'reorder_point': '10',
        }

        existing_sids = {'SUP001'}
        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), existing_sids, set(),
        )

        assert len(errors) == 1
        assert 'Supplier not found' in errors[0].message

    def test_validate_selling_price_below_cost(self):
        """Test validation warns when selling price < purchase cost."""
        row = {
            'product_id': 'NEW001',
            'name': 'New Product',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': '200.0',
            'selling_price': '150.0',  # Below cost
            'current_stock': '50',
            'reorder_point': '10',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PRODUCT_COLUMNS, 'products',
            set(), {'SUP001'}, set(),
        )

        assert len(errors) == 1
        assert 'Selling price' in errors[0].message
        assert 'below purchase cost' in errors[0].message

    def test_validate_date_parsing(self):
        """Test date parsing with various formats."""
        valid_dates = [
            '2024-01-15',
            '15/01/2024',
            '15-01-2024',
            '01/15/2024',
            '2024/01/15',
        ]

        for date_str in valid_dates:
            row = {
                'product_id': 'NEW001',
                'date': date_str,
                'units_sold': '10',
            }
            validated, errors = self.import_service._validate_row(
                row, 1, self.import_service.SALES_COLUMNS, 'sales',
                {'NEW001'}, set(), set(),
            )
            assert len(errors) == 0, f"Failed to parse {date_str}: {errors}"
            assert isinstance(validated['date'], datetime)

        # Invalid date
        row = {
            'product_id': 'NEW001',
            'date': 'not-a-date',
            'units_sold': '10',
        }
        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.SALES_COLUMNS, 'sales',
            {'NEW001'}, set(), set(),
        )
        assert len(errors) == 1
        assert 'Invalid date format' in errors[0].message

    def test_validate_supplier_email(self):
        """Test supplier email validation."""
        row = {
            'supplier_id': 'SUP002',
            'name': 'New Supplier',
            'email': 'invalid-email',  # Invalid format
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.SUPPLIER_COLUMNS, 'suppliers',
            set(), set(), set(),
        )

        assert len(errors) == 1
        assert 'Invalid email format' in errors[0].message

    def test_validate_sales_product_reference(self):
        """Test sales record product reference validation."""
        row = {
            'product_id': 'NONEXISTENT',  # Doesn't exist
            'date': '2024-01-15',
            'units_sold': '10',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.SALES_COLUMNS, 'sales',
            {'EXIST001'}, set(), set(),
        )

        assert len(errors) == 1
        assert 'Product not found' in errors[0].message

    def test_validate_purchase_order_references(self):
        """Test purchase order supplier and product references."""
        row = {
            'order_id': 'PO001',
            'supplier_id': 'NONEXISTENT',
            'product_id': 'ALSO_MISSING',
            'quantity': '10',
            'unit_cost': '100.0',
            'order_date': '2024-01-15',
        }

        validated, errors = self.import_service._validate_row(
            row, 1, self.import_service.PURCHASE_ORDER_COLUMNS, 'purchase_orders',
            {'EXIST001'}, {'SUP001'}, set(),
        )

        assert len(errors) >= 2  # Both supplier and product missing
        fields = {e.field for e in errors}
        assert 'supplier_id' in fields
        assert 'product_id' in fields

    def test_parse_csv(self):
        """Test CSV parsing."""
        csv_content = b'''product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point
TEST001,Test Product,Category A,SUP001,100.0,150.0,50,10
TEST002,Another Product,Category B,SUP002,200.0,300.0,30,5
'''

        rows, errors = self.import_service.parse_file(csv_content, 'products.csv')

        assert len(errors) == 0
        assert len(rows) == 2
        assert rows[0]['product_id'] == 'TEST001'
        assert rows[1]['product_id'] == 'TEST002'
        assert rows[0]['_row_num'] == 2
        assert rows[1]['_row_num'] == 3

    def test_parse_file_rejects_empty_malformed_and_mislabeled_files(self):
        empty_rows, empty_errors = self.import_service.parse_file(
            b'', 'suppliers.csv', 'suppliers'
        )
        malformed_rows, malformed_errors = self.import_service.parse_file(
            b'supplier_id,name\nSUP002,"unfinished',
            'suppliers.csv',
            'suppliers',
        )
        mislabeled_rows, mislabeled_errors = self.import_service.parse_file(
            b'supplier_id,name\nSUP002,New Supplier\n',
            'not_a_workbook.xlsx',
            'suppliers',
        )

        assert empty_rows == []
        assert 'empty' in empty_errors[0].lower()
        assert malformed_rows == []
        assert 'malformed' in malformed_errors[0].lower()
        assert mislabeled_rows == []
        assert 'valid xlsx' in mislabeled_errors[0].lower()

    def test_parse_file_rejects_bad_headers_and_unexpected_encoding(self):
        duplicate_headers = self.import_service.parse_file(
            b'supplier_id,name,Name\nSUP002,New Supplier,Again\n',
            'suppliers.csv',
            'suppliers',
        )
        missing_headers = self.import_service.parse_file(
            b'supplier_id,email\nSUP002,new@example.test\n',
            'suppliers.csv',
            'suppliers',
        )
        unexpected_encoding = self.import_service.parse_file(
            b'\xff\xfes\x00u\x00p\x00p\x00l\x00i\x00e\x00r\x00_\x00i\x00d\x00',
            'suppliers.csv',
            'suppliers',
        )

        assert duplicate_headers[0] == []
        assert 'duplicate column headers' in duplicate_headers[1][0].lower()
        assert missing_headers[0] == []
        assert 'missing required column' in missing_headers[1][0].lower()
        assert unexpected_encoding[0] == []
        assert 'utf-8' in unexpected_encoding[1][0].lower()

    def test_row_validation_reports_formula_content_and_duplicate_rows(self):
        rows, file_errors = self.import_service.parse_file(
            b'supplier_id,name\n'
            b'SUP002,New Supplier\n'
            b'SUP002,New Supplier\n'
            b'SUP003,=HYPERLINK("https://example.test")\n',
            'suppliers.csv',
            'suppliers',
        )

        result = self.import_service.validate_and_preview(rows, 'suppliers')

        assert file_errors == []
        assert result.accepted == 1
        assert result.rejected == 2
        assert any(
            error.row == 3 and error.field == '_row'
            and 'Duplicate row' in error.message
            for error in result.errors
        )
        assert any(
            error.row == 4 and error.field == 'name'
            and 'formula-like' in error.message.lower()
            for error in result.errors
        )

    def test_duplicate_identifier_is_reported_even_if_first_row_is_invalid(self):
        rows, file_errors = self.import_service.parse_file(
            b'supplier_id,name,email\n'
            b'SUP002,First Supplier,invalid-email\n'
            b'SUP002,Second Supplier,valid@example.test\n',
            'suppliers.csv',
            'suppliers',
        )

        result = self.import_service.validate_and_preview(rows, 'suppliers')

        assert file_errors == []
        assert result.rejected == 2
        assert any(
            error.row == 3 and error.field == 'supplier_id'
            and 'Duplicate supplier_id' in error.message
            for error in result.errors
        )

    def test_parse_file_rejects_unsafe_filename(self):
        rows, errors = self.import_service.parse_file(
            b'supplier_id,name\nSUP002,New Supplier\n',
            '..\\outside\\suppliers.csv',
            'suppliers',
        )

        assert rows == []
        assert 'unsupported file format' in errors[0].lower()

    def test_parse_xlsx_skips_blank_rows_and_rejects_formula_cells(self):
        from io import BytesIO
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(['supplier_id', 'name'])
        sheet.append(['SUP002', 'Valid Supplier'])
        sheet.append([None, None])
        sheet.append(['SUP003', '=1+1'])
        content = BytesIO()
        workbook.save(content)

        rows, file_errors = self.import_service.parse_file(
            content.getvalue(),
            'suppliers.xlsx',
            'suppliers',
        )
        result = self.import_service.validate_and_preview(rows, 'suppliers')

        assert file_errors == []
        assert len(rows) == 2
        assert rows[0]['_row_num'] == 2
        assert rows[1]['_row_num'] == 4
        assert result.accepted == 1
        assert result.rejected == 1
        assert any(
            error.row == 4 and error.field == 'name'
            and 'formula cells are not allowed' in error.message.lower()
            for error in result.errors
        )

    def test_generate_template(self):
        """Test template generation."""
        for entity_type in ['products', 'suppliers', 'sales', 'purchase_orders']:
            content = self.import_service.generate_template(entity_type)
            assert len(content) > 0
            # Should be valid Excel
            assert content[:4] == b'PK\x03\x04'  # ZIP signature for xlsx

    def test_generate_combined_template(self):
        """Test combined template generation."""
        content = self.import_service.generate_combined_template()
        assert len(content) > 0
        assert content[:4] == b'PK\x03\x04'

    def test_parse_combined_template_selects_requested_entity_sheet(self):
        """Test the selected data type chooses the matching combined workbook sheet."""
        content = self.import_service.generate_combined_template()
        rows, errors = self.import_service.parse_file(
            content,
            'combined.xlsx',
            entity_type='suppliers',
        )

        assert errors == []
        assert rows[0]['supplier_id'] == 'SUP001'
        assert 'product_id' not in rows[0]


class TestDemoDataService:
    """Tests for demo data service."""

    def test_get_products(self):
        """Test demo products."""
        products = DemoDataService.get_products()
        assert len(products) > 20  # Should have 25 products
        assert all('product_id' in p for p in products)
        assert all('name' in p for p in products)
        assert all('unit_purchase_cost' in p for p in products)
        assert all('selling_price' in p for p in products)

    def test_get_suppliers(self):
        """Test demo suppliers."""
        suppliers = DemoDataService.get_suppliers()
        assert len(suppliers) == 8
        assert all('supplier_id' in s for s in suppliers)
        assert all('lead_time_days' in s for s in suppliers)

    def test_get_sales_records(self):
        """Test demo sales records."""
        records = DemoDataService.get_sales_records(30)
        assert len(records) > 0
        # 25 products * 30 days = 750 records
        assert len(records) == 750

    def test_sales_generation_is_seeded_and_does_not_change_global_random_state(self):
        end_date = datetime(2025, 1, 1)
        state = random.getstate()

        first = DemoDataService.get_sales_records(30, seed=41, end_date=end_date)
        repeated = DemoDataService.get_sales_records(30, seed=41, end_date=end_date)
        other_seed = DemoDataService.get_sales_records(30, seed=42, end_date=end_date)

        assert random.getstate() == state
        assert first == repeated
        assert [row['units_sold'] for row in first] != [
            row['units_sold'] for row in other_seed
        ]
        assert len({row['units_sold'] for row in first}) > 1

    def test_complete_demo_dataset_uses_one_repeatable_date_anchor(self):
        as_of = datetime(2025, 1, 1)

        first = DemoDataService.get_all_demo_data(seed=41, as_of=as_of)
        repeated = DemoDataService.get_all_demo_data(seed=41, as_of=as_of)

        assert first == repeated
        assert max(row['date'] for row in first['sales_records']) == as_of
        assert first['purchase_orders'] == repeated['purchase_orders']

    def test_get_purchase_orders(self):
        """Test demo purchase orders."""
        pos = DemoDataService.get_purchase_orders()
        assert len(pos) == 4
        assert all('order_id' in po for po in pos)
        assert all('items' in po for po in pos)

    def test_get_all_demo_data(self):
        """Test complete demo dataset."""
        data = DemoDataService.get_all_demo_data()
        assert 'business' in data
        assert 'products' in data
        assert 'suppliers' in data
        assert 'sales_records' in data
        assert 'purchase_orders' in data


if __name__ == '__main__':
    pytest.main([__file__, '-v'])