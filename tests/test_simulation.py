"""Tests for FlowTwin simulation engine."""

import pytest
from datetime import datetime, timedelta
from app.simulation.engine import SimulationEngine, SimProductState
from app.simulation.replenishment import ReplenishmentPolicy
from app.models.scenario import ScenarioAssumptions, SimulationResult


pytestmark = pytest.mark.unit


def _existing_purchase_order(order_date, expected_date, quantity=5):
    return {
        'order_id': 'PO-BOUNDARY',
        'supplier_id': 'SUP001',
        'items': [{
            'product_id': 'OIL001',
            'quantity': quantity,
            'unit_cost': 120.0,
        }],
        'order_date': order_date,
        'expected_date': expected_date,
        'status': 'ordered',
    }


class TestSimulationEngine:
    """Tests for the core simulation engine."""

    def setup_method(self):
        """Set up test fixtures."""
        self.engine = SimulationEngine()

        # Test product: packaged cooking oil (from worked example)
        self.products = [{
            'product_id': 'OIL001',
            'name': 'Packaged Cooking Oil',
            'category': 'Cooking Essentials',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 120.0,
            'selling_price': 150.0,
            'current_stock': 100,
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10.0,
            'unit_of_measure': 'bottles',
        }]

        self.suppliers = [{
            'supplier_id': 'SUP001',
            'name': 'Test Supplier',
            'lead_time_days': 7,
            'payment_terms': 'Net 30',
        }]

        self.purchase_orders = []  # No incoming deliveries

        self.sales_records = []  # Not used for demand in this test

    def test_five_day_simulation_worked_example(self):
        """Test the 5-day worked acceptance example.

        Product: packaged cooking oil
        Opening inventory: 100 units
        Daily demand: 10 units
        Selling price: ₹150
        Unit purchase cost: ₹120
        No incoming deliveries

        Expected (5 days):
        - Total demand: 50 units
        - Units sold: 50
        - Unmet demand: 0
        - Ending stock: 50 units
        - Revenue: ₹7,500
        - COGS: ₹6,000
        - Gross profit: ₹1,500
        """
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            demand_multiplier=1.0,
            lead_time_multiplier=1.0,
            selling_price_multiplier=1.0,
            purchase_cost_multiplier=1.0,
            safety_stock_multiplier=1.0,
            reorder_point_multiplier=1.0,
            order_quantity_multiplier=1.0,
        )

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        # Verify key results match worked example exactly
        assert result.simulation_horizon == 5
        assert result.total_revenue == 7500.0, f"Expected 7500, got {result.total_revenue}"
        assert result.total_cogs == 6000.0, f"Expected 6000, got {result.total_cogs}"
        assert result.gross_profit == 1500.0, f"Expected 1500, got {result.gross_profit}"
        assert result.ending_stock == 50, f"Expected 50, got {result.ending_stock}"
        assert result.unmet_demand_units == 0, f"Expected 0, got {result.unmet_demand_units}"
        assert result.stockout_days == 0, f"Expected 0, got {result.stockout_days}"

        # Verify product-level results
        product_result = result.product_results['OIL001']
        assert product_result['total_sold'] == 50
        assert product_result['total_unmet'] == 0
        assert product_result['ending_stock'] == 50
        assert product_result['total_revenue'] == 7500.0
        assert product_result['total_cogs'] == 6000.0
        assert product_result['gross_profit'] == 1500.0

    def test_same_inputs_and_start_date_produce_repeatable_results(self):
        inputs = {
            'products': self.products,
            'suppliers': self.suppliers,
            'purchase_orders': [],
            'sales_records': [],
            'assumptions': ScenarioAssumptions(horizon_days=12),
            'start_date': datetime(2025, 1, 1),
        }

        first = self.engine.run_simulation(**inputs).to_dict()
        repeated = self.engine.run_simulation(**inputs).to_dict()

        first.pop('run_at')
        repeated.pop('run_at')
        assert first == repeated

    def test_changing_demand_assumption_changes_simulation_results(self):
        fixed_inputs = {
            'products': self.products,
            'suppliers': self.suppliers,
            'purchase_orders': [],
            'sales_records': [],
            'start_date': datetime(2025, 1, 1),
        }

        baseline = self.engine.run_simulation(
            **fixed_inputs,
            assumptions=ScenarioAssumptions(horizon_days=5),
        )
        higher_demand = self.engine.run_simulation(
            **fixed_inputs,
            assumptions=ScenarioAssumptions(horizon_days=5, demand_multiplier=2.0),
        )

        assert higher_demand.total_demand != baseline.total_demand
        assert higher_demand.total_revenue != baseline.total_revenue

    def test_twelve_day_simulation_worked_example(self):
        """Test the 12-day worked acceptance example.

        Same product, 12-day simulation:
        - Total demand: 120 units
        - Units sold: 100 (limited by stock)
        - Unmet demand: 20
        - Ending stock: 0
        - Revenue: ₹15,000
        - COGS: ₹12,000
        - Gross profit: ₹3,000
        """
        assumptions = ScenarioAssumptions(horizon_days=12)

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        assert result.simulation_horizon == 12
        assert result.total_revenue == 15000.0, f"Expected 15000, got {result.total_revenue}"
        assert result.total_cogs == 12000.0, f"Expected 12000, got {result.total_cogs}"
        assert result.gross_profit == 3000.0, f"Expected 3000, got {result.gross_profit}"
        assert result.ending_stock == 0, f"Expected 0, got {result.ending_stock}"
        assert result.unmet_demand_units == 20, f"Expected 20, got {result.unmet_demand_units}"
        assert result.stockout_days == 2, f"Expected 2 (days 11-12), got {result.stockout_days}"

        product_result = result.product_results['OIL001']
        assert product_result['total_sold'] == 100
        assert product_result['total_unmet'] == 20
        assert product_result['ending_stock'] == 0

    def test_zero_demand(self):
        """Test simulation with zero demand."""
        products = [{
            **self.products[0],
            'avg_daily_demand': 0.0,
            'current_stock': 100,
        }]

        assumptions = ScenarioAssumptions(horizon_days=10)

        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        assert result.total_revenue == 0.0
        assert result.total_cogs == 0.0
        assert result.gross_profit == 0.0
        assert result.unmet_demand_units == 0
        assert result.ending_stock == 100  # Stock unchanged
        assert result.demand_fulfillment_rate == 0.0  # 0/0 = 0 by our convention

    def test_zero_initial_stock(self):
        """Test simulation starting with zero stock."""
        products = [{
            **self.products[0],
            'current_stock': 0,
        }]

        assumptions = ScenarioAssumptions(horizon_days=5)

        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        assert result.total_revenue == 0.0
        assert result.unmet_demand_units == 50  # 5 days * 10 demand
        assert result.ending_stock == 0
        assert result.demand_fulfillment_rate == 0.0

    def test_supplier_receipts_during_simulation(self):
        """Test that incoming purchase orders are received during simulation."""
        purchase_orders = [{
            'order_id': 'PO001',
            'supplier_id': 'SUP001',
            'items': [{'product_id': 'OIL001', 'quantity': 50, 'unit_cost': 120.0}],
            'order_date': datetime.now(),
            'expected_date': datetime.now(),  # Arrives day 1
            'status': 'ordered',
        }]

        assumptions = ScenarioAssumptions(horizon_days=5)

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        # Starting stock 100 + 50 received = 150 available
        # 5 days * 10 demand = 50 sold
        # Ending = 100
        assert result.ending_stock == 100
        assert result.total_revenue == 7500.0
        assert result.unmet_demand_units == 0
        assert result.purchasing_expenditure == 50 * 120.0
        assert result.purchase_commitments == 0.0
        assert result.ending_inventory_value == 12000.0

    @pytest.mark.parametrize(
        ('expected_date', 'expected_arrival_day'),
        [('2025-01-01', 1), ('2025-01-02', 2), ('2025-01-03', 3)],
    )
    def test_existing_order_arrivals_use_inclusive_horizon_days(
        self, expected_date, expected_arrival_day
    ):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'avg_daily_demand': 0,
            'reorder_point': 0,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[_existing_purchase_order('2024-12-31', expected_date)],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=3),
            start_date=datetime(2025, 1, 1),
        )

        assert [
            day['total_purchasing'] for day in result.daily_results
        ] == [
            600.0 if day == expected_arrival_day else 0.0
            for day in range(1, 4)
        ]
        assert [
            day['ending_stock'] for day in result.daily_results
        ] == [
            5 if day >= expected_arrival_day else 0
            for day in range(1, 4)
        ]
        assert result.purchasing_expenditure == 600.0
        assert result.purchase_commitments == 0.0

    def test_overdue_order_is_received_and_paid_on_first_simulation_day(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'avg_daily_demand': 0,
            'reorder_point': 0,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[_existing_purchase_order('2024-02-20', '2024-02-29')],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=2),
            start_date=datetime(2024, 3, 1),
        )

        assert result.daily_results[0]['date'] == '2024-03-01'
        assert result.daily_results[0]['total_purchasing'] == 600.0
        assert result.daily_results[1]['total_purchasing'] == 0.0
        assert result.ending_stock == 5

    def test_after_horizon_order_remains_pending_without_in_horizon_receipt(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'reorder_point': 20,
            'safety_stock': 0,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[_existing_purchase_order(
                '2025-01-01',
                '2025-01-04',
                quantity=200,
            )],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=3),
            start_date=datetime(2025, 1, 1),
        )

        assert [day['total_purchasing'] for day in result.daily_results] == [0.0, 0.0, 0.0]
        assert [day['ending_stock'] for day in result.daily_results] == [0, 0, 0]
        assert [day['total_unmet'] for day in result.daily_results] == [10, 10, 10]
        assert [day['purchase_commitments'] for day in result.daily_results] == [0.0, 0.0, 0.0]
        assert result.purchasing_expenditure == 0.0
        assert result.purchase_commitments == 0.0
        assert result.unmet_demand_units == 30

    def test_missing_expected_date_uses_order_date_plus_lead_time(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'avg_daily_demand': 0,
            'reorder_point': 0,
        }]
        order = _existing_purchase_order('2025-01-01', None)
        result = self.engine.run_simulation(
            products=products,
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 1}],
            purchase_orders=[order],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=2),
            start_date=datetime(2025, 1, 1),
        )

        assert [day['total_purchasing'] for day in result.daily_results] == [0.0, 600.0]
        assert [day['ending_stock'] for day in result.daily_results] == [0, 5]

    @pytest.mark.parametrize(
        ('start_date', 'expected_date'),
        [
            (datetime(2024, 2, 28), '2024-02-29'),
            (datetime(2025, 12, 31), '2026-01-01'),
        ],
    )
    def test_arrival_dates_cross_leap_day_and_year_boundary(self, start_date, expected_date):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'avg_daily_demand': 0,
            'reorder_point': 0,
        }]
        order_date = (start_date - timedelta(days=1)).date().isoformat()
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[_existing_purchase_order(order_date, expected_date)],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=2),
            start_date=start_date,
        )

        assert [day['date'] for day in result.daily_results] == [
            start_date.strftime('%Y-%m-%d'),
            expected_date,
        ]
        assert result.daily_results[1]['total_purchasing'] == 600.0

    def test_offset_aware_arrival_timestamp_is_compared_in_utc(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'avg_daily_demand': 0,
            'reorder_point': 0,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[_existing_purchase_order(
                '2024-12-31',
                '2025-01-02T00:30:00+02:00',
            )],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
            start_date=datetime.fromisoformat('2025-01-01T02:00:00+02:00'),
        )

        assert result.daily_results[0]['date'] == '2025-01-01'
        assert result.daily_results[0]['total_purchasing'] == 600.0
        assert result.ending_stock == 5

    def test_simulated_order_is_committed_at_placement_and_paid_once_on_receipt(self):
        products = [{
            **self.products[0],
            'current_stock': 15,
            'reorder_point': 20,
            'safety_stock': 10,
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 1}]
        result = self.engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=2),
            start_date=datetime(2025, 1, 1),
        )

        # Day 1 places one 155-unit order at ₹120; day 2 receives it without paying again.
        assert result.purchase_commitments == 155 * 120.0
        assert result.purchasing_expenditure == 155 * 120.0
        assert [day['total_purchasing'] for day in result.daily_results] == [0.0, 155 * 120.0]
        assert [day['purchase_commitments'] for day in result.daily_results] == [155 * 120.0, 0.0]
        assert [day['net_cash_flow'] for day in result.daily_results] == [1500.0, -17100.0]
        assert result.peak_funding_requirement == 17100.0
        assert result.total_revenue == 2 * 10 * 150.0
        assert result.total_cogs == 2 * 10 * 120.0
        assert result.gross_profit == result.total_revenue - result.total_cogs
        assert result.ending_stock == 150
        assert result.ending_inventory_value == 150 * 120.0

    def test_zero_day_replenishment_arrives_once_after_same_day_demand(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'reorder_point': 20,
            'safety_stock': 10,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 0}],
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=3),
            start_date=datetime(2025, 1, 1),
        )

        order_value = 150 * 120.0
        assert [day['total_demand'] for day in result.daily_results] == [10, 10, 10]
        assert [day['total_unmet'] for day in result.daily_results] == [10, 0, 0]
        assert [day['total_purchasing'] for day in result.daily_results] == [order_value, 0.0, 0.0]
        assert [day['purchase_commitments'] for day in result.daily_results] == [order_value, 0.0, 0.0]
        assert [day['ending_stock'] for day in result.daily_results] == [150, 140, 130]
        assert [day['net_cash_flow'] for day in result.daily_results] == [
            -order_value, 1500.0, 1500.0,
        ]
        assert result.purchase_commitments == order_value
        assert result.purchasing_expenditure == order_value
        assert result.total_sold == 20
        assert result.unmet_demand_units == 10
        assert result.stockout_days == 1
        assert result.ending_inventory_value == 130 * 120.0
        assert result.peak_funding_requirement == order_value

    def test_existing_order_arrival_is_received_before_same_day_demand(self):
        products = [{
            **self.products[0],
            'current_stock': 1,
            'reorder_point': 0,
            'safety_stock': 0,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[{
                'order_id': 'PO-SAME-DAY',
                'supplier_id': 'SUP001',
                'items': [{
                    'product_id': 'OIL001',
                    'quantity': 10,
                    'unit_cost': 120.0,
                }],
                'order_date': datetime(2024, 12, 31),
                'expected_date': datetime(2025, 1, 1),
                'status': 'ordered',
            }],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
            start_date=datetime(2025, 1, 1),
        )

        assert result.daily_results[0]['total_sold'] == 10
        assert result.daily_results[0]['total_unmet'] == 0
        assert result.daily_results[0]['total_purchasing'] == 10 * 120.0
        assert result.daily_results[0]['purchase_commitments'] == 0.0
        assert result.ending_stock == 1
        assert result.stockout_days == 0

    def test_longer_lead_time_order_arrives_on_scheduled_day(self):
        products = [{
            **self.products[0],
            'current_stock': 15,
            'reorder_point': 20,
            'safety_stock': 10,
        }]
        result = self.engine.run_simulation(
            products=products,
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 3}],
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=4),
            start_date=datetime(2025, 1, 1),
        )

        order_value = 175 * 120.0
        assert [day['total_purchasing'] for day in result.daily_results] == [
            0.0, 0.0, 0.0, order_value,
        ]
        assert [day['purchase_commitments'] for day in result.daily_results] == [
            order_value, 0.0, 0.0, 0.0,
        ]
        assert [day['ending_stock'] for day in result.daily_results] == [5, 0, 0, 165]
        assert result.purchasing_expenditure == order_value
        assert result.purchase_commitments == order_value

    def test_multiple_receipts_use_weighted_average_cogs_and_pay_each_order_once(self):
        products = [{
            **self.products[0],
            'unit_purchase_cost': 10.0,
            'selling_price': 30.0,
            'current_stock': 2,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 1.0,
        }]
        purchase_orders = [
            {
                'order_id': 'PO001',
                'supplier_id': 'SUP001',
                'items': [{'product_id': 'OIL001', 'quantity': 3, 'unit_cost': 20.0}],
                'order_date': datetime(2025, 1, 1),
                'expected_date': datetime(2025, 1, 2),
                'status': 'ordered',
            },
            {
                'order_id': 'PO002',
                'supplier_id': 'SUP001',
                'items': [{'product_id': 'OIL001', 'quantity': 2, 'unit_cost': 5.0}],
                'order_date': datetime(2025, 1, 1),
                'expected_date': datetime(2025, 1, 2),
                'status': 'ordered',
            },
        ]
        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=purchase_orders,
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=2),
            start_date=datetime(2025, 1, 1),
        )

        # Hand calculation: opening value ₹20; day 1 leaves ₹10;
        # receipts add ₹60 + ₹10, so day 2 average cost is ₹80 / 6 units.
        assert result.total_cogs == pytest.approx(10.0 + 80.0 / 6.0)
        assert result.total_revenue == 60.0
        assert result.gross_profit == pytest.approx(60.0 - 10.0 - 80.0 / 6.0)
        assert result.ending_stock == 5
        assert result.ending_inventory_value == pytest.approx(5.0 * 80.0 / 6.0)
        assert result.purchasing_expenditure == 3 * 20.0 + 2 * 5.0
        assert result.purchase_commitments == 0.0
        assert result.peak_funding_requirement == 40.0
        assert result.daily_results[1]['ending_inventory_value'] == pytest.approx(5.0 * 80.0 / 6.0)
        assert result.daily_results[1]['net_cash_flow'] == -40.0
        assert result.ending_inventory_value == pytest.approx(
            2 * 10.0 + 3 * 20.0 + 2 * 5.0 - result.total_cogs
        )

    def test_draft_purchase_order_is_not_treated_as_placed(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'avg_daily_demand': 0.0,
        }]
        purchase_orders = [{
            'order_id': 'DRAFT001',
            'supplier_id': 'SUP001',
            'items': [{'product_id': 'OIL001', 'quantity': 5, 'unit_cost': 120.0}],
            'order_date': datetime(2025, 1, 1),
            'expected_date': datetime(2025, 1, 1),
            'status': 'draft',
        }]

        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=purchase_orders,
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
            start_date=datetime(2025, 1, 1),
        )

        assert result.ending_stock == 0
        assert result.purchase_commitments == 0.0
        assert result.purchasing_expenditure == 0.0
        assert result.ending_inventory_value == 0.0

    def test_purchase_accounting_comparisons_use_the_same_financial_definitions(self):
        from app.routes.api import calculate_comparison as api_comparison
        from app.routes.scenarios import calculate_comparison as page_comparison

        products = [{
            **self.products[0],
            'current_stock': 15,
            'reorder_point': 20,
            'safety_stock': 10,
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 1}]
        baseline = self.engine.run_simulation(
            products, suppliers, [], [],
            ScenarioAssumptions(horizon_days=1),
            start_date=datetime(2025, 1, 1),
        ).to_dict()
        alternative = self.engine.run_simulation(
            products, suppliers, [], [],
            ScenarioAssumptions(horizon_days=1, purchase_cost_multiplier=1.1),
            start_date=datetime(2025, 1, 1),
        ).to_dict()

        api_diff = api_comparison(baseline, alternative)
        page_diff = page_comparison(baseline, alternative)
        for metric in ('purchasing_expenditure', 'purchase_commitments'):
            expected_diff = alternative[metric] - baseline[metric]
            assert api_diff[metric]['diff'] == expected_diff
            assert page_diff[metric]['diff'] == expected_diff
        assert baseline['purchasing_expenditure'] == alternative['purchasing_expenditure'] == 0.0
        assert baseline['purchase_commitments'] != alternative['purchase_commitments']

    def test_purchase_commitments_survive_result_serialization(self):
        result = SimulationResult(purchase_commitments=123.45)

        restored = SimulationResult.from_dict(result.to_dict())

        assert restored.purchase_commitments == 123.45
        assert SimulationResult.from_dict({}).purchase_commitments == 0.0

    def test_lead_time_scheduling(self):
        """Test that orders are scheduled with correct lead time."""
        # Product with lead time 3 days, reorder point 20
        products = [{
            **self.products[0],
            'current_stock': 25,
            'reorder_point': 20,
            'safety_stock': 5,
        }]

        suppliers = [{
            'supplier_id': 'SUP001',
            'name': 'Fast Supplier',
            'lead_time_days': 3,  # 3-day lead time
        }]

        assumptions = ScenarioAssumptions(horizon_days=10)

        result = self.engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=[],
            sales_records=[],
            assumptions=assumptions,
        )

        # Day 1: stock 25 -> sell 10 -> end 15 (below reorder 20, place order)
        # Day 2: stock 15 -> sell 10 -> end 5
        # Day 3: stock 5 -> sell 5 -> end 0, unmet 5
        # Day 4: order arrives (placed day 1, lead time 3) -> stock 50+ -> sell 10
        # Check that order was placed and received
        assert result.purchasing_expenditure > 0

    def test_demand_multiplier(self):
        """Test demand multiplier scenario."""
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            demand_multiplier=2.0,  # Double demand
        )

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        # 5 days * 20 demand = 100 total demand
        # Stock 100 -> sell 100 -> end 0
        assert result.total_revenue == 15000.0  # 100 * 150
        assert result.unmet_demand_units == 0

    def test_selling_price_multiplier(self):
        """Test selling price multiplier affects revenue."""
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            selling_price_multiplier=1.2,  # 20% price increase
        )

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        # Price = 150 * 1.2 = 180
        # Revenue = 50 * 180 = 9000
        assert result.total_revenue == 9000.0
        # COGS unchanged at purchase cost basis
        assert result.total_cogs == 6000.0
        assert result.gross_profit == 3000.0

    def test_purchase_cost_multiplier(self):
        """Test purchase cost multiplier affects COGS."""
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            purchase_cost_multiplier=1.1,  # 10% cost increase
        )

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        # The multiplier affects future orders, not the cost of opening inventory.
        assert result.total_cogs == 6000.0
        assert result.gross_profit == 1500.0  # 7500 - 6000
        assert result.ending_inventory_value == 50 * 120.0

    def test_demand_spike(self):
        """Test one-time demand spike."""
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            demand_spike_days={3: 3.0},  # 3x demand on day 3
        )

        result = self.engine.run_simulation(
            products=self.products,
            suppliers=self.suppliers,
            purchase_orders=self.purchase_orders,
            sales_records=self.sales_records,
            assumptions=assumptions,
        )

        # Day 1: 10, Day 2: 10, Day 3: 30, Day 4: 10, Day 5: 10 = 70 total demand
        # Stock 100 -> sell 70 -> end 30
        assert result.total_demand == 70
        assert result.total_sold == 70
        assert result.ending_stock == 30
        assert result.unmet_demand_units == 0

    def test_replenishment_orders(self):
        """Test that replenishment orders are placed when inventory position <= reorder point."""
        products = [{
            **self.products[0],
            'current_stock': 15,  # Below reorder point (20)
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10.0,
        }]

        suppliers = [{
            'supplier_id': 'SUP001',
            'name': 'Test Supplier',
            'lead_time_days': 2,
        }]

        assumptions = ScenarioAssumptions(horizon_days=5)

        result = self.engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=[],
            sales_records=[],
            assumptions=assumptions,
        )

        # Should have placed at least one order
        assert result.purchasing_expenditure > 0

    def test_no_duplicate_replenishment_orders(self):
        """Test that duplicate replenishment orders are not placed."""
        products = [{
            **self.products[0],
            'current_stock': 5,
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10.0,
        }]

        suppliers = [{
            'supplier_id': 'SUP001',
            'name': 'Test Supplier',
            'lead_time_days': 1,
        }]

        assumptions = ScenarioAssumptions(horizon_days=5)

        result = self.engine.run_simulation(
            products=products,
            suppliers=suppliers,
            purchase_orders=[],
            sales_records=[],
            assumptions=assumptions,
        )

        # Demand is 10/day; the day-1 order raises inventory position above the
        # reorder point and arrives on day 2. No second order is needed.
        order_value = 160 * self.products[0]['unit_purchase_cost']
        assert result.purchase_commitments == order_value
        assert [day['purchase_commitments'] for day in result.daily_results] == [
            order_value, 0, 0, 0, 0,
        ]

    def test_lost_sales_and_inventory_balance_when_demand_exceeds_stock(self):
        products = [{
            **self.products[0],
            'current_stock': 3,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 5,
        }]

        result = self.engine.run_simulation(
            products=products,
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 1}],
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
        )
        product = result.product_results['OIL001']
        day = result.daily_results[0]

        assert (product['opening_stock'], product['total_sold'], product['total_unmet']) == (
            3, 3, 2,
        )
        assert product['ending_stock'] == 0
        assert product['stockout_days'] == result.stockout_days == 1
        assert day['total_demand'] == 5
        assert day['total_sold'] == 3
        assert day['total_unmet'] == 2
        assert day['ending_stock'] == 0
        assert day['on_order'] == product['on_order'] == 75
        assert product['opening_stock'] == product['total_sold'] + product['ending_stock']
        assert product['ending_stock'] >= 0

    def test_fully_served_sell_through_is_not_a_stockout(self):
        products = [{
            **self.products[0],
            'current_stock': 5,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 5,
        }]

        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
        )

        assert result.product_results['OIL001']['ending_stock'] == 0
        assert result.product_results['OIL001']['total_unmet'] == 0
        assert result.product_results['OIL001']['stockout_days'] == 0
        assert result.stockout_days == 0
        assert result.daily_results[0]['stockout_products'] == 0

    def test_zero_stock_with_demand_records_lost_sales_without_negative_inventory(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 6,
        }]

        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
        )

        product = result.product_results['OIL001']
        assert product['total_sold'] == 0
        assert product['total_unmet'] == 6
        assert product['ending_stock'] == 0
        assert product['stockout_days'] == 1
        assert result.daily_results[0]['ending_stock'] == 0

    def test_negative_opening_stock_is_rejected(self):
        products = [{**self.products[0], 'current_stock': -1}]

        with pytest.raises(ValueError, match='Current stock'):
            self.engine.run_simulation(
                products=products,
                suppliers=self.suppliers,
                purchase_orders=[],
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=1),
            )

    def test_negative_supplier_lead_time_is_rejected(self):
        with pytest.raises(ValueError, match='Supplier lead time'):
            self.engine.run_simulation(
                products=self.products,
                suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': -1}],
                purchase_orders=[],
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=1),
            )

    def test_supplier_lead_time_over_ten_years_is_rejected(self):
        with pytest.raises(ValueError, match='between 0 and 3650'):
            self.engine.run_simulation(
                products=self.products,
                suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 3651}],
                purchase_orders=[],
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=1),
            )

    def test_unknown_supplier_and_purchase_order_product_are_rejected(self):
        with pytest.raises(ValueError, match='unknown supplier'):
            self.engine.run_simulation(
                products=[{**self.products[0], 'supplier_id': 'MISSING'}],
                suppliers=self.suppliers,
                purchase_orders=[],
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=1),
            )

        purchase_order = _existing_purchase_order(
            datetime(2026, 1, 1),
            datetime(2026, 1, 2),
        )
        purchase_order['items'][0]['product_id'] = 'MISSING'
        with pytest.raises(ValueError, match='unknown product'):
            self.engine.run_simulation(
                products=self.products,
                suppliers=self.suppliers,
                purchase_orders=[purchase_order],
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=1),
            )

    def test_ordered_purchase_quantity_must_be_positive_whole_units(self):
        purchase_orders = [{
            'order_id': 'PO-INVALID',
            'supplier_id': 'SUP001',
            'items': [{
                'product_id': 'OIL001',
                'quantity': -1,
                'unit_cost': 120,
            }],
            'order_date': datetime(2026, 1, 1),
            'expected_date': datetime(2026, 1, 2),
            'status': 'ordered',
        }]

        with pytest.raises(ValueError, match='positive whole numbers'):
            self.engine.run_simulation(
                products=self.products,
                suppliers=self.suppliers,
                purchase_orders=purchase_orders,
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=1),
            )

    def test_multiple_outstanding_orders_reduce_on_order_as_each_arrives(self):
        products = [{
            **self.products[0],
            'current_stock': 0,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 0,
        }]
        purchase_orders = [
            {
                'order_id': f'PO-{day}',
                'supplier_id': 'SUP001',
                'items': [{
                    'product_id': 'OIL001',
                    'quantity': 5,
                    'unit_cost': 120,
                }],
                'order_date': datetime(2026, 1, 1),
                'expected_date': datetime(2026, 1, day),
                'status': 'ordered',
            }
            for day in (2, 3)
        ]

        result = self.engine.run_simulation(
            products=products,
            suppliers=self.suppliers,
            purchase_orders=purchase_orders,
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=3),
            start_date=datetime(2026, 1, 1),
        )

        assert [day['ending_stock'] for day in result.daily_results] == [0, 5, 10]
        assert [day['on_order'] for day in result.daily_results] == [10, 5, 0]
        assert [day['total_purchasing'] for day in result.daily_results] == [0, 600, 600]
        assert result.product_results['OIL001']['on_order'] == 0
        assert result.ending_stock == 10

    def test_delivery_is_available_before_high_demand_and_new_orders_stay_on_order(self):
        products = [{
            **self.products[0],
            'current_stock': 2,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 10,
        }]
        purchase_orders = [{
            'order_id': 'PO-DAY-1',
            'supplier_id': 'SUP001',
            'items': [{
                'product_id': 'OIL001',
                'quantity': 6,
                'unit_cost': 120,
            }],
            'order_date': datetime(2026, 1, 1),
            'expected_date': datetime(2026, 1, 1),
            'status': 'ordered',
        }]

        result = self.engine.run_simulation(
            products=products,
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 7}],
            purchase_orders=purchase_orders,
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
            start_date=datetime(2026, 1, 1),
        )

        product = result.product_results['OIL001']
        day = result.daily_results[0]
        assert (day['total_sold'], day['total_unmet'], day['ending_stock']) == (8, 2, 0)
        assert day['total_purchasing'] == 6 * 120
        assert day['purchase_commitments'] == 210 * 120
        assert day['on_order'] == product['on_order'] == 210
        assert product['opening_stock'] + 6 == product['total_sold'] + product['ending_stock']
        assert product['stockout_days'] == result.stockout_days == 1

    def test_lead_time_and_reorder_point_changes_have_explainable_effects(self):
        product = {
            **self.products[0],
            'current_stock': 5,
            'reorder_point': 5,
            'safety_stock': 0,
            'avg_daily_demand': 5,
        }

        results = {
            lead_time: self.engine.run_simulation(
                products=[product],
                suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': lead_time}],
                purchase_orders=[],
                sales_records=[],
                assumptions=ScenarioAssumptions(horizon_days=5),
            )
            for lead_time in (1, 3)
        }
        fast, slow = results[1], results[3]
        assert fast.purchase_commitments == 75 * 120
        assert slow.purchase_commitments == 85 * 120
        assert fast.unmet_demand_units == 0
        assert slow.unmet_demand_units == 10
        assert fast.stockout_days == 0
        assert slow.stockout_days == 2

        lower_trigger = self.engine.run_simulation(
            products=[{**product, 'current_stock': 10, 'avg_daily_demand': 1,
                       'reorder_point': 0}],
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 1}],
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
        )
        higher_trigger = self.engine.run_simulation(
            products=[{**product, 'current_stock': 10, 'avg_daily_demand': 1,
                       'reorder_point': 10}],
            suppliers=[{'supplier_id': 'SUP001', 'lead_time_days': 1}],
            purchase_orders=[],
            sales_records=[],
            assumptions=ScenarioAssumptions(horizon_days=1),
        )
        assert lower_trigger.purchase_commitments == 0
        assert higher_trigger.purchase_commitments == 6 * 120


