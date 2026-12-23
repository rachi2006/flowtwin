# FlowTwin Simulation Methodology

## Overview

This document describes the deterministic simulation engine used in FlowTwin for inventory scenario analysis. The engine implements a daily event loop that models inventory dynamics, replenishment policies, and financial outcomes.

## Reproducibility and uncertainty

All currently supported simulation demand modes (`fixed` and `elastic`) are
deterministic: they use configured or forecast demand and contain no random draws.
The engine's optional `seed` argument does not affect these modes. Same product,
supplier, order, forecast, assumption, methodology-version, and start-date inputs
produce the same simulation result data. `run_at` records execution time and is
intentionally different between executions; the simulation start date is a separate
input and is recorded for saved scenarios.

Simulated replenishment order IDs are derived from simulation day and product ID,
not random UUIDs. Demo sales retain realistic variation using a local random-number
generator with a documented default seed (`DemoDataService.RANDOM_SEED`); supplying
the same seed and date anchor reproduces the same full demo dataset. The generator
does not modify Python's process-wide random state. Demo data's default date anchor
is the current day, so the generated dates (and consequently the dataset fingerprint)
change when the day changes; callers can supply `as_of` to freeze that input.

Saved scenarios retain their complete assumptions, simulation start date,
methodology version, and a SHA-256 fingerprint (`source_data_version`) over the
simulation input collections. The fingerprint identifies the exact input dataset
used, but is not a copy of that dataset. Comparison runs in one request share a
single start date; saved scenario comparisons are allowed only when their input
fingerprints, start dates, horizons, and methodology versions match.

There is currently no deliberately stochastic simulation mode or output. If a
future mode samples uncertain demand or lead times, it should use an isolated,
explicitly seeded random source and mark the resulting run as stochastic; it should
not reset or otherwise alter the process-wide random generator. Execution timestamps
and implicit current-date defaults remain intentionally time-dependent metadata or
inputs, not random simulation results.

## Demand Baseline and Optional Forecast

The existing inventory metrics calculate `avg_daily_demand` as the sum of a product's
most recent up to 30 **sales records** divided by the number of records. This is not a
30-calendar-day average: dates with no sales record are omitted. The deterministic
simulation engine does not derive demand from its `sales_records` argument; it uses the
product's configured `avg_daily_demand`, multiplied by the scenario demand multiplier.
That remains the default behavior.

The Simulation Lab optionally offers a trailing seven-calendar-day moving average.
It aggregates duplicate product/date records and fills missing dates between the first
and last observation with zero, assuming the imported period is otherwise complete.
It requires at least seven calendar days of history; new products and shorter histories
fall back to configured demand. Every observed value, including unusually high spikes,
is retained without clipping; a recent spike can therefore raise the forecast until it
leaves the seven-day window. Zero-sale periods stay zero. Forecasting produces one
constant expected daily demand for the deterministic simulation, not daily stochastic
values or prediction intervals. The forecast date is the day after the latest sales
date, but old observations are not aged or discounted; the method has no explicit trend,
seasonality, promotion, or weekday model.

The optional forecast is passed to the simulation as a separate
`demand_forecasts` mapping from product ID to units per day. The engine only overrides
configured demand for IDs in that mapping, preserving deterministic behavior and the
existing default path. AI Advisor explanations remain separate from both forecast
calculation and simulation.

Forecast evaluation is chronological and does not tune the model: the final seven
calendar observations are held out, and each one-day prediction uses only the preceding
seven days. Later holdout predictions may use earlier holdout observations once they
would have become available. The comparison baseline predicts the previous day's sales.
MAE is reported in units/day. WAPE is reported as a percentage only when the holdout
contains nonzero total actual demand; otherwise it is unavailable because its denominator
is zero. Percentage errors are not meaningful for zero-demand products. No uncertainty
estimate is produced. Evaluation requires at least seven training days plus seven
holdout days; shorter histories are marked insufficient.

## Interpreting Forecast and Scenario Results

The moving average is a deterministic point estimate, not a predictive distribution.
When selected, the next-day estimate is reused as the base daily demand across the
entire simulation horizon, with explicit demand multipliers and spikes applied. The
engine rounds daily expected demand to whole units. No prediction interval, percentile,
probability of stockout, statistical expected-value estimate, or worst-case bound is
calculated.
Seven calendar days are sufficient to calculate the point estimate, but not to claim
that it is reliable. A holdout evaluation needs 14 calendar days (seven training days
and seven test days); that retrospective score is not a bound on future error. Gaps
between the first and last imported sales dates are treated as zero sales, so incomplete
imports can bias both the point estimate and its evaluation.

