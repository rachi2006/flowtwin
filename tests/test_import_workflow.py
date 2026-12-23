"""Persistence and tenant-isolation tests for imports."""

from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace

import pytest
from bson import ObjectId
from flask_login import login_user
from pymongo.errors import DuplicateKeyError

from app.models.user import User
from app.routes import import_data as import_data_module
from app.services import business_data as business_data_module
from app.services.demo_data import DemoDataService


class MemoryCollection:
    def __init__(self):
        self.documents = []
        self.fail_on_insert = None
        self.fail_on_delete = False
        self.insert_count = 0

    @staticmethod
    def _matches(document, query):
        for key, value in (query or {}).items():
            if isinstance(value, dict) and '$ne' in value:
                if document.get(key) == value['$ne']:
                    return False
            elif document.get(key) != value:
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

    def create_index(self, fields, unique=False, name=None):
        return name

    def insert_one(self, document):
        self.insert_count += 1
        if self.fail_on_insert == self.insert_count:
            raise RuntimeError('simulated database failure')
        if self.find_one({'_id': document['_id']}) is not None:
            raise DuplicateKeyError('duplicate key')
        self.documents.append(deepcopy(document))
        return SimpleNamespace(inserted_id=document['_id'])

    def insert_many(self, documents):
        for document in documents:
            self.insert_one(document)
        return SimpleNamespace(inserted_ids=[document['_id'] for document in documents])

    def update_one(self, query, update):
        for document in self.documents:
            if self._matches(document, query):
                document.update(deepcopy(update.get('$set', {})))
                return SimpleNamespace(matched_count=1, modified_count=1)
        return SimpleNamespace(matched_count=0, modified_count=0)

    def delete_one(self, query):
        if self.fail_on_delete:
            raise RuntimeError('simulated rollback failure')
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
def import_context(app, monkeypatch):
    user_id = ObjectId()
    business_id = ObjectId()
    user = User(
        email='owner@example.test',
        password='unused-password',
        name='Business Owner',
        business_id=business_id,
        role='owner',
        _id=user_id,
    )
    database = MemoryDatabase()
    database.businesses.documents.append({
        '_id': business_id,
        'owner_id': user_id,
        'name': 'Test Business',
        'is_active': True,
    })
    supplier_id = ObjectId()
    product_id = ObjectId()
    database.suppliers.documents.append({
        '_id': supplier_id,
        'business_id': business_id,
        'supplier_id': 'SUP001',
        'name': 'Existing Supplier',
    })
    database.products.documents.append({
        '_id': product_id,
        'business_id': business_id,
        'product_id': 'PROD001',
        'supplier_id': supplier_id,
        'name': 'Existing Product',
        'category': 'Food',
        'unit_purchase_cost': 10.0,
        'selling_price': 25.0,
        'current_stock': 20,
        'reorder_point': 5,
        'safety_stock': 2,
        'avg_daily_demand': 1.0,
        'unit_of_measure': 'units',
    })
    database.products.documents.append({
        '_id': ObjectId(),
        'business_id': ObjectId(),
        'product_id': 'OTHER-BUSINESS-PRODUCT',
        'supplier_id': ObjectId(),
        'name': 'Other Business Product',
        'category': 'Food',
        'unit_purchase_cost': 5.0,
        'selling_price': 10.0,
        'current_stock': 10,
        'reorder_point': 2,
        'safety_stock': 1,
        'avg_daily_demand': 1.0,
        'unit_of_measure': 'units',
    })

    monkeypatch.setattr(
        import_data_module,
        'mongo',
        SimpleNamespace(db=database),
    )
    monkeypatch.setattr(
        business_data_module,
        'mongo',
        SimpleNamespace(db=database),
    )
    monkeypatch.setattr(app.login_manager, '_user_callback', lambda _: user)
    with app.test_client() as client:
        with client.session_transaction() as session:
            session['_user_id'] = str(user_id)
            session['_fresh'] = True
        yield client, database, user, business_id


