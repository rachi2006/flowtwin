"""Persistent, business-scoped simulation scenarios."""

import hashlib
import json
from datetime import date, datetime

from bson import ObjectId
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.scenario import Scenario, ScenarioAssumptions
from app.services.business_data import (
    BusinessAccessError,
    BusinessDataService,
    BusinessDataUnavailable,
)
from app.services.simulation_validation import (
    MAX_SIMULATION_SCENARIOS_PER_REQUEST,
    validate_simulation_assumptions,
)
from app.simulation.engine import SimulationEngine

scenarios_bp = Blueprint('scenarios', __name__)

_ASSUMPTION_KEYS = set(ScenarioAssumptions().to_dict())


def get_business_data():
    """Get data for the current business or the explicit demo session."""
    return BusinessDataService.get_current_data()


def _require_business():
    if BusinessDataService.is_demo_session():
        raise BusinessAccessError('Demo mode is read-only. Register a business to save scenarios.')
    return BusinessDataService.require_current_business()


def _require_mutation_business():
    if BusinessDataService.is_demo_session():
        raise BusinessAccessError('Demo mode is read-only. Register a business to save scenarios.')
    return BusinessDataService.require_mutation_access()


def _json_default(value):
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f'Unsupported value for scenario dataset fingerprint: {type(value).__name__}')


def _source_data_version(data):
    """Fingerprint all simulation inputs in a stable order."""
    canonical = {}
    for collection in ('products', 'suppliers', 'sales_records', 'purchase_orders'):
        records = data.get(collection, [])
        canonical[collection] = sorted(
            records,
            key=lambda record: json.dumps(
                record,
                sort_keys=True,
                separators=(',', ':'),
                default=_json_default,
            ),
        )
    serialized = json.dumps(
        canonical,
        sort_keys=True,
        separators=(',', ':'),
        default=_json_default,
    )
    return f"sha256:{hashlib.sha256(serialized.encode('utf-8')).hexdigest()}"


def _validate_assumptions(raw_assumptions):
    return validate_simulation_assumptions(raw_assumptions)


def _parse_scenario_form():
    if request.is_json:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise ValueError('Request body must be a JSON object.')
        unknown = set(payload) - {'name', 'description', 'assumptions', 'is_baseline'}
        if unknown:
            raise ValueError(f"Unknown scenario field: {sorted(unknown)[0]}.")
        name = payload.get('name', '')
        description = payload.get('description', '')
        assumptions_raw = payload.get('assumptions', {})
        baseline_value = payload.get('is_baseline', False)
        if not isinstance(baseline_value, bool):
            raise ValueError('Baseline must be true or false.')
        is_baseline = baseline_value
    else:
        payload = request.form
        allowed_fields = _ASSUMPTION_KEYS | {
            'name', 'description', 'is_baseline', 'csrf_token',
        }
        unknown = set(payload) - allowed_fields
        if unknown:
            raise ValueError(f"Unknown scenario field: {sorted(unknown)[0]}.")
        if any(len(values) > 1 for _, values in payload.lists()):
            raise ValueError('Each scenario field must be provided only once.')
        name = payload.get('name', '')
        description = payload.get('description', '')
        assumptions_raw = {
            key: payload.get(key)
            for key in _ASSUMPTION_KEYS
            if key in payload
        }
        baseline_value = payload.get('is_baseline', '').lower()
        if baseline_value not in {'', 'false', 'off', '0', 'true', 'on', '1'}:
            raise ValueError('Baseline must be true or false.')
        is_baseline = baseline_value in {'true', 'on', '1'}

    if not isinstance(name, str) or not name.strip():
        raise ValueError('Scenario name is required.')
    if len(name.strip()) > 100:
        raise ValueError('Scenario name must be 100 characters or fewer.')
    if not isinstance(description, str) or len(description.strip()) > 2000:
        raise ValueError('Description must be 2,000 characters or fewer.')

    assumptions = _validate_assumptions(assumptions_raw)
    return name.strip(), description.strip(), assumptions, is_baseline


def _run_simulation(data, assumptions):
    if not data.get('products'):
        raise ValueError('Add at least one product to the business inventory before running a scenario.')
    start_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    result = SimulationEngine().run_simulation(
        products=data.get('products', []),
        suppliers=data.get('suppliers', []),
        purchase_orders=data.get('purchase_orders', []),
        sales_records=data.get('sales_records', []),
        assumptions=assumptions,
        start_date=start_date,
    )
    return result, _source_data_version(data), start_date


