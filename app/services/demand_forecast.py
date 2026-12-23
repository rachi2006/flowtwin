"""Explainable demand forecasts and chronological baseline evaluation."""

from datetime import date, datetime, timedelta, timezone
import math
from typing import Any, Dict, List


def _calendar_date(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            try:
                value = date.fromisoformat(value)
            except ValueError:
                raise ValueError('Sales dates must be ISO dates or datetimes.')

    if isinstance(value, datetime):
        if value.utcoffset() is not None:
            value = value.astimezone(timezone.utc)
        return value.date()
    if isinstance(value, date):
        return value
    raise ValueError('Sales dates must be dates or datetimes.')


def daily_demand_series(
    sales_records: List[Dict[str, Any]],
    product_id: str,
) -> List[tuple]:
    """Aggregate sales by calendar date and fill gaps between observations with zero."""
    daily_units = {}
    for record in sales_records:
        if str(record.get('product_id')) != str(product_id):
            continue
        if 'date' not in record or 'units_sold' not in record:
            raise ValueError('Matching sales records need date and units_sold values.')
        day = _calendar_date(record['date'])
        try:
            units = float(record['units_sold'])
        except (TypeError, ValueError):
            raise ValueError('Sales units must be finite non-negative numbers.')
        if not math.isfinite(units) or units < 0:
            raise ValueError('Sales units must be finite non-negative numbers.')
        daily_units[day] = daily_units.get(day, 0.0) + units

    if not daily_units:
        return []

    first_day = min(daily_units)
    last_day = max(daily_units)
    day_count = (last_day - first_day).days + 1
    return [
        (first_day + timedelta(days=offset), daily_units.get(
            first_day + timedelta(days=offset), 0.0
        ))
        for offset in range(day_count)
    ]


def forecast_next_day(
    sales_records: List[Dict[str, Any]],
    product_id: str,
    window_days: int = 7,
) -> Dict[str, Any]:
    """Forecast the next unobserved date with an unweighted trailing mean."""
    if window_days < 1:
        raise ValueError('window_days must be at least one.')

    series = daily_demand_series(sales_records, product_id)
    result = {
        'product_id': str(product_id),
        'method': 'trailing_moving_average',
        'window_days': window_days,
        'history_days': len(series),
        'status': 'insufficient_history',
        'forecast': None,
        'as_of_date': series[-1][0].isoformat() if series else None,
        'forecast_date': (
            (series[-1][0] + timedelta(days=1)).isoformat() if series else None
        ),
    }
    if len(series) < window_days:
        return result

    result['forecast'] = sum(value for _, value in series[-window_days:]) / window_days
    result['status'] = 'ok'
    return result


def evaluate_forecast(
    sales_records: List[Dict[str, Any]],
    product_id: str,
    window_days: int = 7,
    test_days: int = 7,
) -> Dict[str, Any]:
    """Evaluate fixed-window moving average against last-day naive forecasts."""
    if window_days < 1 or test_days < 1:
        raise ValueError('window_days and test_days must be at least one.')

    series = daily_demand_series(sales_records, product_id)
    training_days = len(series) - test_days
    result = {
        'status': 'insufficient_history',
        'window_days': window_days,
        'requested_test_days': test_days,
        'evaluated_days': 0,
        'holdout_start': None,
        'holdout_end': None,
        'moving_average': None,
        'naive_last_day': None,
    }
    if training_days < window_days:
        return result

    moving_errors = []
    naive_errors = []
    actual_total = 0.0
    for index in range(training_days, len(series)):
        actual = series[index][1]
        previous = series[index - 1][1]
        moving_average = sum(
            series[position][1]
            for position in range(index - window_days, index)
        ) / window_days
        moving_errors.append(abs(actual - moving_average))
        naive_errors.append(abs(actual - previous))
        actual_total += abs(actual)

    def metrics(errors):
        return {
            'mae': sum(errors) / len(errors),
            'wape': sum(errors) / actual_total * 100 if actual_total else None,
        }

    result.update({
        'status': 'evaluated',
        'evaluated_days': len(moving_errors),
        'holdout_start': series[training_days][0].isoformat(),
        'holdout_end': series[-1][0].isoformat(),
        'moving_average': metrics(moving_errors),
        'naive_last_day': metrics(naive_errors),
    })
    return result