@pytest.fixture
def demo_seed_context(app, monkeypatch):
    database = MemoryDatabase()
    user = User(
        email='demo@example.test',
        password='unused-password',
        name='Demo User',
        _id=ObjectId(),
    )
    app.config['DEMO_MODE_ENABLED'] = True
    monkeypatch.setattr(
        import_data_module,
        'mongo',
        SimpleNamespace(db=database),
    )
    monkeypatch.setattr(app.login_manager, '_user_callback', lambda _: user)
    monkeypatch.setattr(
        business_data_module.BusinessDataService,
        'is_demo_session',
        staticmethod(lambda: True),
    )
    with app.test_client() as client:
        with client.session_transaction() as session:
            session['_user_id'] = str(user.get_id())
            session['_fresh'] = True
        yield client, database


@pytest.mark.parametrize(
    ('entity_type', 'filename', 'csv_content', 'collection_name'),
    [
        (
            'suppliers',
            'suppliers.csv',
            'supplier_id,name,email\nSUP002,New Supplier,new@example.test\n',
            'suppliers',
        ),
        (
            'products',
            'products.csv',
            'product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point\n'
            'PROD002,New Product,Food,SUP001,10,15,20,5\n',
            'products',
        ),
        (
            'sales',
            'sales.csv',
            'product_id,date,units_sold,unit_price,revenue\nPROD001,2025-01-15,2,25,50\n',
            'sales_records',
        ),
        (
            'purchase_orders',
            'purchase_orders.csv',
            'order_id,supplier_id,product_id,quantity,unit_cost,order_date,expected_date,status\n'
            'PO002,SUP001,PROD001,4,10,2025-01-01,2025-01-05,ordered\n',
            'purchase_orders',
        ),
    ],
)
def test_confirm_import_persists_supported_entities(
    import_context, entity_type, filename, csv_content, collection_name
):
    client, database, _, business_id = import_context
    existing_ids = {
        document['_id'] for document in database[collection_name].documents
    }
    response = client.post(
        '/import/confirm',
        data={
            'entity_type': entity_type,
            'file': (BytesIO(csv_content.encode()), filename),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 200, response.json
    assert response.json['accepted'] == response.json['imported'] == 1
    imported = [
        document for document in database[collection_name].documents
        if document.get('business_id') == business_id and document['_id'] not in existing_ids
    ]
    assert len(imported) == 1
    assert imported[0]['business_id'] == business_id
    if entity_type == 'products':
        assert imported[0]['supplier_id'] == database.suppliers.documents[0]['_id']
    if entity_type == 'sales':
        assert imported[0]['product_id'] == database.products.documents[0]['_id']
    if entity_type == 'purchase_orders':
        assert imported[0]['items'][0]['product_id'] == database.products.documents[0]['_id']


def test_invalid_rows_do_not_save_any_records(import_context):
    client, database, _, business_id = import_context
    response = client.post(
        '/import/confirm',
        data={
            'entity_type': 'products',
            'file': (
                BytesIO(
                    b'product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point\n'
                    b'PROD002,New Product,Food,SUP001,10,15,1.5,5\n'
                ),
                'products.csv',
            ),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 422
    assert response.json['rejected'] == 1
    assert any(error['field'] == 'current_stock' for error in response.json['errors'])
    assert not [
        document for document in database.products.documents
        if document.get('business_id') == business_id and document.get('product_id') == 'PROD002'
    ]
    assert not database.import_batches.documents


def test_mixed_valid_and_invalid_rows_do_not_create_partial_import(import_context):
    client, database, _, business_id = import_context
    response = client.post(
        '/import/confirm',
        data={
            'entity_type': 'products',
            'file': (
                BytesIO(
                    b'product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point\n'
                    b'PROD002,Valid Product,Food,SUP001,10,15,20,5\n'
                    b'PROD003,Invalid Product,Food,SUP001,10,15,1.5,5\n'
                ),
                'products.csv',
            ),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 422
    assert response.json['accepted'] == 1
    assert response.json['rejected'] == 1
    assert any(error['row'] == 3 and error['field'] == 'current_stock'
               for error in response.json['errors'])
    assert not [
        document for document in database.products.documents
        if document.get('business_id') == business_id
        and document.get('product_id') in {'PROD002', 'PROD003'}
    ]
    assert not database.import_batches.documents


@pytest.mark.parametrize(
    ('content', 'expected_error'),
    [
        (b'', 'empty'),
        (b'supplier_id,name\nSUP002,"unfinished', 'malformed'),
    ],
)
def test_fatal_file_errors_are_reported_without_reserving_import(
    import_context, content, expected_error
):
    client, database, _, _ = import_context
    response = client.post(
        '/import/confirm',
        data={
            'entity_type': 'suppliers',
            'file': (BytesIO(content), 'suppliers.csv'),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 400
    assert expected_error in response.json['fatal_error'].lower()
    assert 'No data was changed.' in response.json['error']
    assert not database.import_batches.documents
    assert not database.suppliers.documents[1:]


def test_oversized_import_file_is_rejected_before_reading_or_saving(
    app, import_context, monkeypatch
):
    client, database, _, business_id = import_context
    monkeypatch.setitem(app.config, 'MAX_IMPORT_FILE_SIZE', 32)
    response = client.post(
        '/import/confirm',
        data={
            'entity_type': 'suppliers',
            'file': (BytesIO(b'supplier_id,name\n' + (b'x' * 64)), 'suppliers.csv'),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 400
    assert 'maximum import file size' in response.json['error'].lower()
    assert 'No data was changed.' in response.json['error']
    assert not database.import_batches.documents
    assert not [
        document for document in database.suppliers.documents
        if document.get('business_id') == business_id
        and document.get('supplier_id') == 'SUP002'
    ]


def test_duplicate_submission_is_rejected_without_writing_twice(import_context):
    client, database, _, business_id = import_context
    source = (
        b'product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point\n'
        b'PROD002,New Product,Food,SUP001,10,15,20,5\n'
    )
    first = client.post(
        '/import/confirm',
        data={'entity_type': 'products', 'file': (BytesIO(source), 'products.csv')},
        content_type='multipart/form-data',
    )
    second = client.post(
        '/import/confirm',
        data={'entity_type': 'products', 'file': (BytesIO(source), 'products.csv')},
        content_type='multipart/form-data',
    )

    assert first.status_code == 200
    assert second.status_code == 409
    assert len([
        document for document in database.products.documents
        if document.get('business_id') == business_id and document.get('product_id') == 'PROD002'
    ]) == 1


def test_demo_seed_is_business_scoped_and_repeatable(demo_seed_context):
    client, database = demo_seed_context
    real_business_id = ObjectId()
    database.businesses.documents.append({
        '_id': real_business_id,
        'name': 'Real Business',
        'slug': 'real-business',
        'owner_id': ObjectId(),
        'is_demo': False,
        'is_active': True,
    })
    collection_names = ('suppliers', 'products', 'sales_records', 'purchase_orders')
    for collection_name in collection_names:
        database[collection_name].documents.append({
            '_id': ObjectId(),
            'business_id': real_business_id,
            'sentinel': f'keep-{collection_name}',
        })
    original_real_records = {
        collection_name: deepcopy(database[collection_name].documents)
        for collection_name in collection_names
    }

    first = client.post('/import/demo/load')

    assert first.status_code == 302
    demo_business = database.businesses.find_one({
        'slug': DemoDataService.BUSINESS_SLUG,
    })
    assert demo_business['is_demo'] is True
    assert demo_business['owner_id'] is None
    demo_business_id = demo_business['_id']
    first_business_snapshot = deepcopy(database.businesses.documents)
    first_snapshot = {}
    for collection_name in collection_names:
        documents = database[collection_name].documents
        assert [
            document for document in documents
            if document['business_id'] == real_business_id
        ] == original_real_records[collection_name]
        demo_records = [
            document for document in documents
            if document['business_id'] == demo_business_id
        ]
        assert demo_records
        first_snapshot[collection_name] = deepcopy(documents)

    second = client.post('/import/demo/load')

    assert second.status_code == 302
    assert database.businesses.documents == first_business_snapshot
    for collection_name in collection_names:
        assert database[collection_name].documents == first_snapshot[collection_name]


def test_demo_seed_refuses_a_real_business_using_reserved_demo_slug(demo_seed_context):
    client, database = demo_seed_context
    real_business_id = ObjectId()
    database.businesses.documents.append({
        '_id': real_business_id,
        'name': 'Real Business',
        'slug': DemoDataService.BUSINESS_SLUG,
        'owner_id': ObjectId(),
        'is_demo': False,
        'is_active': True,
    })

    response = client.post('/import/demo/load')

    assert response.status_code == 302
    assert len(database.businesses.documents) == 1
    for collection_name in ('suppliers', 'products', 'sales_records', 'purchase_orders'):
        assert database[collection_name].documents == []
    with client.session_transaction() as session:
        assert any(
            'No data was changed.' in message
            for _, message in session['_flashes']
        )


def test_real_business_session_cannot_seed_demo_data(import_context):
    client, database, _, _ = import_context
    businesses_before = deepcopy(database.businesses.documents)
    collections_before = {
        name: deepcopy(database[name].documents)
        for name in ('suppliers', 'products', 'sales_records', 'purchase_orders')
    }

    response = client.post('/import/demo/load')

    assert response.status_code == 302
    assert database.businesses.documents == businesses_before
    for collection_name, records in collections_before.items():
        assert database[collection_name].documents == records


def test_real_business_data_context_excludes_persisted_demo_records(
    app, import_context
):
    _, database, user, business_id = import_context
    demo_business_id = ObjectId()
    database.businesses.documents.append({
        '_id': demo_business_id,
        'name': 'Demo Business',
        'slug': DemoDataService.BUSINESS_SLUG,
        'owner_id': None,
        'is_demo': True,
        'is_active': True,
    })
    database.products.documents.append({
        '_id': ObjectId(),
        'business_id': demo_business_id,
        'product_id': 'DEMO-ONLY',
        'supplier_id': ObjectId(),
        'name': 'Demo-only Product',
        'category': 'Food',
        'unit_purchase_cost': 1.0,
        'selling_price': 2.0,
        'current_stock': 1,
        'reorder_point': 0,
        'safety_stock': 0,
    })

    with app.test_request_context('/'):
        login_user(user)
        data = business_data_module.BusinessDataService.get_current_data()

    assert {product['product_id'] for product in data['products']} == {'PROD001'}


def test_viewer_cannot_import(import_context):
    client, database, user, _ = import_context
    user.role = 'viewer'
    response = client.post(
        '/import/confirm',
        data={
            'entity_type': 'suppliers',
            'file': (BytesIO(b'supplier_id,name\nSUP002,New Supplier\n'), 'suppliers.csv'),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 403
    assert not database.import_batches.documents


def test_downstream_dashboard_uses_business_data_not_demo(import_context):
    client, _, _, _ = import_context
    response = client.get('/dashboard/')

    assert response.status_code == 200
    assert b'Test Business' in response.data
    assert b'Existing Product' in response.data
    assert b"Sharma&#39;s Grocery Store" not in response.data


def test_business_inventory_api_serializes_only_business_fields(import_context):
    client, _, _, _ = import_context
    response = client.get('/api/inventory/products')

    assert response.status_code == 200
    products = response.json['products']
    assert len(products) == 1
    assert products[0]['product_id'] == 'PROD001'
    assert products[0]['supplier_name'] == 'Existing Supplier'
    assert '_id' not in products[0]
    assert 'business_id' not in products[0]


def test_database_failure_rolls_back_only_this_import(import_context):
    client, database, _, business_id = import_context
    database.products.fail_on_insert = 2
    source = (
        b'product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point\n'
        b'PROD002,First,Food,SUP001,10,15,20,5\n'
        b'PROD003,Second,Food,SUP001,10,15,20,5\n'
    )
    response = client.post(
        '/import/confirm',
        data={'entity_type': 'products', 'file': (BytesIO(source), 'products.csv')},
        content_type='multipart/form-data',
    )

    assert response.status_code == 500
    assert response.json['error'] == 'Database save failed. All records from this import were rolled back.'
    assert not [
        document for document in database.products.documents
        if document.get('business_id') == business_id
        and document.get('product_id') in {'PROD002', 'PROD003'}
    ]
    assert not database.import_batches.documents


def test_incomplete_rollback_reports_possible_partial_import(import_context):
    client, database, _, business_id = import_context
    database.products.fail_on_insert = 2
    database.products.fail_on_delete = True
    source = (
        b'product_id,name,category,supplier_id,unit_purchase_cost,selling_price,current_stock,reorder_point\n'
        b'PROD002,First,Food,SUP001,10,15,20,5\n'
        b'PROD003,Second,Food,SUP001,10,15,20,5\n'
    )
    response = client.post(
        '/import/confirm',
        data={'entity_type': 'products', 'file': (BytesIO(source), 'products.csv')},
        content_type='multipart/form-data',
    )

    assert response.status_code == 500
    assert 'up to 2 records may remain' in response.json['error']
    batch = database.import_batches.documents[0]
    assert batch['status'] == 'rollback_incomplete'
    assert batch['business_id'] == business_id
