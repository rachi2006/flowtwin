from types import SimpleNamespace

import pytest

from bson import ObjectId

from app.models.user import User
from app.routes import auth as auth_module


pytestmark = pytest.mark.integration


@pytest.fixture
def login_database(monkeypatch):
    user = User(
        email='owner@example.test',
        password='correct-password',
        name='Test Owner',
        _id=ObjectId(),
    )
    user_data = user.to_dict()

    class UsersCollection:
        def find_one(self, query):
            return user_data if query.get('email') == user_data['email'] else None

        def update_one(self, query, update):
            return SimpleNamespace(matched_count=1)

    monkeypatch.setattr(
        auth_module,
        'mongo',
        SimpleNamespace(db=SimpleNamespace(users=UsersCollection())),
    )
    return user_data


def test_login_preserves_root_relative_next_path(client, login_database):
    response = client.post(
        '/auth/login',
        query_string={'next': '/inventory/products?category=Staples'},
        data={'email': 'owner@example.test', 'password': 'correct-password'},
    )

    assert response.status_code == 302
    assert response.headers['Location'] == '/inventory/products?category=Staples'
    with client.session_transaction() as session:
        assert session['_user_id'] == str(login_database['_id'])


@pytest.mark.parametrize(
    'next_value',
    [
        'https://attacker.example/path',
        '//attacker.example/path',
        'javascript:alert(1)',
        '%2F%2Fattacker.example/path',
        '/%2F%2Fattacker.example/path',
        '/%252F%252Fattacker.example/path',
        '%6Aavascript%3Aalert(1)',
        '/bad%ZZpath',
        r'/\attacker.example/path',
    ],
)
def test_login_rejects_unsafe_next_values(client, login_database, next_value):
    response = client.post(
        '/auth/login',
        query_string={'next': next_value},
        data={'email': 'owner@example.test', 'password': 'correct-password'},
    )

    assert response.status_code == 302
    assert response.headers['Location'] == '/dashboard/'
    with client.session_transaction() as session:
        assert session['_user_id'] == str(login_database['_id'])


def test_login_without_next_uses_dashboard(client, login_database):
    response = client.post(
        '/auth/login',
        data={'email': 'owner@example.test', 'password': 'correct-password'},
    )

    assert response.status_code == 302
    assert response.headers['Location'] == '/dashboard/'


def test_unsafe_next_does_not_authenticate_invalid_login(client, login_database):
    response = client.post(
        '/auth/login',
        query_string={'next': '//attacker.example'},
        data={'email': 'owner@example.test', 'password': 'wrong-password'},
    )

    assert response.status_code == 200
    with client.session_transaction() as session:
        assert '_user_id' not in session


def test_demo_access_starts_temporary_sample_session(client, app):
    app.config['DEMO_MODE_ENABLED'] = True

    login_page = client.get('/auth/login')
    assert login_page.status_code == 200
    assert b'Try the sample store' in login_page.data

    response = client.post('/auth/demo')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/dashboard/')

    with client.session_transaction() as session:
        assert session['_user_id'] == 'demo-user'

    dashboard = client.get('/dashboard/')
    assert dashboard.status_code == 200
    assert b'Demo Mode' in dashboard.data


def test_demo_access_is_hidden_and_rejected_when_disabled(client, app):
    app.config['DEMO_MODE_ENABLED'] = False

    login_page = client.get('/auth/login')
    assert b'Try the sample store' not in login_page.data

    response = client.post('/auth/demo', follow_redirects=True)
    assert response.status_code == 200
    assert b'Demo access is disabled' in response.data

    with client.session_transaction() as session:
        assert '_user_id' not in session
