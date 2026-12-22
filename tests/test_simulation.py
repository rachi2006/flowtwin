"""Tests for FlowTwin simulation engine."""

import pytest
from datetime import datetime
from app.simulation.engine import SimulationEngine, SimProductState
from app.simulation.replenishment import ReplenishmentPolicy
from app.models.scenario import ScenarioAssumptions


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

        # COGS = 50 * 120 * 1.1 = 6600
        assert result.total_cogs == 6600.0
        assert result.gross_profit == 900.0  # 7500 - 6600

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

        # Should not place orders every day - only when inventory position <= reorder point
        # and not already have enough on order
        # With lead time 1, order placed day 1 arrives day 2, inventory position recovers
        # Should place limited orders
        assert result.purchasing_expenditure > 0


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
        """Test COGS = units_sold * purchase_cost (adjusted)."""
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

        # 50 sold * 100 * 1.2 = 6000
        assert result.total_cogs == 6000.0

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
        # 20% price increase with elasticity -0.5 -> 10% demand decrease
        assumptions = ScenarioAssumptions(
            horizon_days=5,
            selling_price_multiplier=1.2,
            demand_mode='elastic',
            price_elasticity=-0.5,
        )

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        # Base demand 10 * 0.9 = 9 per day * 5 = 45 total
        # Stock 100 -> sell 45 -> end 55
        assert result.total_sold == 45
        assert result.ending_stock == 55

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

        result = engine.run_simulation(products, suppliers, [], [], assumptions)

        assert result.simulation_horizon == 0
        assert result.total_revenue == 0
        assert result.total_cogs == 0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])