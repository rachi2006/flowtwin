# FlowTwin Simulation Methodology

## Overview

This document describes the deterministic simulation engine used in FlowTwin for inventory scenario analysis. The engine implements a daily event loop that models inventory dynamics, replenishment policies, and financial outcomes.

## Core Philosophy

1. **Deterministic First**: The primary engine is fully deterministic — same inputs always produce same outputs. This enables reproducibility, testing, and clear audit trails.

2. **Explicit Event Ordering**: The daily event sequence is strictly defined and documented. All scenarios use the same ordering.

3. **Separate State**: Simulation operates on a copy of data. Original inventory and imported records are never modified.

4. **Lost Sales Assumption**: Unmet demand is recorded as lost sales (not backordered) unless explicitly configured otherwise.

5. **Transparent Assumptions**: Every scenario captures its complete assumption set for traceability.

## Daily Event Order

For each product and each simulated day, events occur in this exact sequence:

```
┌─────────────────────────────────────────────────────────────────┐
│                    DAILY EVENT LOOP                             │
├─────────────────────────────────────────────────────────────────┤
│  1. RECEIVE INCOMING ORDERS                                     │
│     → Add received quantities to available inventory            │
│     → Reduce on-order quantities                                │
│     → Record purchasing expenditure                             │
│                                                                 │
│  2. DETERMINE DEMAND                                            │
│     → Base demand = avg_daily_demand × demand_multiplier        │
│     → Apply demand spike multiplier for this day (if any)       │
│     → If elastic mode: adjust for price changes via elasticity  │
│                                                                 │
│  3. FULFILL DEMAND (Lost Sales)                                 │
│     → available_stock = opening_stock + received_today          │
│     → units_sold = min(available_stock, demand)                 │
│     → unmet_demand = max(0, demand - available_stock)           │
│     → ending_stock = available_stock - units_sold               │
│                                                                 │
│  4. CALCULATE FINANCIALS                                        │
│     → revenue = units_sold × adjusted_selling_price             │
│     → cogs = units_sold × adjusted_purchase_cost                │
│     → gross_profit = revenue - cogs                             │
│                                                                 │
│  5. UPDATE INVENTORY STATE                                      │
│     → current_stock = ending_stock                              │
│     → Accumulate totals (sold, unmet, revenue, cogs, stockouts) │
│                                                                 │
│  6. EVALUATE REPLENISHMENT POLICY                               │
│     → inventory_position = current_stock + on_order             │
│     → If inventory_position ≤ adjusted_reorder_point:           │
│         Calculate order quantity using policy                   │
│         Schedule arrival = today + adjusted_lead_time           │
│         Add to on_order, record purchasing commitment           │
│                                                                 │
│  7. RECORD DAILY RESULTS                                        │
│     → Aggregate across all products                             │
│     → Store time series for charts                              │
└─────────────────────────────────────────────────────────────────┘
```

## Key Formulas

### Inventory Dynamics

| Formula | Description |
|---------|-------------|
| `Available Stock = Opening Stock + Received Today` | Stock available for sales |
| `Units Sold = min(Available Stock, Demand)` | Lost sales model |
| `Unmet Demand = max(0, Demand - Available Stock)` | Explicitly tracked |
| `Ending Stock = Available Stock - Units Sold` | Carried to next day |
| `Inventory Position = On-Hand Stock + On-Order Stock` | For reorder decisions |

### Reorder Point

```
Reorder Point = Average Daily Demand × Supplier Lead Time + Safety Stock
```

In scenario-adjusted terms:
```
Adjusted Reorder Point = Adjusted Demand × Adjusted Lead Time + Adjusted Safety Stock
```

### Suggested Reorder Quantity (Periodic Review, Order-Up-To)

```
Target Inventory Position = Adjusted Demand × (Adjusted Lead Time + Review Period) + Adjusted Safety Stock
Order Quantity = max(0, Target Inventory Position - Current Inventory Position) × Order Quantity Multiplier
```

Default review period: 14 days.

### Financial Calculations

| Metric | Formula |
|--------|---------|
| Revenue | `Σ(Units Sold × Applicable Selling Price)` |
| COGS | `Σ(Units Sold × Applicable Purchase Cost Basis)` |
| Gross Profit | `Revenue - COGS` |
| Gross Margin | `Gross Profit / Revenue` (when Revenue > 0) |
| Purchasing Expenditure | `Σ(Order Quantity × Unit Cost)` for orders placed in horizon |
| Ending Inventory Value | `Σ(Ending Stock × Adjusted Purchase Cost)` |
| Demand Fulfillment Rate | `(Total Demand - Unmet Demand) / Total Demand` (0 if Total Demand = 0) |
| Peak Funding Requirement | Maximum cumulative net cash outflow during horizon |

