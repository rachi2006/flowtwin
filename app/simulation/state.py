"""Shared simulation state classes."""

from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from datetime import datetime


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
    on_order: int = 0
    total_sold: int = 0
    total_unmet: int = 0
    total_revenue: float = 0.0
    total_cogs: float = 0.0
    daily_stockouts: int = 0


@dataclass
class SimPurchaseOrder:
    """Purchase order in simulation."""
    order_id: str
    supplier_id: str
    product_id: str
    quantity: int
    unit_cost: float
    order_date: int
    expected_arrival_day: int
    status: str = 'ordered'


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