def _scenario_view(scenario):
    return {
        'id': scenario.id,
        'name': scenario.name,
        'description': scenario.description,
        'assumptions': scenario.assumptions.to_dict(),
        'result': scenario.result.to_dict() if scenario.result else {},
        'status': scenario.status,
        'is_baseline': scenario.is_baseline,
        'source_data_version': scenario.source_data_version,
        'simulation_start_date': scenario.simulation_start_date,
        'methodology_version': scenario.methodology_version,
        'created_at': scenario.created_at,
        'updated_at': scenario.updated_at,
        'run_at': scenario.run_at,
        'comparison': None,
        'comparison_issue': None,
        'comparable': False,
    }


def _comparison_issue(baseline, alternative):
    if not baseline.result or not alternative.result:
        return 'Run both scenarios before comparing them.'
    if not baseline.source_data_version or baseline.source_data_version != alternative.source_data_version:
        return 'Scenarios use different business data. Rerun them against the same dataset.'
    baseline_date = baseline.simulation_start_date
    alternative_date = alternative.simulation_start_date
    try:
        if isinstance(baseline_date, str):
            baseline_date = date.fromisoformat(baseline_date[:10])
        if isinstance(alternative_date, str):
            alternative_date = date.fromisoformat(alternative_date[:10])
    except ValueError:
        return 'Scenario start date metadata is invalid. Rerun both scenarios.'
    if isinstance(baseline_date, datetime):
        baseline_date = baseline_date.date()
    if isinstance(alternative_date, datetime):
        alternative_date = alternative_date.date()
    if not baseline_date or not alternative_date or baseline_date != alternative_date:
        return 'Scenarios started on different dates. Rerun them on the same day to compare.'
    if baseline.methodology_version != alternative.methodology_version:
        return 'Scenarios use different simulation methodology versions. Rerun them before comparing.'
    if baseline.result.simulation_horizon != alternative.result.simulation_horizon:
        return 'Scenarios use different horizons. Match the baseline horizon before comparing.'
    return None


def _render_index(scenarios=None, baseline=None, can_save=False, demo_read_only=False, page_error=None, status=200):
    scenarios = scenarios or []
    comparison_scenarios = [
        scenario for scenario in scenarios
        if scenario['is_baseline'] or scenario['comparable']
    ]
    return render_template(
        'scenarios/index.html',
        scenarios=comparison_scenarios,
        all_scenarios=scenarios,
        baseline=baseline,
        default_assumptions=ScenarioAssumptions().to_dict(),
        has_baseline=baseline is not None,
        can_save=can_save,
        demo_read_only=demo_read_only,
        page_error=page_error,
        default_baseline=baseline is None,
        comparable_count=sum(1 for scenario in scenarios if scenario.get('comparable')),
    ), status


def _build_scenario_list(database, business_id):
    documents = list(database.scenarios.find({'business_id': business_id}))
    documents.sort(key=lambda document: str(document.get('created_at', '')), reverse=True)
    loaded = [Scenario.from_dict(document) for document in documents]
    baseline = next((scenario for scenario in loaded if scenario.is_baseline), None)

    views = []
    for scenario in loaded:
        view = _scenario_view(scenario)
        if baseline and scenario.id != baseline.id:
            issue = _comparison_issue(baseline, scenario)
            view['comparison_issue'] = issue
            view['comparable'] = issue is None
            if not issue:
                view['comparison'] = calculate_comparison(
                    baseline.result.to_dict(),
                    scenario.result.to_dict(),
                )
        views.append(view)
    baseline_view = next((scenario for scenario in views if scenario['is_baseline']), None)
    return views, baseline_view


def _json_or_flash_error(message, status):
    if request.is_json:
        return jsonify({'error': message}), status
    flash(message, 'error')
    return redirect(url_for('scenarios.index'))


def _scenario_id(value):
    try:
        return ObjectId(value)
    except (TypeError, ValueError):
        abort(404)


def _owned_scenario(database, business_id, scenario_id):
    return database.scenarios.find_one({
        '_id': _scenario_id(scenario_id),
        'business_id': business_id,
    })


def _set_baseline(database, business_id, scenario_id):
    now = datetime.utcnow()
    database.scenarios.update_one(
        {'_id': scenario_id, 'business_id': business_id},
        {'$set': {'is_baseline': True, 'updated_at': now}},
    )
    database.scenarios.update_many(
        {
            'business_id': business_id,
            '_id': {'$ne': scenario_id},
            'is_baseline': True,
        },
        {'$set': {'is_baseline': False, 'updated_at': now}},
    )