### Stock Coverage

```
Stock Coverage (Days) = Current Stock / Average Daily Demand  (when demand > 0)
Stock Coverage = ∞ (when demand = 0)
```

## Scenario Assumptions

Each scenario captures a complete set of assumptions:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `horizon_days` | 30 | Simulation length (7, 14, 30, 60) |
| `demand_multiplier` | 1.0 | Global demand scaling factor |
| `demand_spike_days` | {} | Dict: day → multiplier for one-time spikes |
| `demand_mode` | 'fixed' | 'fixed' or 'elastic' |
| `price_elasticity` | -0.5 | Demand response to price (elastic mode only) |
| `lead_time_multiplier` | 1.0 | Global lead time scaling |
| `lead_time_override` | None | Fixed lead time for all suppliers (days) |
| `selling_price_multiplier` | 1.0 | Global selling price scaling |
| `purchase_cost_multiplier` | 1.0 | Global purchase cost scaling |
| `safety_stock_multiplier` | 1.0 | Global safety stock scaling |
| `safety_stock_override` | None | Fixed safety stock for all products (units) |
| `reorder_point_multiplier` | 1.0 | Global reorder point scaling |
| `order_quantity_multiplier` | 1.0 | Global order quantity scaling |

### Demand Calculation Detail

**Fixed Demand Mode** (default):
```
Daily Demand = Round(Base Demand × Demand Multiplier × Spike Multiplier)
```

**Elastic Demand Mode**:
```
Price Change % = (Adjusted Price - Base Price) / Base Price
Demand Adjustment = 1 + (Price Elasticity × Price Change %)
Daily Demand = Round(Base Demand × Demand Multiplier × Spike Multiplier × Demand Adjustment)
Floor: 10% of base demand (prevents demand collapse)
```

### Lead Time Calculation

```
If lead_time_override is set:
    Adjusted Lead Time = lead_time_override
Else:
    Adjusted Lead Time = Round(Base Lead Time × Lead Time Multiplier)
```

## Replenishment Policies

### Default: Periodic Review (s, S) Policy

The default policy implements a periodic review, order-up-to policy:

- **Review Period**: 14 days (configurable)
- **Reorder Point (s)**: `Demand × Lead Time + Safety Stock`
- **Target Level (S)**: `Demand × (Lead Time + Review Period) + Safety Stock`
- **Order Quantity**: `max(0, Target - Inventory Position) × Multiplier`

This policy:
- Avoids duplicate orders by checking inventory position (on-hand + on-order)
- Places orders only when inventory position falls to/below reorder point
- Orders enough to reach target level

### Alternative Policies (Extensible)

The `ReplenishmentPolicy` base class can be extended:
- `BaseStockPolicy`: Order-up-to base stock level
- `FixedOrderQuantityPolicy`: Fixed Q with reorder point s
- Custom policies via `get_policy()` factory

## Cost Basis for Inventory and COGS

**Important**: FlowTwin uses a consistent **purchase cost basis** for both:
- Inventory valuation (ending inventory value)
- Cost of Goods Sold (COGS)

The adjusted purchase cost (with `purchase_cost_multiplier`) is used for:
- COGS calculation: `Units Sold × Adjusted Purchase Cost`
- Ending inventory value: `Ending Stock × Adjusted Purchase Cost`
- Purchasing expenditure: `Order Quantity × Adjusted Purchase Cost`

This reflects the cost of goods at the time of the simulation scenario, not historical weighted average cost.

## Simplifications & Limitations

| Aspect | Treatment |
|--------|-----------|
| Returns | Not modeled (assumed net sales) |
| Discounts | Not modeled (single selling price per product) |
| Wastage/Spoilage | Not modeled (perpetual shelf life) |
| Taxes | Not modeled (prices are pre-tax) |
| Payment Timing | Immediate cash flow (no accounts payable/receivable) |
| Operating Expenses | Not included (rent, salaries, utilities) |
| Gross vs Net Profit | Only gross profit calculated; net profit requires OpEx |
| Backorders | Lost sales only (no backorder fulfillment) |
| Demand Variability | Deterministic daily demand (no stochastic variation) |
| Seasonality | Not modeled (constant daily demand) |
| Promotions | Not modeled (use demand spikes for one-off events) |
| Supplier Reliability | 100% on-time delivery (lead time is exact) |
| Minimum Order Quantities | Not enforced |
| Capacity Constraints | Not modeled (warehouse, transport) |

## Worked Example Validation

