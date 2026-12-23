"""Persistence, comparison, and business-isolation tests for saved scenarios."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from bson import ObjectId

from app.models.user import User
from app.routes import dashboard as dashboard_module
from app.routes import scenarios as scenarios_module
from app.services.business_data import BusinessDataService


pytestmark = pytest.mark.integration


class MemoryCollection:
    def __init__(self):
        self.documents = []

    @staticmethod
    def _matches(document, query):
        for key, expected in (query or {}).items():
            actual = document.get(key)
            if isinstance(expected, dict):
                if '$ne' in expected and actual == expected['$ne']:
                    return False
                if '$in' in expected and actual not in expected['$in']:
                    return False
            elif actual != expected:
                return False
        return True

    def find(self, query=None, projection=None):
        return iter(
            deepcopy(document)
            for document in self.documents
            if self._matches(document, query)
        )

    def find_one(self, query=None, projection=None):
        return next(self.find(query, projection), None)

    def insert_one(self, document):
        self.documents.append(deepcopy(document))
        return SimpleNamespace(inserted_id=document['_id'])

    def update_one(self, query, update):
        for document in self.documents:
            if self._matches(document, query):
                document.update(deepcopy(update.get('$set', {})))
                return SimpleNamespace(matched_count=1, modified_count=1)
        return SimpleNamespace(matched_count=0, modified_count=0)

    def update_many(self, query, update):
        matched = 0
        for document in self.documents:
            if self._matches(document, query):
                document.update(deepcopy(update.get('$set', {})))
                matched += 1
        return SimpleNamespace(matched_count=matched, modified_count=matched)

    def delete_one(self, query):
        for index, document in enumerate(self.documents):
            if self._matches(document, query):
                del self.documents[index]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)


class MemoryDatabase:
    def __init__(self):
        self.collections = {}

    def __getattr__(self, name):
        return self[name]

    def __getitem__(self, name):
        if name not in self.collections:
            self.collections[name] = MemoryCollection()
        return self.collections[name]


@pytest.fixture
def scenario_context(app, monkeypatch):
    user_id = ObjectId()
    business_id = ObjectId()
    user = User(
        email='scenario-owner@example.test',
        password='unused-password',
        name='Scenario Owner',
        business_id=business_id,
        role='owner',
        _id=user_id,
    )
    database = MemoryDatabase()
    database.businesses.documents.append({
        '_id': business_id,
        'owner_id': user_id,
        'name': 'Scenario Business',
        'is_active': True,
    })
    data = {
        'products': [{
            'product_id': 'P1',
            'name': 'Test Product',
            'category': 'Food',
            'supplier_id': 'S1',
            'unit_purchase_cost': 10.0,
            'selling_price': 20.0,
            'current_stock': 20,
            'reorder_point': 2,
            'safety_stock': 0,
            'avg_daily_demand': 1.0,
            'unit_of_measure': 'units',
        }],
        'suppliers': [{
            'supplier_id': 'S1',
            'name': 'Test Supplier',
            'lead_time_days': 1,
        }],
        'sales_records': [],
        'purchase_orders': [],
    }

    monkeypatch.setattr(scenarios_module, 'mongo', SimpleNamespace(db=database))
    monkeypatch.setattr(
        BusinessDataService,
        'is_demo_session',
        staticmethod(lambda: False),
    )
    monkeypatch.setattr(
        BusinessDataService,
        'require_current_business',
        classmethod(lambda cls, for_import=False: (business_id, {})),
    )
    monkeypatch.setattr(scenarios_module, 'get_business_data', lambda: deepcopy(data))
    monkeypatch.setattr(app.login_manager, '_user_callback', lambda _: user)
    with app.test_client() as client:
        with client.session_transaction() as session:
            session['_user_id'] = str(user_id)
            session['_fresh'] = True
        yield client, database, business_id, data


def _create(client, name, baseline, assumptions=None):
    return client.post(
        '/scenarios/save',
        json={
            'name': name,
            'description': f'{name} description',
            'is_baseline': baseline,
            'assumptions': assumptions or {'horizon_days': 3},
        },
    )


def test_scenario_creation_persists_results_and_reload_does_not_rerun(scenario_context, monkeypatch):
    client, database, business_id, _ = scenario_context
    response = _create(client, 'Baseline plan', True)

    assert response.status_code == 201
    assert len(database.scenarios.documents) == 1
    saved = database.scenarios.documents[0]
    assert saved['business_id'] == business_id
    assert saved['name'] == 'Baseline plan'
    assert saved['assumptions']['horizon_days'] == 3
    assert saved['source_data_version'].startswith('sha256:')
    assert saved['simulation_start_date'] is not None
    assert saved['methodology_version'] == saved['result']['methodology_version']
    assert saved['result']['simulation_horizon'] == 3

    def unexpected_rerun(*args, **kwargs):
        raise AssertionError('The scenarios page must not rerun saved simulations.')

    monkeypatch.setattr(scenarios_module.SimulationEngine, 'run_simulation', unexpected_rerun)
    reloaded = client.get('/scenarios/')

    assert reloaded.status_code == 200
    assert b'Baseline plan' in reloaded.data


def test_alternatives_can_be_saved_compared_and_explicitly_updated(scenario_context):
    client, database, _, _ = scenario_context
    baseline = _create(client, 'Baseline', True)
    alternative = _create(
        client,
        'Higher price',
        False,
        {'horizon_days': 3, 'selling_price_multiplier': 1.2},
    )
    assert baseline.status_code == alternative.status_code == 201
    assert len(database.scenarios.documents) == 2
    baseline_id = baseline.json['scenario_id']
    alternative_id = alternative.json['scenario_id']

    comparison = client.post('/scenarios/compare', json={'scenario_ids': [alternative_id]})
    assert comparison.status_code == 200
    assert comparison.json['baseline_id'] == baseline_id
    metrics = comparison.json['comparisons'][alternative_id]
    baseline_result = baseline.json['scenario']['result']
    alternative_result = alternative.json['scenario']['result']
    for metric, result_key in (
        ('revenue', 'total_revenue'),
        ('cogs', 'total_cogs'),
        ('gross_profit', 'gross_profit'),
        ('purchasing_expenditure', 'purchasing_expenditure'),
        ('purchase_commitments', 'purchase_commitments'),
        ('ending_inventory_value', 'ending_inventory_value'),
    ):
        assert metrics[metric]['diff'] == (
            alternative_result[result_key] - baseline_result[result_key]
        )

    edit = client.post(
        f'/scenarios/edit/{alternative_id}',
        json={
            'name': 'Edited alternative',
            'description': 'Updated assumptions',
            'is_baseline': False,
            'assumptions': {'horizon_days': 3, 'demand_multiplier': 1.5},
        },
    )
    assert edit.status_code == 200
    assert edit.json['scenario']['name'] == 'Edited alternative'
    assert database.scenarios.find_one({'_id': ObjectId(alternative_id)})['assumptions']['demand_multiplier'] == 1.5

    rerun = client.post(f'/scenarios/rerun/{alternative_id}', json={})
    assert rerun.status_code == 200
    assert rerun.json['scenario']['result']['simulation_horizon'] == 3


def test_dashboard_uses_saved_results_instead_of_placeholder_scenarios(
    scenario_context, monkeypatch
):
    client, database, _, data = scenario_context
    baseline = _create(client, 'Saved baseline', True)
    alternative = _create(
        client,
        'Saved alternative',
        False,
        {'horizon_days': 3, 'demand_multiplier': 1.2},
    )
    assert baseline.status_code == alternative.status_code == 201

    monkeypatch.setattr(
        dashboard_module,
        'mongo',
        SimpleNamespace(db=database),
    )
    dashboard_data = deepcopy(data)
    dashboard_data['business'] = {'name': 'Scenario Business'}
    monkeypatch.setattr(
        dashboard_module,
        'get_business_data',
        lambda: deepcopy(dashboard_data),
    )

    response = client.get('/dashboard/')

    assert response.status_code == 200
    assert b'Saved baseline' in response.data
    assert b'Saved alternative' in response.data
    assert b'Demand +20% Scenario' not in response.data
    expected_profit = f"{baseline.json['scenario']['result']['gross_profit']:,.2f}"
    assert expected_profit.encode() in response.data


def test_validation_rejects_bad_assumptions_without_persisting(scenario_context):
    client, database, _, _ = scenario_context

    response = _create(
        client,
        'Invalid',
        True,
        {'horizon_days': 3, 'demand_multiplier': float('nan')},
    )

    assert response.status_code == 400
    assert 'finite' in response.json['error']
    assert database.scenarios.documents == []


def test_invalid_scenario_edit_does_not_replace_saved_result(scenario_context):
    client, database, _, _ = scenario_context
    saved = _create(client, 'Existing', True, {'horizon_days': 2})
    assert saved.status_code == 201
    before = deepcopy(database.scenarios.documents[0])

    response = client.post(
        f"/scenarios/edit/{saved.json['scenario_id']}",
        json={
            'name': 'Invalid edit',
            'is_baseline': True,
            'assumptions': {'horizon_days': 366},
        },
    )

    assert response.status_code == 400
    assert database.scenarios.documents[0] == before


def test_comparison_rejects_incompatible_horizons(scenario_context):
    client, _, _, _ = scenario_context
    baseline = _create(client, 'Baseline', True, {'horizon_days': 2})
    alternative = _create(client, 'Longer run', False, {'horizon_days': 3})

    response = client.post(
        '/scenarios/compare',
        json={'scenario_ids': [alternative.json['scenario_id']]},
    )

    assert baseline.status_code == alternative.status_code == 201
    assert response.status_code == 409
    assert 'different horizons' in response.json['error']


@pytest.mark.parametrize('operation', ['edit', 'rerun', 'delete'])
def test_other_business_scenarios_cannot_be_read_updated_or_deleted(
    scenario_context, operation
):
    client, database, _, _ = scenario_context
    foreign_id = ObjectId()
    foreign_business_id = ObjectId()
    foreign = {
        '_id': foreign_id,
        'business_id': foreign_business_id,
        'name': 'Private scenario',
        'description': '',
        'assumptions': {'horizon_days': 3},
        'source_data_version': 'private',
        'result': None,
        'status': 'draft',
        'is_baseline': False,
        'methodology_version': '1.1.0',
    }
    database.scenarios.insert_one(foreign)

    if operation == 'edit':
        response = client.post(
            f'/scenarios/edit/{foreign_id}',
            json={
                'name': 'Stolen',
                'is_baseline': False,
                'assumptions': {'horizon_days': 3},
            },
        )
    else:
        response = client.post(f'/scenarios/{operation}/{foreign_id}', json={})

    assert response.status_code == 404
    assert database.scenarios.find_one({'_id': foreign_id})['name'] == 'Private scenario'


def test_delete_is_business_scoped_and_removes_owned_scenario(scenario_context):
    client, database, _, _ = scenario_context
    saved = _create(client, 'Baseline', True)

    response = client.post(f"/scenarios/delete/{saved.json['scenario_id']}", json={})

    assert response.status_code == 200
    assert database.scenarios.documents == []


def test_list_and_comparison_never_expose_other_business_scenarios(scenario_context):
    client, database, _, _ = scenario_context
    baseline = _create(client, 'Owned baseline', True)
    foreign_id = ObjectId()
    database.scenarios.insert_one({
        '_id': foreign_id,
        'business_id': ObjectId(),
        'name': 'Foreign private scenario',
        'description': '',
        'assumptions': {'horizon_days': 3},
        'source_data_version': 'private',
        'result': None,
        'status': 'draft',
        'is_baseline': False,
        'methodology_version': '1.1.0',
    })

    page = client.get('/scenarios/')
    comparison = client.post('/scenarios/compare', json={'scenario_ids': [str(foreign_id)]})

    assert baseline.status_code == 201
    assert b'Foreign private scenario' not in page.data
    assert comparison.status_code == 404