The optional holdout table reports MAE in units per day and WAPE as a percentage of
actual holdout units. It compares the moving average with a last-observed-day baseline.
WAPE is undefined when total holdout demand is zero. A lower error on this short period
does not establish that one method will remain more accurate.

The default simulation and the optional forecast-based simulation are deterministic
what-if calculations. Product demand is held fixed apart from the chosen multipliers,
price-elasticity formula, and explicit demand spikes. Supplier lead time is also fixed
at the stored value multiplied or overridden by the selected scenario. Existing open
purchase orders with explicit expected dates retain those dates; the lead-time setting
affects new simulated replenishment orders and open orders whose expected date is
missing. Longer lead times can delay replenishment and increase demand exposure before
arrival. Higher demand can increase unmet demand and lost sales when stock is limited;
the same inputs also affect replenishment quantities, ending stock, purchase
commitments, cash requirements, revenue, and gross profit. The model calculates these
effects for the stated inputs; it does not estimate how likely those inputs are.

The built-in demand and lead-time presets are deterministic stress tests, not
probability-weighted expected outcomes or worst-case bounds. Compare alternatives over
the same dataset, horizon, start date, and methodology, and inspect demand met,
stockout days, gross profit, ending inventory, and cash metrics. There is no empirical
lead-time distribution or modeled stochastic demand process from which to justify
sampling, so the application intentionally does not run Monte Carlo simulations.

As a code-level smoke evaluation, the seeded demo dataset was anchored to 2026-12-23
and evaluated on its final seven of 60 generated calendar days for 25 products. All
25 had enough history for the holdout. The unweighted mean per-product MAE was
1.10 units/day for the moving average and 1.36 for the last-day baseline; the moving
average had lower MAE for 16 of 25 products. Mean per-product WAPE was 17.59%.
These are results on generated demo sales, not independent evidence of real-business
forecast accuracy; business-specific holdout results should be reviewed before using
the method.

## Core Philosophy

1. **Deterministic First**: The primary engine is fully deterministic — same inputs always produce same outputs. This enables reproducibility, testing, and clear audit trails.

2. **Explicit Event Ordering**: The daily event sequence is strictly defined and documented. All scenarios use the same ordering.

3. **Separate State**: Simulation operates on a copy of data. Original inventory and imported records are never modified.

4. **Lost Sales Assumption**: Unmet demand is lost sales; the simulator does not support backorders.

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
│     → Pay the supplier once and capitalize inventory at cost    │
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
│     → cogs = units_sold × weighted-average inventory cost       │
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
│         If lead time is zero, receive after today's sales        │
│         Add to on_order and record purchase commitment           │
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

### Simulation Reorder Trigger

```
Inventory Position = Post-Sales On-Hand Stock + Confirmed On-Order Quantity
Reorder when Inventory Position <= Scenario-Adjusted Product Reorder Point
```

The trigger uses the product's stored `reorder_point` multiplied by
`reorder_point_multiplier`; the simulation does not recalculate that trigger from
supplier lead time. The separate inventory dashboard can show a demand/lead-time
based calculated reorder-point recommendation, but it does not replace the stored
simulation trigger. Draft purchase orders are not treated as on-order inventory.

### Replenishment Order Quantity

```
Target Position = Adjusted Demand × (Adjusted Lead Time + 14-day Review Period)
                  + Adjusted Safety Stock
Order Quantity = max(0, round((Target Position - Inventory Position)
                              × Order Quantity Multiplier))
```

The order is created after that day's demand is fulfilled. A positive lead time
delivers at the start of the corresponding future day, before that day's demand;
a zero-day order is received after placement-day demand and cannot satisfy it.
Open orders are included in inventory position, preventing repeated checks from
placing duplicates while existing orders already cover the reorder target.
The daily result's `on_order` is the total outstanding quantity across products at
the end of that day; each product result also reports its own outstanding quantity.

The product and supplier models do not define reserved stock, minimum order
quantities, or pack sizes. The simulation therefore treats all on-hand units as
available, tracks ordered units separately, and does not apply MOQ or pack-size
rounding. Purchase order lines must have a positive whole-unit quantity.

Stockout days count product-days with unmet demand (not days that end at exactly
zero stock after fully serving demand). The simulation-level `stockout_days` is
the sum of those product-days across products.

### Financial Calculations