The engine is validated against this exact example:

**Product**: Packaged Cooking Oil
- Opening inventory: 100 units
- Daily demand: 10 units
- Selling price: ₹150
- Unit purchase cost: ₹120
- No incoming deliveries

### 5-Day Simulation
| Day | Opening | Demand | Received | Available | Sold | Unmet | Ending | Revenue | COGS |
|-----|---------|--------|----------|-----------|------|-------|--------|---------|------|
| 1   | 100     | 10     | 0        | 100       | 10   | 0     | 90     | 1,500   | 1,200 |
| 2   | 90      | 10     | 0        | 90        | 10   | 0     | 80     | 1,500   | 1,200 |
| 3   | 80      | 10     | 0        | 80        | 10   | 0     | 70     | 1,500   | 1,200 |
| 4   | 70      | 10     | 0        | 70        | 10   | 0     | 60     | 1,500   | 1,200 |
| 5   | 60      | 10     | 0        | 60        | 10   | 0     | 50     | 1,500   | 1,200 |
| **Total** | | **50** | **0** | | **50** | **0** | **50** | **7,500** | **6,000** |

**Expected**: Revenue ₹7,500, COGS ₹6,000, Gross Profit ₹1,500, Ending Stock 50 ✓

### 12-Day Simulation
| Days 1-10 | Same as above, stock depletes to 0 by end of day 10 |
| Day 11 | Opening 0, Demand 10, Available 0, Sold 0, Unmet 10, Ending 0 |
| Day 12 | Opening 0, Demand 10, Available 0, Sold 0, Unmet 10, Ending 0 |

**Expected**: Revenue ₹15,000, COGS ₹12,000, Gross Profit ₹3,000, Ending Stock 0, Unmet 20 ✓

These exact values are verified in `tests/test_simulation.py`.

## Methodology Versioning

Each simulation result includes:
```json
{
  "methodology_version": "1.0.0",
  "run_at": "2024-01-15T10:30:00Z",
  "assumptions": { ... }
}
```

This enables:
- Reproducibility of historical results
- Detection of methodology changes
- Audit trail for compliance

Future versions will increment (1.1.0, 2.0.0) with changelog documentation.

## Running Simulations Programmatically

```python
from app.simulation.engine import SimulationEngine
from app.models.scenario import ScenarioAssumptions
from app.services.demo_data import DemoDataService

# Get data
data = DemoDataService.get_all_demo_data()

# Configure assumptions
assumptions = ScenarioAssumptions(
    horizon_days=30,
    demand_multiplier=1.2,
    lead_time_multiplier=1.5,
    safety_stock_multiplier=1.5,
)

# Run
engine = SimulationEngine()
result = engine.run_simulation(
    products=data['products'],
    suppliers=data['suppliers'],
    purchase_orders=data['purchase_orders'],
    sales_records=data['sales_records'],
    assumptions=assumptions,
)

# Access results
print(f"Revenue: ₹{result.total_revenue:,.0f}")
print(f"Gross Profit: ₹{result.gross_profit:,.0f}")
print(f"Fulfillment: {result.demand_fulfillment_rate:.1%}")

# Per-product details
for pid, presult in result.product_results.items():
    print(f"{presult['name']}: Sold={presult['total_sold']}, Unmet={presult['total_unmet']}")

# Time series for charts
for day in result.daily_results:
    print(f"Day {day['day']}: Revenue=₹{day['total_revenue']:,.0f}, Stock={day['ending_stock']}")
```

## Comparison Methodology

When comparing scenarios, FlowTwin computes:

| Comparison Type | Formula |
|----------------|---------|
| Absolute Difference | `Alternative - Baseline` |
| Percentage Difference | `(Alternative - Baseline) / |Baseline| × 100%` |
| Zero Baseline Handling | Returns `null` (not ∞ or error) |

Metrics compared:
- Revenue, COGS, Gross Profit
- Purchasing Expenditure
- Ending Stock, Ending Inventory Value
- Stockout Days, Unmet Demand Units
- Demand Fulfillment Rate
- Peak Funding Requirement

## Future Methodology Extensions

### Planned
- **Stochastic Simulation**: Monte Carlo with demand distributions
- **Service Level Optimization**: Find safety stock for target fill rate
- **Multi-Echelon**: Warehouse → Store network
- **Perishable Goods**: Shelf life, expiration, markdowns
- **Capacity Constraints**: Storage, transport, budget limits

### Not Planned (Out of Scope)
- Full financial modeling (P&L, cash flow statement)
- Workforce scheduling
- Supplier negotiation simulation
- Customer behavior modeling beyond price elasticity