def _scenario_response(scenario, status=200):
    if request.is_json:
        return jsonify({
            'success': True,
            'scenario_id': scenario.id,
            'scenario': _scenario_view(scenario),
        }), status
    return redirect(url_for('scenarios.index'))


@scenarios_bp.route('/')
@login_required
def index():
    """Show persisted scenarios without rerunning their saved simulations."""
    if BusinessDataService.is_demo_session():
        return _render_index(demo_read_only=True)

    try:
        business_id, _ = _require_business()
        get_business_data()
        scenarios, baseline = _build_scenario_list(mongo.db, business_id)
        return _render_index(scenarios, baseline, can_save=True)
    except BusinessAccessError as error:
        return _render_index(page_error=str(error), status=403)
    except BusinessDataUnavailable as error:
        return _render_index(page_error=str(error), status=503)
    except PyMongoError as error:
        current_app.logger.error('Scenario list could not be loaded (%s).', type(error).__name__)
        return _render_index(page_error='Saved scenarios or business data are unavailable.', status=503)


def calculate_comparison(baseline: dict, alternative: dict) -> dict:
    """Calculate comparison metrics between two persisted simulation results."""
    def safe_pct_diff(alt, base):
        if base == 0:
            return None
        return ((alt - base) / abs(base)) * 100

    metrics = {
        'revenue': 'total_revenue',
        'cogs': 'total_cogs',
        'gross_profit': 'gross_profit',
        'purchasing_expenditure': 'purchasing_expenditure',
        'purchase_commitments': 'purchase_commitments',
        'ending_stock': 'ending_stock',
        'ending_inventory_value': 'ending_inventory_value',
        'stockout_days': 'stockout_days',
        'unmet_demand_units': 'unmet_demand_units',
        'demand_fulfillment_rate': 'demand_fulfillment_rate',
        'peak_funding_requirement': 'peak_funding_requirement',
    }
    comparison = {}
    for label, key in metrics.items():
        base = baseline.get(key, 0)
        alternative_value = alternative.get(key, 0)
        comparison[label] = {
            'baseline': base,
            'alternative': alternative_value,
            'diff': alternative_value - base,
            'pct': safe_pct_diff(alternative_value, base),
        }
    return comparison