| Metric | Formula |
|--------|---------|
| Revenue | `Σ(Units Sold × Applicable Selling Price)`; cash is collected immediately |
| COGS | `Σ(Units Sold × Weighted-Average Inventory Cost)` |
| Gross Profit | `Revenue - COGS` |
| Gross Margin | `Gross Profit / Revenue` (when Revenue > 0) |
| Supplier Cash Payments (`purchasing_expenditure`) | `Σ(Order Quantity × Unit Cost)` when orders are received and paid |
| Purchase Commitments | `Σ(Order Quantity × Unit Cost)` when simulated orders are placed; includes orders not yet received |
| Ending Inventory Value | Opening inventory at recorded unit cost + received purchases - COGS |
| Demand Fulfillment Rate | `(Total Demand - Unmet Demand) / Total Demand` (0 if Total Demand = 0) |
| Net Cash Flow | `Revenue - Supplier Cash Payments`; COGS is non-cash here because the purchase payment is already recorded |
| Peak Funding Requirement | Maximum cumulative net cash outflow during horizon, starting from zero |

### Stock Coverage

```
Stock Coverage (Days) = Current Stock / Average Daily Demand  (when demand > 0)
Stock Coverage = ∞ (when demand = 0)
```

## Scenario Assumptions

Each scenario captures a complete set of assumptions:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `horizon_days` | 30 | Simulation length (1–365 days; the Simulation Lab presets are 7, 14, 30, and 60) |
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

### Input and Workload Limits

The server validates simulation inputs regardless of browser-side constraints.
Malformed, non-finite, negative where invalid, unknown, and repeated form values are
rejected rather than silently coerced. JSON simulation and scenario requests must use
objects with recognized fields; the legacy API `horizon` field remains supported as an
alias for `horizon_days`, but both cannot be sent together. Demand forecast selection
is a Simulation Lab option (`configured` or `moving_average`), not a simulation
assumption. The Lab's single-day spike controls must be supplied as a pair.

| Input | Accepted limit |
|-------|----------------|
| Simulation horizon | 1–365 days, inclusive |
| Demand, lead-time, price, cost, safety-stock, reorder-point, and order-quantity multipliers | Finite values from 0 to 100 |
| Price elasticity | Finite values from -10 to 10 |
| Lead-time and safety-stock overrides | Whole numbers from 0 to 3,650 |
| Demand spike day | Whole number from day 1 through the selected horizon |
| Demand spike multiplier | Finite values from 0 to 100 |
| Scenarios in one comparison request | 1–10 |
| Products / suppliers per simulation | Up to 1,000 each |
| Product-days per scenario (`products × horizon_days`) | Up to 50,000 |
| Purchase orders / historical sales records per simulation | Up to 10,000 each |
| Active purchase-order item lines per simulation | Up to 1,000 |
| Rows per CSV/XLSX import | Up to 10,000 |
| CSV/XLSX file size | Up to 10 MiB |
| Imported supplier lead time | Whole numbers from 0 to 3,650 days |
| HTTP request body | 16 MiB |

The horizon, dataset, combined product-day, comparison, and import caps bound daily
loop allocations, forecasting, serialization, and parsing work. The product-day cap
limits the per-day product detail records retained during a run. The supplier lead-time
limit matches the supported 10-year override range. These are service safety limits,
not recommended business settings. There is no per-product price-override input: the
supported price scenario control is the selling-price multiplier. Invalid saved-scenario
edits are rejected before the existing saved result is updated.

### Demand Calculation Detail

**Fixed Demand Mode** (default):
```
Expected Demand = Base Demand × Demand Multiplier × Spike Multiplier
Daily Demand = max(0, Round(Expected Demand))
```

**Elastic Demand Mode**:
```
Expected Demand = Base Demand × Demand Multiplier × Spike Multiplier
                  × (Adjusted Price / Base Price) ^ Price Elasticity
Daily Demand = max(0, Round(Expected Demand))
```

`Price Elasticity` is the assumed constant percentage response of demand to price
(`demand ratio = price ratio ^ elasticity`), not a measurement of customer behavior.
The base price is the product selling price before the scenario multiplier; the
adjusted price is the price after that multiplier.
Negative values mean demand falls as price rises; positive values mean it rises.
With the default `-0.5`, a 10% price increase multiplies expected demand by
`1.1^-0.5` (about 0.953, a 4.7% decrease), while a 10% decrease multiplies it by
`0.9^-0.5` (about 1.054, a 5.4% increase). No price change leaves demand unchanged.
Demand is kept fractional until all multipliers have been applied, then rounded to
whole units once using Python's nearest-integer rounding. Actual sales are still
capped by available inventory; unmet demand is recorded as lost sales.