class TestReplenishmentPolicy:
    """Tests for replenishment policies."""

    def setup_method(self):
        self.policy = ReplenishmentPolicy(review_period_days=14)

    def test_calculate_reorder_point(self):
        """Test reorder point calculation."""
        state = SimProductState(
            product_id='TEST',
            name='Test',
            category='Test',
            supplier_id='SUP001',
            unit_purchase_cost=100,
            selling_price=150,
            current_stock=50,
            reorder_point=20,
            safety_stock=10,
            avg_daily_demand=10,
            lead_time_days=3,
        )
        state.adjusted_demand = 10
        state.adjusted_lead_time = 3
        state.adjusted_safety_stock = 10

        rop = self.policy.calculate_reorder_point(state)
        # demand * lead_time + safety_stock = 10 * 3 + 10 = 40
        assert rop == 40

    def test_calculate_order_quantity(self):
        """Test order quantity calculation."""
        state = SimProductState(
            product_id='TEST',
            name='Test',
            category='Test',
            supplier_id='SUP001',
            unit_purchase_cost=100,
            selling_price=150,
            current_stock=10,
            reorder_point=40,
            safety_stock=10,
            avg_daily_demand=10,
            lead_time_days=3,
        )
        state.adjusted_demand = 10
        state.adjusted_lead_time = 3
        state.adjusted_safety_stock = 10
        state.adjusted_order_qty_multiplier = 1.0

        # Inventory position = 10 (on hand) + 0 (on order) = 10
        # Reorder point = 40
        # Target = demand * (lead_time + review_period) + safety_stock
        #       = 10 * (3 + 14) + 10 = 180
        # Order qty = 180 - 10 = 170
        inventory_position = 10
        order_qty = self.policy.calculate_order_quantity(state, inventory_position, 1.0)

        assert order_qty == 170

    def test_no_order_when_above_reorder_point(self):
        """Test no order placed when inventory position > reorder point."""
        state = SimProductState(
            product_id='TEST',
            name='Test',
            category='Test',
            supplier_id='SUP001',
            unit_purchase_cost=100,
            selling_price=150,
            current_stock=50,
            reorder_point=20,
            safety_stock=10,
            avg_daily_demand=10,
            lead_time_days=3,
        )
        state.adjusted_demand = 10
        state.adjusted_lead_time = 3
        state.adjusted_safety_stock = 10
        state.adjusted_order_qty_multiplier = 1.0

        # Inventory position well above reorder point
        inventory_position = 50
        order_qty = self.policy.calculate_order_quantity(state, inventory_position, 1.0)

        assert order_qty == 0

    def test_zero_demand_no_order(self):
        """Test no order placed for zero demand products."""
        state = SimProductState(
            product_id='TEST',
            name='Test',
            category='Test',
            supplier_id='SUP001',
            unit_purchase_cost=100,
            selling_price=150,
            current_stock=0,
            reorder_point=0,
            safety_stock=0,
            avg_daily_demand=0,
            lead_time_days=3,
        )
        state.adjusted_demand = 0
        state.adjusted_lead_time = 3
        state.adjusted_safety_stock = 0
        state.adjusted_order_qty_multiplier = 1.0

        inventory_position = 0
        order_qty = self.policy.calculate_order_quantity(state, inventory_position, 1.0)

        assert order_qty == 0


