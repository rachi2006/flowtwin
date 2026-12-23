"""Simulation engine for FlowTwin - deterministic daily event loop."""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from datetime import date, datetime, timedelta, timezone
from copy import deepcopy
import math

from app.models.scenario import ScenarioAssumptions, SimulationResult
from app.models.product import Product
from app.models.supplier import Supplier
from app.models.purchase_order import PurchaseOrder
from app.simulation.replenishment import ReplenishmentPolicy
from app.simulation.state import SimProductState, SimPurchaseOrder, DailyResult
from app.services.simulation_validation import (
    MAX_SIMULATION_OVERRIDE_DAYS,
    validate_simulation_assumptions,
    validate_simulation_collection_sizes,
)


def _calendar_date(value, field_name):
    """Return a date; offset-aware timestamps are interpreted in UTC."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            try:
                value = date.fromisoformat(value)
            except ValueError:
                raise ValueError(f'{field_name} must be an ISO date or datetime.')

    if isinstance(value, datetime):
        if value.utcoffset() is not None:
            value = value.astimezone(timezone.utc)
        return value.date()
    if isinstance(value, date):
        return value
    raise ValueError(f'{field_name} must be a date or datetime.')


@dataclass
class SimProductState:
    """Runtime state of a product during simulation."""
    product_id: str
    name: str
    category: str
    supplier_id: str
    unit_purchase_cost: float
    selling_price: float
    current_stock: int
    reorder_point: int
    safety_stock: int
    avg_daily_demand: float
    lead_time_days: int
    initial_stock: int = field(init=False)
    unit_of_measure: str = 'units'

    # Scenario-adjusted values (computed at start)
    adjusted_demand: float = 0.0
    adjusted_purchase_cost: float = 0.0
    adjusted_selling_price: float = 0.0
    adjusted_reorder_point: int = 0
    adjusted_safety_stock: int = 0
    adjusted_lead_time: int = 0
    adjusted_order_qty_multiplier: float = 1.0

    # Runtime tracking
    on_order: int = 0  # Units ordered but not yet received
    total_sold: int = 0
    total_unmet: int = 0
    total_revenue: float = 0.0
    total_cogs: float = 0.0
    daily_stockouts: int = 0
    inventory_value: float = 0.0

    def __post_init__(self):
        self.initial_stock = self.current_stock


@dataclass
class SimPurchaseOrder:
    """Purchase order in simulation."""
    order_id: str
    supplier_id: str
    product_id: str
    quantity: int
    unit_cost: float
    order_date: int  # Simulation day
    expected_arrival_day: int
    status: str = 'ordered'  # 'ordered', 'received', 'cancelled'


@dataclass
class DailyResult:
    """Results for a single simulation day."""
    day: int
    date: datetime
    total_demand: int = 0
    total_sold: int = 0
    total_unmet: int = 0
    total_revenue: float = 0.0
    total_cogs: float = 0.0
    total_purchasing: float = 0.0
    ending_stock: int = 0
    ending_inventory_value: float = 0.0
    stockout_products: int = 0
    product_details: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    purchase_commitments: float = 0.0
    net_cash_flow: float = 0.0


class SimulationEngine:
    """
    Deterministic simulation engine for inventory scenarios.

    Daily event order (consistent across all scenarios):
    1. Receive incoming purchase orders (add to available inventory)
    2. Determine demand for each product (with scenario adjustments)
    3. Calculate fulfilled demand and unmet demand (lost sales)
    4. Calculate revenue and COGS
    5. Calculate ending inventory
    6. Evaluate replenishment policy for each product
    7. Schedule qualifying purchase orders according to supplier lead time
    8. Record daily results and update state
    """

    METHODOLOGY_VERSION = '1.1.0'

    def __init__(self, seed: Optional[int] = None):
        self.seed = seed
        self.replenishment = ReplenishmentPolicy()

    def run_simulation(
        self,
        products: List[Dict[str, Any]],
        suppliers: List[Dict[str, Any]],
        purchase_orders: List[Dict[str, Any]],
        sales_records: List[Dict[str, Any]],
        assumptions: ScenarioAssumptions,
        start_date: Optional[datetime] = None,
        demand_forecasts: Optional[Dict[str, float]] = None,
    ) -> SimulationResult:
        """
        Run a complete simulation with the given assumptions.

        Args:
            products: List of product dictionaries
            suppliers: List of supplier dictionaries
            purchase_orders: List of existing purchase order dictionaries
            sales_records: Historical sales records (not used to derive demand here)
            assumptions: Scenario assumptions
            start_date: Simulation start date (defaults to today)
            demand_forecasts: Optional product_id-to-units/day mapping that overrides
                configured avg_daily_demand for this run only.

        Returns:
            SimulationResult with all metrics and time series
        """
        if start_date is None:
            start_date = datetime.now()
        start_date = datetime.combine(
            _calendar_date(start_date, 'Simulation start date'),
            datetime.min.time(),
        )

        if not isinstance(assumptions, ScenarioAssumptions):
            raise ValueError('Assumptions must be a valid simulation object.')
        assumptions = validate_simulation_assumptions(assumptions.to_dict())
        validate_simulation_collection_sizes(
            products,
            suppliers,
            purchase_orders,
            sales_records,
            horizon_days=assumptions.horizon_days,
        )
        horizon = assumptions.horizon_days

        # Build lookups
        supplier_lookup = {}
        for supplier in suppliers:
            if not isinstance(supplier, dict):
                raise ValueError('Each supplier must be an object.')
            supplier_id = supplier.get('supplier_id')
            if not isinstance(supplier_id, str) or not supplier_id.strip():
                raise ValueError('Each supplier needs a supplier_id.')
            if supplier_id in supplier_lookup:
                raise ValueError(f'Duplicate supplier_id: {supplier_id}.')
            supplier_lookup[supplier_id] = supplier

        for product in products:
            if not isinstance(product, dict):
                raise ValueError('Each product must be an object.')
            required_fields = {
                'product_id', 'name', 'category', 'supplier_id',
                'unit_purchase_cost', 'selling_price', 'current_stock',
                'reorder_point', 'safety_stock',
            }
            missing_fields = required_fields - set(product)
            if missing_fields:
                raise ValueError(
                    f"Product is missing required field: {sorted(missing_fields)[0]}."
                )
            product_id = product['product_id']
            if not isinstance(product_id, str) or not product_id.strip():
                raise ValueError('Each product needs a product_id.')

        product_ids = {product['product_id'] for product in products}
        if len(product_ids) != len(products):
            raise ValueError('Product IDs must be unique.')
        for product in products:
            product_id = product['product_id']
            supplier_id = product['supplier_id']
            if not isinstance(supplier_id, str) or supplier_id not in supplier_lookup:
                raise ValueError(f'Product {product_id} references an unknown supplier.')

        valid_statuses = {
            PurchaseOrder.STATUS_DRAFT,
            PurchaseOrder.STATUS_ORDERED,
            PurchaseOrder.STATUS_RECEIVED,
            PurchaseOrder.STATUS_CANCELLED,
        }
        for purchase_order in purchase_orders:
            if not isinstance(purchase_order, dict):
                raise ValueError('Each purchase order must be an object.')
            status = purchase_order.get('status')
            if not isinstance(status, str) or status not in valid_statuses:
                raise ValueError('Purchase order has an unsupported status.')
            if status != PurchaseOrder.STATUS_ORDERED:
                continue
            required_po_fields = {'order_id', 'supplier_id', 'items', 'order_date'}
            missing_fields = required_po_fields - set(purchase_order)
            if missing_fields:
                raise ValueError(
                    f"Ordered purchase order is missing required field: "
                    f"{sorted(missing_fields)[0]}."
                )
            supplier_id = purchase_order['supplier_id']
            if not isinstance(supplier_id, str) or supplier_id not in supplier_lookup:
                raise ValueError('Ordered purchase order references an unknown supplier.')
            if not isinstance(purchase_order['order_id'], str) or not purchase_order['order_id'].strip():
                raise ValueError('Ordered purchase orders need an order_id.')
            if not isinstance(purchase_order['items'], list) or not purchase_order['items']:
                raise ValueError('Ordered purchase orders must contain at least one item.')
            for item in purchase_order['items']:
                if not isinstance(item, dict):
                    raise ValueError('Each purchase order item must be an object.')
                if not {'product_id', 'quantity', 'unit_cost'} <= set(item):
                    raise ValueError(
                        'Purchase order items need product_id, quantity, and unit_cost.'
                    )
                product_id = item['product_id']
                if not isinstance(product_id, str) or product_id not in product_ids:
                    raise ValueError(
                        f"Purchase order references unknown product: {product_id}."
                    )

        demand_forecasts = demand_forecasts or {}
        unknown_products = set(demand_forecasts) - product_ids
        if unknown_products:
            raise ValueError('Demand forecasts contain unknown product IDs.')
        validated_forecasts = {}
        for product_id, forecast in demand_forecasts.items():
            try:
                forecast = float(forecast)
            except (TypeError, ValueError):
                raise ValueError('Demand forecasts must be finite non-negative numbers.')
            if not math.isfinite(forecast) or forecast < 0:
                raise ValueError('Demand forecasts must be finite non-negative numbers.')
            validated_forecasts[product_id] = forecast

        # Initialize product states
        product_states = {}
        for p in products:
            supplier = supplier_lookup.get(p['supplier_id'], {})
            lead_time = supplier.get('lead_time_days', 7)

            state = SimProductState(
                product_id=p['product_id'],
                name=p['name'],
                category=p['category'],
                supplier_id=p['supplier_id'],
                unit_purchase_cost=p['unit_purchase_cost'],
                selling_price=p['selling_price'],
                current_stock=p['current_stock'],
                reorder_point=p['reorder_point'],
                safety_stock=p['safety_stock'],
                avg_daily_demand=validated_forecasts.get(
                    p['product_id'], p.get('avg_daily_demand', 0)
                ),
                lead_time_days=lead_time,
                unit_of_measure=p.get('unit_of_measure', 'units'),
            )
            state.inventory_value = state.current_stock * state.unit_purchase_cost

            # Apply scenario adjustments
            self._apply_assumptions(state, assumptions)
            product_states[state.product_id] = state

        # Initialize purchase orders (existing + new)
        sim_pos = self._initialize_purchase_orders(purchase_orders, product_states, start_date)

        # Daily simulation loop
        daily_results = []
        cumulative_cash_flow = 0.0
        peak_funding = 0.0

        for day in range(1, horizon + 1):
            current_date = start_date + timedelta(days=day - 1)

            daily_result = self._simulate_day(
                day=day,
                date=current_date,
                product_states=product_states,
                sim_pos=sim_pos,
                assumptions=assumptions,
            )

            daily_results.append(daily_result)

            cumulative_cash_flow -= daily_result.total_purchasing
            peak_funding = max(peak_funding, -cumulative_cash_flow)
            cumulative_cash_flow += daily_result.total_revenue
            peak_funding = max(peak_funding, -cumulative_cash_flow)

        # Compile final results
        return self._compile_results(
            product_states=product_states,
            daily_results=daily_results,
            horizon=horizon,
            assumptions=assumptions,
            peak_funding=peak_funding,
        )

    def _apply_assumptions(self, state: SimProductState, assumptions: ScenarioAssumptions):
        """Apply scenario assumptions to product state."""
        if (
            isinstance(state.current_stock, bool)
            or not isinstance(state.current_stock, int)
            or state.current_stock < 0
        ):
            raise ValueError('Current stock must be a non-negative whole number.')

        # Demand adjustment
        if (
            isinstance(state.avg_daily_demand, bool)
            or not isinstance(state.avg_daily_demand, (int, float))
            or not math.isfinite(state.avg_daily_demand)
            or state.avg_daily_demand < 0
        ):
            raise ValueError('Average daily demand must be a finite non-negative number.')
        state.adjusted_demand = state.avg_daily_demand * assumptions.demand_multiplier

        if (
            isinstance(state.lead_time_days, bool)
            or not isinstance(state.lead_time_days, int)
            or state.lead_time_days < 0
            or state.lead_time_days > MAX_SIMULATION_OVERRIDE_DAYS
        ):
            raise ValueError(
                'Supplier lead time must be a whole number between 0 and '
                f'{MAX_SIMULATION_OVERRIDE_DAYS} days.'
            )

        # Lead time adjustment
        if assumptions.lead_time_override is not None:
            state.adjusted_lead_time = assumptions.lead_time_override
        else:
            state.adjusted_lead_time = int(round(state.lead_time_days * assumptions.lead_time_multiplier))
        if (
            isinstance(state.adjusted_lead_time, bool)
            or not isinstance(state.adjusted_lead_time, int)
            or state.adjusted_lead_time < 0
        ):
            raise ValueError('Adjusted lead time must be a non-negative whole number.')

        # Price adjustments
        if (
            isinstance(state.selling_price, bool)
            or not isinstance(state.selling_price, (int, float))
            or not math.isfinite(state.selling_price)
            or state.selling_price < 0
        ):
            raise ValueError('Selling price must be a finite non-negative number.')
        state.adjusted_selling_price = state.selling_price * assumptions.selling_price_multiplier
        if not math.isfinite(state.adjusted_selling_price):
            raise ValueError('Adjusted selling price must be finite.')
        if assumptions.demand_mode == 'elastic' and (
            state.selling_price <= 0 or state.adjusted_selling_price <= 0
        ):
            raise ValueError(
                'Elastic demand requires positive base and adjusted selling prices.'
            )
        state.adjusted_purchase_cost = state.unit_purchase_cost * assumptions.purchase_cost_multiplier

        if (
            isinstance(state.reorder_point, bool)
            or not isinstance(state.reorder_point, int)
            or state.reorder_point < 0
            or isinstance(state.safety_stock, bool)
            or not isinstance(state.safety_stock, int)
            or state.safety_stock < 0
        ):
            raise ValueError('Reorder point and safety stock must be non-negative whole numbers.')

        # Inventory policy adjustments
        if assumptions.safety_stock_override is not None:
            state.adjusted_safety_stock = assumptions.safety_stock_override
        else:
            state.adjusted_safety_stock = int(round(state.safety_stock * assumptions.safety_stock_multiplier))
        if (
            isinstance(state.adjusted_safety_stock, bool)
            or not isinstance(state.adjusted_safety_stock, int)
            or state.adjusted_safety_stock < 0
        ):
            raise ValueError('Adjusted safety stock must be a non-negative whole number.')

        state.adjusted_reorder_point = int(round(
            state.reorder_point * assumptions.reorder_point_multiplier
        ))

        state.adjusted_order_qty_multiplier = assumptions.order_quantity_multiplier

        # Handle demand spikes
        # (spikes are applied per-day in _simulate_day)

    def _initialize_purchase_orders(
        self,
        purchase_orders: List[Dict[str, Any]],
        product_states: Dict[str, SimProductState],
        start_date: datetime,
    ) -> List[SimPurchaseOrder]:
        """Convert existing purchase orders to simulation POs."""
        sim_pos = []

        for po in purchase_orders:
            if po['status'] == PurchaseOrder.STATUS_ORDERED:
                for item in po['items']:
                    product_id = item['product_id']
                    if product_id in product_states:
                        quantity = item['quantity']
                        if (
                            isinstance(quantity, bool)
                            or not isinstance(quantity, int)
                            or quantity <= 0
                        ):
                            raise ValueError(
                                'Ordered purchase quantities must be positive whole numbers.'
                            )
                        # Arrival dates are inclusive calendar days; day 1 is start_date.
                        order_date = po['order_date']
                        order_date = _calendar_date(order_date, 'Purchase order date')
                        expected_date = po.get('expected_date')

                        if expected_date:
                            arrival_date = _calendar_date(
                                expected_date,
                                'Purchase order expected date',
                            )
                        else:
                            state = product_states[product_id]
                            arrival_date = order_date + timedelta(
                                days=state.adjusted_lead_time
                            )

                        arrival_day = max(
                            1,
                            (arrival_date - start_date.date()).days + 1,
                        )

                        sim_po = SimPurchaseOrder(
                            order_id=f"{po['order_id']}-{product_id}",
                            supplier_id=po['supplier_id'],
                            product_id=product_id,
                            quantity=quantity,
                            unit_cost=item['unit_cost'],
                            order_date=0,  # Already ordered before simulation
                            expected_arrival_day=arrival_day,
                            status='ordered',
                        )
                        sim_pos.append(sim_po)
                        product_states[product_id].on_order += item['quantity']

        return sim_pos

    def _simulate_day(
        self,
        day: int,
        date: datetime,
        product_states: Dict[str, SimProductState],
        sim_pos: List[SimPurchaseOrder],
        assumptions: ScenarioAssumptions,
    ) -> DailyResult:
        """Simulate a single day following the defined event order."""

        daily_result = DailyResult(day=day, date=date)

        # ============================================================
        # EVENT 1: Receive incoming purchase orders
        # ============================================================
        for po in sim_pos:
            if po.status == 'ordered' and po.expected_arrival_day == day:
                state = product_states.get(po.product_id)
                if state:
                    state.current_stock += po.quantity
                    state.on_order -= po.quantity
                    state.inventory_value += po.quantity * po.unit_cost
                    daily_result.total_purchasing += po.quantity * po.unit_cost
                    po.status = 'received'

        # ============================================================
        # EVENT 2: Determine demand for each product
        # ============================================================
        demand_by_product = {}
        for pid, state in product_states.items():
            spike_multiplier = assumptions.demand_spike_days.get(day, 1.0)
            expected_demand = state.adjusted_demand * spike_multiplier

            if assumptions.demand_mode == 'elastic':
                price_ratio = state.adjusted_selling_price / state.selling_price
                try:
                    price_effect = price_ratio ** assumptions.price_elasticity
                except OverflowError as error:
                    raise ValueError('Price elasticity produced non-finite demand.') from error
                expected_demand *= price_effect

            if not math.isfinite(expected_demand):
                raise ValueError('Expected demand must be finite.')
            demand = max(0, int(round(expected_demand)))
            demand_by_product[pid] = demand
            daily_result.total_demand += demand

        # ============================================================
        # EVENT 3: Calculate fulfilled demand and unmet demand
        # EVENT 4: Calculate revenue and COGS
        # EVENT 5: Calculate ending inventory
        # ============================================================
        for pid, state in product_states.items():
            demand = demand_by_product.get(pid, 0)
            available = state.current_stock

            units_sold = min(available, demand)
            unmet = max(0, demand - available)
            ending_stock = available - units_sold

            revenue = units_sold * state.adjusted_selling_price
            unit_cost_basis = state.inventory_value / available if available else 0.0
            cogs = units_sold * unit_cost_basis

            # Update state
            state.current_stock = ending_stock
            state.inventory_value = max(0.0, state.inventory_value - cogs)
            if ending_stock == 0:
                state.inventory_value = 0.0
            state.total_sold += units_sold
            state.total_unmet += unmet
            state.total_revenue += revenue
            state.total_cogs += cogs

            if unmet > 0:
                state.daily_stockouts += 1

            # Record product detail for this day
            daily_result.product_details[pid] = {
                'product_id': pid,
                'name': state.name,
                'opening_stock': available,
                'demand': demand,
                'units_sold': units_sold,
                'unmet_demand': unmet,
                'ending_stock': ending_stock,
                'revenue': revenue,
                'cogs': cogs,
                'gross_profit': revenue - cogs,
                'on_order': state.on_order,
            }

            daily_result.total_sold += units_sold
            daily_result.total_unmet += unmet
            daily_result.total_revenue += revenue
            daily_result.total_cogs += cogs

        # ============================================================
        # EVENT 6: Evaluate replenishment policy
        # EVENT 7: Schedule qualifying purchase orders
        # ============================================================
        for pid, state in product_states.items():
            # Inventory position = on_hand + on_order
            inventory_position = state.current_stock + state.on_order

            # Check if reorder needed
            if inventory_position <= state.adjusted_reorder_point:
                # Calculate order quantity
                order_qty = self.replenishment.calculate_order_quantity(
                    state=state,
                    inventory_position=inventory_position,
                    multiplier=state.adjusted_order_qty_multiplier,
                )

                if order_qty > 0:
                    # Create new purchase order
                    arrival_day = day + state.adjusted_lead_time
                    new_po = SimPurchaseOrder(
                        order_id=f"SIM-{day}-{pid}",
                        supplier_id=state.supplier_id,
                        product_id=pid,
                        quantity=order_qty,
                        unit_cost=state.adjusted_purchase_cost,
                        order_date=day,
                        expected_arrival_day=arrival_day,
                        status='ordered',
                    )
                    sim_pos.append(new_po)
                    state.on_order += order_qty
                    daily_result.purchase_commitments += order_qty * state.adjusted_purchase_cost
                    if arrival_day == day:
                        state.current_stock += order_qty
                        state.on_order -= order_qty
                        state.inventory_value += order_qty * state.adjusted_purchase_cost
                        daily_result.total_purchasing += order_qty * state.adjusted_purchase_cost
                        new_po.status = 'received'
                        daily_result.product_details[pid]['ending_stock'] = state.current_stock
            daily_result.product_details[pid]['on_order'] = state.on_order

        # ============================================================
        # EVENT 8: Record daily totals
        # ============================================================
        daily_result.ending_stock = sum(s.current_stock for s in product_states.values())
        daily_result.ending_inventory_value = sum(s.inventory_value for s in product_states.values())
        daily_result.net_cash_flow = daily_result.total_revenue - daily_result.total_purchasing
        daily_result.stockout_products = sum(
            1 for detail in daily_result.product_details.values()
            if detail['unmet_demand'] > 0
        )

        return daily_result

    def _compile_results(
        self,
        product_states: Dict[str, SimProductState],
        daily_results: List[DailyResult],
        horizon: int,
        assumptions: ScenarioAssumptions,
        peak_funding: float,
    ) -> SimulationResult:
        """Compile final simulation results."""

        total_revenue = sum(dr.total_revenue for dr in daily_results)
        total_cogs = sum(dr.total_cogs for dr in daily_results)
        gross_profit = total_revenue - total_cogs
        purchasing_expenditure = sum(dr.total_purchasing for dr in daily_results)
        purchase_commitments = sum(dr.purchase_commitments for dr in daily_results)
        ending_stock = sum(s.current_stock for s in product_states.values())
        ending_inventory_value = sum(s.inventory_value for s in product_states.values())
        stockout_days = sum(dr.stockout_products for dr in daily_results)
        unmet_demand_units = sum(dr.total_unmet for dr in daily_results)
        total_demand = sum(dr.total_demand for dr in daily_results)

        demand_fulfillment_rate = 0.0
        if total_demand > 0:
            demand_fulfillment_rate = (total_demand - unmet_demand_units) / total_demand

        # Per-product results
        product_results = {}
        for pid, state in product_states.items():
            product_results[pid] = {
                'product_id': pid,
                'name': state.name,
                'category': state.category,
                'opening_stock': state.initial_stock,
                'ending_stock': state.current_stock,
                'total_sold': state.total_sold,
                'total_unmet': state.total_unmet,
                'total_revenue': state.total_revenue,
                'total_cogs': state.total_cogs,
                'gross_profit': state.total_revenue - state.total_cogs,
                'stockout_days': state.daily_stockouts,
                'avg_daily_demand': state.adjusted_demand,
                'final_reorder_point': state.adjusted_reorder_point,
                'final_safety_stock': state.adjusted_safety_stock,
                'on_order': state.on_order,
            }

        # Build daily time series for charts
        daily_series = []
        for dr in daily_results:
            daily_series.append({
                'day': dr.day,
                'date': dr.date.strftime('%Y-%m-%d'),
                'total_demand': dr.total_demand,
                'total_sold': dr.total_sold,
                'total_unmet': dr.total_unmet,
                'total_revenue': dr.total_revenue,
                'total_cogs': dr.total_cogs,
                'gross_profit': dr.total_revenue - dr.total_cogs,
                'total_purchasing': dr.total_purchasing,
                'purchase_commitments': dr.purchase_commitments,
                'net_cash_flow': dr.net_cash_flow,
                'ending_stock': dr.ending_stock,
                'on_order': sum(
                    detail['on_order'] for detail in dr.product_details.values()
                ),
                'ending_inventory_value': dr.ending_inventory_value,
                'stockout_products': dr.stockout_products,
            })

        return SimulationResult(
            total_demand=total_demand,
            total_sold=sum(dr.total_sold for dr in daily_results),
            total_revenue=total_revenue,
            total_cogs=total_cogs,
            gross_profit=gross_profit,
            purchasing_expenditure=purchasing_expenditure,
            purchase_commitments=purchase_commitments,
            ending_stock=ending_stock,
            ending_inventory_value=ending_inventory_value,
            stockout_days=stockout_days,
            unmet_demand_units=unmet_demand_units,
            demand_fulfillment_rate=demand_fulfillment_rate,
            peak_funding_requirement=peak_funding,
            product_results=product_results,
            daily_results=daily_series,
            simulation_horizon=horizon,
            methodology_version=self.METHODOLOGY_VERSION,
            run_at=datetime.utcnow(),
            assumptions=assumptions,
        )

    def run_baseline_comparison(
        self,
        products: List[Dict[str, Any]],
        suppliers: List[Dict[str, Any]],
        purchase_orders: List[Dict[str, Any]],
        sales_records: List[Dict[str, Any]],
        scenarios: List[ScenarioAssumptions],
        start_date: Optional[datetime] = None,
    ) -> List[SimulationResult]:
        """Run multiple scenarios for comparison."""
        if start_date is None:
            start_date = datetime.now()
        start_date = datetime.combine(
            _calendar_date(start_date, 'Simulation start date'),
            datetime.min.time(),
        )
        results = []
        for assumptions in scenarios:
            result = self.run_simulation(
                products=products,
                suppliers=suppliers,
                purchase_orders=purchase_orders,
                sales_records=sales_records,
                assumptions=assumptions,
                start_date=start_date,
            )
            results.append(result)
        return results


def create_baseline_assumptions(horizon_days: int = 30) -> ScenarioAssumptions:
    """Create baseline (current policy) assumptions."""
    return ScenarioAssumptions(horizon_days=horizon_days)


def create_demand_increase_assumptions(horizon_days: int = 30, multiplier: float = 1.2) -> ScenarioAssumptions:
    """Create assumptions with increased demand."""
    return ScenarioAssumptions(
        horizon_days=horizon_days,
        demand_multiplier=multiplier,
    )


def create_lead_time_delay_assumptions(horizon_days: int = 30, multiplier: float = 2.0) -> ScenarioAssumptions:
    """Create assumptions with delayed supplier lead times."""
    return ScenarioAssumptions(
        horizon_days=horizon_days,
        lead_time_multiplier=multiplier,
    )


def create_safety_stock_assumptions(horizon_days: int = 30, multiplier: float = 1.5) -> ScenarioAssumptions:
    """Create assumptions with increased safety stock."""
    return ScenarioAssumptions(
        horizon_days=horizon_days,
        safety_stock_multiplier=multiplier,
    )