Elastic mode requires positive base and adjusted prices because the price ratio
would otherwise be undefined. Fixed mode allows a zero selling price for free
products, but rejects negative or non-finite prices. Forecasting supplies the
baseline units per day; the simulation applies the elasticity adjustment once and
does not bake price response into the forecast.

This constant-elasticity curve is a simplifying scenario assumption. Real demand
may be nonlinear, vary by product or customer, and respond to competitors,
seasonality, promotions, and price ranges differently. Forecast evaluation does
not validate the elasticity assumption.

### Lead Time Calculation

```
If lead_time_override is set:
    Adjusted Lead Time = lead_time_override
Else:
    Adjusted Lead Time = Round(Base Lead Time × Lead Time Multiplier)
```

## Replenishment Policies

### Default: Daily-Checked Order-Up-To Policy

The default policy checks the reorder trigger once per simulated day:

- **Review Period**: 14 days in the simulation engine
- **Reorder Point (s)**: stored product reorder point × scenario multiplier
- **Target Level (S)**: adjusted demand × (adjusted lead time + 14) + adjusted safety stock
- **Order Quantity**: `max(0, round((Target - Inventory Position) × Multiplier))`

This policy:
- Checks post-sales on-hand plus confirmed on-order units, preventing duplicate orders
  when open orders already put inventory position above the trigger.
- Places orders after demand when inventory position is at or below the stored,
  scenario-adjusted reorder point.
- Sizes each order toward the target position; lead time affects target quantity,
  but does not dynamically change the stored reorder trigger.

### Alternative Policies (Extensible)

The `ReplenishmentPolicy` base class can be extended:
- `BaseStockPolicy`: Order-up-to base stock level
- `FixedOrderQuantityPolicy`: Fixed Q with reorder point s
- Custom policies via `get_policy()` factory

## Inventory, Purchase, and Cash Accounting

Opening inventory is carried at `current_stock × unit_purchase_cost`; its purchase
cash flow occurred before the simulation horizon. A new simulated order creates a
purchase commitment when placed. Supplier payment and capitalization
of its quantity and order-specific cost happen once, when the full order is received;
receipt does not cause a second payment. Sales consume inventory using a per-product
moving weighted-average cost, so COGS and ending inventory reconcile to opening
inventory plus received purchases.

Purchase-cost scenario adjustments affect new simulated orders only; they do not
revalue opening inventory or imported purchase orders. Existing ordered purchase orders
are treated as commitments made before the simulation horizon; if received in the
horizon, they are paid on receipt, but are not counted as new commitments. Draft orders
are not placed and do not enter the simulation. Purchase orders are received in full
on their expected arrival day; partial fulfillment is not modeled. Revenue is collected
immediately, and no accounts payable/receivable, taxes, or operating expenses are
modeled. Payments happen before that day's sales revenue in the event sequence, and
peak funding measures the maximum cash deficit at both points. Consequently operating
profit is not calculated.

A zero-day lead time means a newly placed replenishment order arrives immediately after
the current day's demand and sales events, because replenishment is evaluated after sales.
It is paid and added to inventory that day, but cannot satisfy demand that has already
occurred; it is available for the next day's sales. Purchase orders already expected on
the current simulation date are received before that day's demand, as in event 1.

The simulation horizon includes its start date and the next `horizon_days - 1` calendar
dates. An existing order due before the start date is treated as overdue and received on
day 1; an order due on a horizon date is received on that day, including the final day.
An order due after the final date remains on order for replenishment-position calculations,
but is not received, paid, or added to inventory within the simulation results. If an
expected date is absent, its arrival date is estimated as `order_date + supplier lead time`.
Simulation and purchase-order dates are compared as calendar dates: offset-aware timestamps
are converted to UTC first, while naive dates/datetimes use their written calendar date
without timezone conversion. The default simulation start uses the host's local calendar date.

## Simplifications & Limitations

| Aspect | Treatment |
|--------|-----------|
| Returns | Not modeled (assumed net sales) |
| Discounts | Not modeled (single selling price per product) |
| Wastage/Spoilage | Not modeled (perpetual shelf life) |
| Taxes | Not modeled (prices are pre-tax) |
| Payment Timing | Supplier payments happen at receipt; revenue is collected immediately |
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
  "methodology_version": "1.1.0",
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
- Supplier Cash Payments, Purchase Commitments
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