class TestFinancialCalculations:
    """Tests for financial calculations in simulation."""

    def test_revenue_calculation(self):
        """Test revenue = units_sold * selling_price."""
        engine = SimulationEngine()
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 200,
            'current_stock': 100,
            'reorder_point': 10,
            'safety_stock': 5,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        assumptions = ScenarioAssumptions(horizon_days=5)

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        # 5 days * 10 demand = 50 sold * 200 price = 10000
        assert result.total_revenue == 10000.0

    def test_cogs_calculation(self):
        """Test opening stock COGS uses its recorded unit cost."""
        engine = SimulationEngine()
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 200,
            'current_stock': 100,
            'reorder_point': 10,
            'safety_stock': 5,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        assumptions = ScenarioAssumptions(horizon_days=5, purchase_cost_multiplier=1.2)

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        # A purchase cost scenario adjustment does not revalue opening inventory.
        assert result.total_cogs == 5000.0
        assert result.ending_inventory_value == 50 * 100.0

    def test_gross_profit_calculation(self):
        """Test gross profit = revenue - COGS."""
        engine = SimulationEngine()
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 200,
            'current_stock': 100,
            'reorder_point': 10,
            'safety_stock': 5,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        assumptions = ScenarioAssumptions(horizon_days=5)

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        assert result.gross_profit == result.total_revenue - result.total_cogs
        assert result.gross_profit == 10000.0 - 5000.0  # 50 * 200 - 50 * 100 = 5000

    def test_demand_fulfillment_rate(self):
        """Test demand fulfillment rate calculation."""
        engine = SimulationEngine()
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 200,
            'current_stock': 30,  # Only 30 units
            'reorder_point': 10,
            'safety_stock': 5,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        assumptions = ScenarioAssumptions(horizon_days=5)  # 50 demand

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        # 30 sold / 50 demand = 60%
        assert result.demand_fulfillment_rate == 0.6
        assert result.unmet_demand_units == 20