@scenarios_bp.route('/compare', methods=['POST'])
@login_required
def compare_scenarios():
    """Compare selected saved scenarios against this business's baseline."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get('scenario_ids'), list):
        return jsonify({'error': 'Provide scenario_ids as a JSON list.'}), 400
    unknown = set(payload) - {'scenario_ids'}
    if unknown:
        return jsonify({'error': f"Unknown comparison field: {sorted(unknown)[0]}."}), 400
    if not payload['scenario_ids']:
        return jsonify({'error': 'Select at least one alternative scenario.'}), 400
    if len(payload['scenario_ids']) > MAX_SIMULATION_SCENARIOS_PER_REQUEST:
        return jsonify({
            'error': (
                'Compare no more than '
                f'{MAX_SIMULATION_SCENARIOS_PER_REQUEST} scenarios per request.'
            ),
        }), 400

    try:
        business_id, _ = _require_business()
    except BusinessAccessError as error:
        return jsonify({'error': str(error)}), 403
    except BusinessDataUnavailable as error:
        return jsonify({'error': str(error)}), 503
    except PyMongoError as error:
        current_app.logger.error('Scenario comparison access check failed (%s).', type(error).__name__)
        return jsonify({'error': 'Business data is unavailable.'}), 503

    database = mongo.db
    try:
        baseline_document = database.scenarios.find_one({
            'business_id': business_id,
            'is_baseline': True,
        })
    except PyMongoError as error:
        current_app.logger.error('Scenario comparison baseline lookup failed (%s).', type(error).__name__)
        return jsonify({'error': 'Saved scenarios are unavailable.'}), 503
    if baseline_document is None:
        return jsonify({'error': 'Save a baseline scenario before comparing alternatives.'}), 409
    baseline = Scenario.from_dict(baseline_document)

    try:
        ids = list(dict.fromkeys(_scenario_id(value) for value in payload['scenario_ids']))
    except (TypeError, ValueError):
        return jsonify({'error': 'One or more scenario IDs are invalid.'}), 400
    ids = [scenario_id for scenario_id in ids if scenario_id != ObjectId(baseline.id)]
    if not ids:
        return jsonify({'error': 'Select at least one alternative to the baseline.'}), 400

    try:
        documents = list(database.scenarios.find({
            '_id': {'$in': ids},
            'business_id': business_id,
        }))
    except PyMongoError as error:
        current_app.logger.error('Scenario comparison lookup failed (%s).', type(error).__name__)
        return jsonify({'error': 'Saved scenarios are unavailable.'}), 503
    if {document['_id'] for document in documents} != set(ids):
        return jsonify({'error': 'A selected scenario was not found for this business.'}), 404

    comparisons = {}
    for document in documents:
        alternative = Scenario.from_dict(document)
        issue = _comparison_issue(baseline, alternative)
        if issue:
            return jsonify({'error': issue, 'scenario_id': alternative.id}), 409
        comparisons[alternative.id] = calculate_comparison(
            baseline.result.to_dict(),
            alternative.result.to_dict(),
        )
    return jsonify({
        'success': True,
        'baseline_id': baseline.id,
        'comparisons': comparisons,
    })


@scenarios_bp.route('/save', methods=['POST'])
@login_required
def save_scenario():
    """Create and persist a new named scenario without overwriting existing records."""
    try:
        name, description, assumptions, is_baseline = _parse_scenario_form()
    except ValueError as error:
        return _json_or_flash_error(str(error), 400)

    try:
        business_id, _ = _require_mutation_business()
        data = get_business_data()
        database = mongo.db
        if not is_baseline and database.scenarios.find_one({
            'business_id': business_id,
            'is_baseline': True,
        }) is None:
            return _json_or_flash_error('Create the first scenario as the comparison baseline.', 400)
        result, source_version, start_date = _run_simulation(data, assumptions)
        scenario = Scenario(
            business_id=business_id,
            name=name,
            description=description,
            assumptions=assumptions,
            source_data_version=source_version,
            result=result,
            status=Scenario.STATUS_COMPLETED,
            is_baseline=is_baseline,
            _id=ObjectId(),
            simulation_start_date=start_date,
        )
        scenario.run_at = result.run_at
        scenario.methodology_version = result.methodology_version
        database.scenarios.insert_one(scenario.to_dict())
        if is_baseline:
            _set_baseline(database, business_id, ObjectId(scenario.id))
    except BusinessAccessError as error:
        return _json_or_flash_error(str(error), 403)
    except BusinessDataUnavailable as error:
        return _json_or_flash_error(str(error), 503)
    except PyMongoError as error:
        current_app.logger.error('Scenario could not be saved (%s).', type(error).__name__)
        return _json_or_flash_error('Scenario could not be saved. No existing scenario was replaced.', 503)
    except (ValueError, TypeError, KeyError, OverflowError, ZeroDivisionError) as error:
        return _json_or_flash_error(f'Simulation could not be run: {error}', 400)

    if not request.is_json:
        flash('Scenario saved with its simulation results.', 'success')
    return _scenario_response(scenario, 201)


@scenarios_bp.route('/edit/<scenario_id>', methods=['POST'])
@login_required
def edit_scenario(scenario_id):
    """Update an owned scenario's assumptions and save a fresh result."""
    try:
        name, description, assumptions, is_baseline = _parse_scenario_form()
        business_id, _ = _require_mutation_business()
    except ValueError as error:
        return _json_or_flash_error(str(error), 400)
    except BusinessAccessError as error:
        return _json_or_flash_error(str(error), 403)
    except BusinessDataUnavailable as error:
        return _json_or_flash_error(str(error), 503)
    except PyMongoError as error:
        current_app.logger.error('Scenario edit access check failed (%s).', type(error).__name__)
        return _json_or_flash_error('Business data is unavailable.', 503)

    database = mongo.db
    try:
        existing = _owned_scenario(database, business_id, scenario_id)
    except PyMongoError as error:
        current_app.logger.error('Scenario edit lookup failed (%s).', type(error).__name__)
        return _json_or_flash_error('Saved scenario is unavailable.', 503)
    if existing is None:
        abort(404)
    if not is_baseline and existing.get('is_baseline'):
        other_baseline = database.scenarios.find_one({
            'business_id': business_id,
            'is_baseline': True,
            '_id': {'$ne': existing['_id']},
        })
        if other_baseline is None:
            return _json_or_flash_error('Keep a baseline or designate another scenario as the baseline.', 400)

    try:
        data = get_business_data()
        result, source_version, start_date = _run_simulation(data, assumptions)
        scenario = Scenario.from_dict(existing)
        scenario.name = name
        scenario.description = description
        scenario.assumptions = assumptions
        scenario.source_data_version = source_version
        scenario.result = result
        scenario.status = Scenario.STATUS_COMPLETED
        scenario.is_baseline = is_baseline
        scenario.updated_at = datetime.utcnow()
        scenario.run_at = result.run_at
        scenario.methodology_version = result.methodology_version
        scenario.simulation_start_date = start_date
        update = scenario.to_dict()
        for key in ('_id', 'business_id', 'created_at'):
            update.pop(key, None)
        updated = database.scenarios.update_one(
            {'_id': existing['_id'], 'business_id': business_id},
            {'$set': update},
        )
        if updated.matched_count != 1:
            abort(404)
        if is_baseline:
            _set_baseline(database, business_id, existing['_id'])
    except PyMongoError as error:
        current_app.logger.error('Scenario could not be updated (%s).', type(error).__name__)
        return _json_or_flash_error('Scenario could not be updated. The existing saved result was retained.', 503)
    except (ValueError, TypeError, KeyError, OverflowError, ZeroDivisionError) as error:
        return _json_or_flash_error(f'Simulation could not be run: {error}', 400)

    if not request.is_json:
        flash('Scenario updated and rerun.', 'success')
    return _scenario_response(scenario)


