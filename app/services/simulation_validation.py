"""Shared validation and resource limits for simulation inputs."""

import json
import math

from app.models.scenario import ScenarioAssumptions


MAX_SIMULATION_HORIZON_DAYS = 365
MAX_SIMULATION_MULTIPLIER = 100
MAX_SIMULATION_OVERRIDE_DAYS = 3650
MAX_SIMULATION_SPIKE_MULTIPLIER = 100
MAX_SIMULATION_SCENARIOS_PER_REQUEST = 10
MAX_SIMULATION_PRODUCTS = 1000
MAX_SIMULATION_PRODUCT_DAYS = 50000
MAX_SIMULATION_SUPPLIERS = 1000
MAX_SIMULATION_PURCHASE_ORDERS = 10000
MAX_SIMULATION_OPEN_ORDER_LINES = 1000
MAX_SIMULATION_SALES_RECORDS = 10000
MAX_IMPORT_ROWS = 10000

_ASSUMPTION_KEYS = set(ScenarioAssumptions().to_dict())
_FLOAT_LIMITS = {
    'demand_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'lead_time_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'selling_price_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'purchase_cost_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'safety_stock_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'reorder_point_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'order_quantity_multiplier': (0, MAX_SIMULATION_MULTIPLIER),
    'price_elasticity': (-10, 10),
}
_OPTIONAL_INTEGER_LIMITS = {
    'lead_time_override': MAX_SIMULATION_OVERRIDE_DAYS,
    'safety_stock_override': MAX_SIMULATION_OVERRIDE_DAYS,
}


def _to_integer(value, field, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError(f'{field} must be a whole number.')
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{field} must be a whole number.')
    if not math.isfinite(numeric) or not numeric.is_integer():
        raise ValueError(f'{field} must be a whole number.')
    result = int(numeric)
    if result < minimum or result > maximum:
        raise ValueError(f'{field} must be between {minimum} and {maximum}.')
    return result


def _to_finite_number(value, field, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError(f'{field} must be a number.')
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{field} must be a number.')
    if not math.isfinite(numeric):
        raise ValueError(f'{field} must be finite.')
    if numeric < minimum or numeric > maximum:
        raise ValueError(f'{field} must be between {minimum} and {maximum}.')
    return numeric


def validate_simulation_assumptions(raw_assumptions):
    """Validate and normalize all fields accepted by ScenarioAssumptions."""
    if not isinstance(raw_assumptions, dict):
        raise ValueError('Assumptions must be an object.')

    unknown = set(raw_assumptions) - _ASSUMPTION_KEYS
    if unknown:
        raise ValueError(f"Unknown assumption: {sorted(unknown)[0]}.")

    values = ScenarioAssumptions().to_dict()
    values.update(raw_assumptions)
    values['horizon_days'] = _to_integer(
        values['horizon_days'],
        'Horizon',
        1,
        MAX_SIMULATION_HORIZON_DAYS,
    )

    for field, maximum in _OPTIONAL_INTEGER_LIMITS.items():
        value = values[field]
        if value is None or value == '':
            values[field] = None
        else:
            values[field] = _to_integer(
                value,
                field.replace('_', ' ').title(),
                0,
                maximum,
            )

    for field, (minimum, maximum) in _FLOAT_LIMITS.items():
        values[field] = _to_finite_number(
            values[field],
            field.replace('_', ' ').title(),
            minimum,
            maximum,
        )

    if not isinstance(values['demand_mode'], str) or values['demand_mode'] not in {
        'fixed',
        'elastic',
    }:
        raise ValueError('Demand mode must be fixed or elastic.')

    spikes = values['demand_spike_days']
    if isinstance(spikes, str):
        try:
            spikes = json.loads(spikes)
        except json.JSONDecodeError:
            raise ValueError('Demand spikes must be valid JSON mapping days to multipliers.')
    if not isinstance(spikes, dict):
        raise ValueError('Demand spikes must be an object mapping days to multipliers.')
    if len(spikes) > values['horizon_days']:
        raise ValueError('There cannot be more demand spikes than simulation days.')

    normalized_spikes = {}
    for day_value, multiplier_value in spikes.items():
        day = _to_integer(day_value, 'Demand spike day', 1, values['horizon_days'])
        if day in normalized_spikes:
            raise ValueError(f'Demand spike day {day} is specified more than once.')
        normalized_spikes[day] = _to_finite_number(
            multiplier_value,
            f'Demand spike multiplier for day {day}',
            0,
            MAX_SIMULATION_SPIKE_MULTIPLIER,
        )
    values['demand_spike_days'] = normalized_spikes
    return ScenarioAssumptions.from_dict(values)


def validate_simulation_collection_sizes(
    products,
    suppliers,
    purchase_orders,
    sales_records,
    horizon_days=MAX_SIMULATION_HORIZON_DAYS,
):
    """Bound simulation work before forecast or event-loop processing."""
    collections = (
        ('Products', products, MAX_SIMULATION_PRODUCTS),
        ('Suppliers', suppliers, MAX_SIMULATION_SUPPLIERS),
        ('Purchase orders', purchase_orders, MAX_SIMULATION_PURCHASE_ORDERS),
        ('Sales records', sales_records, MAX_SIMULATION_SALES_RECORDS),
    )
    for name, records, maximum in collections:
        if not isinstance(records, list):
            raise ValueError(f'{name} must be a list.')
        if len(records) > maximum:
            raise ValueError(f'{name} cannot exceed {maximum} records per simulation.')
    if not products:
        raise ValueError('At least one product is required to run a simulation.')
    if len(products) * horizon_days > MAX_SIMULATION_PRODUCT_DAYS:
        raise ValueError(
            'Simulation cannot exceed '
            f'{MAX_SIMULATION_PRODUCT_DAYS} product-days per scenario.'
        )

    active_order_lines = 0
    for purchase_order in purchase_orders:
        if isinstance(purchase_order, dict) and purchase_order.get('status') == 'ordered':
            items = purchase_order.get('items')
            if not isinstance(items, list):
                raise ValueError('Ordered purchase orders must contain an items list.')
            active_order_lines += len(items)
            if active_order_lines > MAX_SIMULATION_OPEN_ORDER_LINES:
                raise ValueError(
                    'Open purchase orders cannot exceed '
                    f'{MAX_SIMULATION_OPEN_ORDER_LINES} item lines per simulation.'
                )