class TestEdgeCases:
    """Tests for edge cases and boundary conditions."""

    def test_multiple_products(self):
        """Test simulation with multiple products."""
        engine = SimulationEngine()
        products = [
            {
                'product_id': 'A',
                'name': 'Product A',
                'category': 'Cat',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 100,
                'selling_price': 150,
                'current_stock': 100,
                'reorder_point': 20,
                'safety_stock': 10,
                'avg_daily_demand': 10,
                'unit_of_measure': 'units',
            },
            {
                'product_id': 'B',
                'name': 'Product B',
                'category': 'Cat',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 200,
                'selling_price': 300,
                'current_stock': 50,
                'reorder_point': 10,
                'safety_stock': 5,
                'avg_daily_demand': 5,
                'unit_of_measure': 'units',
            },
        ]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        assumptions = ScenarioAssumptions(horizon_days=5)

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        # Product A: 50 demand, 100 stock -> 50 sold, 50 ending
        # Product B: 25 demand, 50 stock -> 25 sold, 25 ending
        assert result.total_revenue == 50*150 + 25*300  # 7500 + 7500 = 15000
        assert result.ending_stock == 75  # 50 + 25

    def test_identical_baseline_scenarios(self):
        """Test that two identical baseline scenarios produce identical results."""
        engine = SimulationEngine()
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 150,
            'current_stock': 100,
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        assumptions = ScenarioAssumptions(horizon_days=10)

        result1 = engine.run_simulation(products, suppliers, [], [], assumptions)
        result2 = engine.run_simulation(products, suppliers, [], [], assumptions)

        assert result1.total_revenue == result2.total_revenue
        assert result1.total_cogs == result2.total_cogs
        assert result1.gross_profit == result2.gross_profit
        assert result1.ending_stock == result2.ending_stock
        assert result1.unmet_demand_units == result2.unmet_demand_units

    def test_negative_price_elasticity(self):
        """Test elastic demand with price increase reduces demand."""
        engine = SimulationEngine()
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 150,
            'current_stock': 100,
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]
        # 20% price increase with elasticity -0.5 -> about 8.7% demand decrease.
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            selling_price_multiplier=1.2,
            demand_mode='elastic',
            price_elasticity=-0.5,
        )

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        # Rounded demand is 9 per day * 5 = 45 total.
        # Stock 100 -> sell 45 -> end 55
        assert result.total_sold == 45
        assert result.ending_stock == 55

    @pytest.mark.parametrize(
        ('price_multiplier', 'elasticity', 'expected_daily_demand'),
        [
            (1.2, -0.5, 9),
            (0.8, -0.5, 11),
            (1.0, -0.5, 10),
            (1.2, 0, 10),
            (1.2, -1, 8),
            (1.2, 0.5, 11),
        ],
    )
    def test_constant_price_elasticity_response(
        self, price_multiplier, elasticity, expected_daily_demand
    ):
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 1,
            'selling_price': 100,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        result = SimulationEngine().run_simulation(
            products,
            [{'supplier_id': 'SUP001', 'lead_time_days': 7}],
            [],
            [],
            ScenarioAssumptions(
                horizon_days=1,
                selling_price_multiplier=price_multiplier,
                demand_mode='elastic',
                price_elasticity=elasticity,
            ),
        )

        assert result.total_demand == expected_daily_demand
        assert result.total_sold == expected_daily_demand

    def test_high_price_with_negative_elasticity_never_produces_negative_demand(self):
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 1,
            'selling_price': 100,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        result = SimulationEngine().run_simulation(
            products,
            [{'supplier_id': 'SUP001', 'lead_time_days': 7}],
            [],
            [],
            ScenarioAssumptions(
                horizon_days=1,
                selling_price_multiplier=100,
                demand_mode='elastic',
                price_elasticity=-10,
            ),
        )

        assert result.total_demand == 0
        assert result.total_sold == 0

    @pytest.mark.parametrize(
        ('selling_price', 'price_multiplier', 'demand_mode'),
        [
            (0, 1, 'elastic'),
            (100, 0, 'elastic'),
            (-1, 1, 'fixed'),
            (100, -1, 'fixed'),
            (float('nan'), 1, 'fixed'),
        ],
    )
    def test_invalid_prices_are_rejected(
        self, selling_price, price_multiplier, demand_mode
    ):
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 1,
            'selling_price': selling_price,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        with pytest.raises(ValueError):
            SimulationEngine().run_simulation(
                products,
                [{'supplier_id': 'SUP001', 'lead_time_days': 7}],
                [],
                [],
                ScenarioAssumptions(
                    horizon_days=1,
                    selling_price_multiplier=price_multiplier,
                    demand_mode=demand_mode,
                ),
            )

    def test_fixed_demand_allows_zero_price_for_free_products(self):
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 1,
            'selling_price': 0,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        result = SimulationEngine().run_simulation(
            products,
            [{'supplier_id': 'SUP001', 'lead_time_days': 7}],
            [],
            [],
            ScenarioAssumptions(horizon_days=1),
        )

        assert result.total_demand == 10
        assert result.total_revenue == 0

    def test_negative_baseline_demand_is_rejected(self):
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 1,
            'selling_price': 100,
            'current_stock': 100,
            'reorder_point': 0,
            'safety_stock': 0,
            'avg_daily_demand': -1,
            'unit_of_measure': 'units',
        }]

        with pytest.raises(ValueError, match='Average daily demand'):
            SimulationEngine().run_simulation(
                products,
                [{'supplier_id': 'SUP001', 'lead_time_days': 7}],
                [],
                [],
                ScenarioAssumptions(horizon_days=1),
            )

    def test_invalid_inputs(self):
        """Test handling of invalid inputs."""
        engine = SimulationEngine()

        # Zero horizon
        assumptions = ScenarioAssumptions(horizon_days=0)
        products = [{
            'product_id': 'TEST',
            'name': 'Test',
            'category': 'Test',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100,
            'selling_price': 150,
            'current_stock': 100,
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10,
            'unit_of_measure': 'units',
        }]
        suppliers = [{'supplier_id': 'SUP001', 'lead_time_days': 7}]

        with pytest.raises(ValueError, match='Horizon must be between 1 and 365'):
            engine.run_simulation(products, suppliers, [], [], assumptions)


if __name__ == '__main__':
    pytest.main([__file__, '-v'])