@scenarios_bp.route('/rerun/<scenario_id>', methods=['POST'])
@login_required
def rerun_scenario(scenario_id):
    """Rerun an owned scenario using current business inputs."""
    try:
        business_id, _ = _require_mutation_business()
    except BusinessAccessError as error:
        return _json_or_flash_error(str(error), 403)
    except BusinessDataUnavailable as error:
        return _json_or_flash_error(str(error), 503)
    except PyMongoError as error:
        current_app.logger.error('Scenario rerun access check failed (%s).', type(error).__name__)
        return _json_or_flash_error('Business data is unavailable.', 503)

    database = mongo.db
    try:
        existing = _owned_scenario(database, business_id, scenario_id)
    except PyMongoError as error:
        current_app.logger.error('Scenario rerun lookup failed (%s).', type(error).__name__)
        return _json_or_flash_error('Saved scenario is unavailable.', 503)
    if existing is None:
        abort(404)

    try:
        scenario = Scenario.from_dict(existing)
        assumptions = _validate_assumptions(scenario.assumptions.to_dict())
        data = get_business_data()
        result, source_version, start_date = _run_simulation(data, assumptions)
        update = {
            'assumptions': assumptions.to_dict(),
            'result': result.to_dict(),
            'source_data_version': source_version,
            'simulation_start_date': start_date,
            'methodology_version': result.methodology_version,
            'status': Scenario.STATUS_COMPLETED,
            'run_at': result.run_at,
            'updated_at': datetime.utcnow(),
        }
        saved = database.scenarios.update_one(
            {'_id': existing['_id'], 'business_id': business_id},
            {'$set': update},
        )
        if saved.matched_count != 1:
            abort(404)
        scenario = Scenario.from_dict({**existing, **update})
    except PyMongoError as error:
        current_app.logger.error('Scenario rerun failed (%s).', type(error).__name__)
        return _json_or_flash_error('Scenario could not be rerun. The previously saved result was retained.', 503)
    except (ValueError, TypeError, KeyError, OverflowError, ZeroDivisionError) as error:
        return _json_or_flash_error(f'Scenario could not be rerun: {error}', 400)

    if not request.is_json:
        flash('Scenario rerun and saved against the current business data.', 'success')
    return _scenario_response(scenario)


@scenarios_bp.route('/delete/<scenario_id>', methods=['POST'])
@login_required
def delete_scenario(scenario_id):
    """Delete only a scenario owned by the authenticated business."""
    try:
        business_id, _ = _require_mutation_business()
    except BusinessAccessError as error:
        return _json_or_flash_error(str(error), 403)
    except BusinessDataUnavailable as error:
        return _json_or_flash_error(str(error), 503)
    except PyMongoError as error:
        current_app.logger.error('Scenario delete access check failed (%s).', type(error).__name__)
        return _json_or_flash_error('Business data is unavailable.', 503)

    try:
        deleted = mongo.db.scenarios.delete_one({
            '_id': _scenario_id(scenario_id),
            'business_id': business_id,
        })
    except PyMongoError as error:
        current_app.logger.error('Scenario delete failed (%s).', type(error).__name__)
        return _json_or_flash_error('Scenario could not be deleted.', 503)
    if deleted.deleted_count != 1:
        abort(404)
    if request.is_json:
        return jsonify({'success': True})
    flash('Scenario deleted.', 'success')
    return redirect(url_for('scenarios.index'))
