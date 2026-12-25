import re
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
        def create_index(self, *args, **kwargs):
            return None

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


@pytest.fixture
def google_database(app, monkeypatch):
    class Collection:
        def __init__(self):
            self.documents = []

        def create_index(self, *args, **kwargs):
            return None

        def find_one(self, query):
            return next(
                (
                    document for document in self.documents
                    if all(document.get(key) == value for key, value in query.items())
                ),
                None,
            )

        def insert_one(self, document):
            self.documents.append(dict(document))
            return SimpleNamespace(inserted_id=document['_id'])

        def update_one(self, query, update):
            document = self.find_one(query)
            if document:
                document.update(update.get('$set', {}))
            return SimpleNamespace(matched_count=1 if document else 0)

        def delete_one(self, query):
            document = self.find_one(query)
            if document:
                self.documents.remove(document)
            return SimpleNamespace(deleted_count=1 if document else 0)

    users = Collection()
    businesses = Collection()
    monkeypatch.setattr(
        auth_module,
        'mongo',
        SimpleNamespace(db=SimpleNamespace(users=users, businesses=businesses)),
    )
    monkeypatch.setattr(auth_module, '_ensure_user_indexes', lambda: None)
    app.config['GOOGLE_CLIENT_ID'] = 'client-id.apps.googleusercontent.com'
    return SimpleNamespace(users=users, businesses=businesses)


def _google_claims(subject, email, **overrides):
    return {
        'sub': subject,
        'email': email,
        'email_verified': True,
        'nonce': 'test-google-nonce',
        'name': f'User {subject}',
        'picture': 'https://example.test/profile.png',
        **overrides,
    }


def _post_google_callback(client, credential):
    with client.session_transaction() as session:
        session['google_nonce'] = 'test-google-nonce'
    return client.post(
        '/auth/google/callback',
        json={'credential': credential},
    )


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


def test_google_first_sign_in_creates_user_and_business(
    app, client, google_database, monkeypatch
):
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims('google-sub-1', 'new@example.test'),
    )
    with client.session_transaction() as session:
        session['pre_auth_state'] = 'discard-me'
        session['google_nonce'] = 'test-google-nonce'

    response = client.post('/auth/google/callback', json={
        'credential': 'verified-by-mocked-google-auth',
    })

    assert response.status_code == 200
    assert response.get_json()['redirect_url'] == '/dashboard/'
    assert len(google_database.users.documents) == 1
    assert len(google_database.businesses.documents) == 1
    created_user = google_database.users.documents[0]
    assert created_user['auth_provider'] == 'google'
    assert created_user['google_sub'] == 'google-sub-1'
    assert created_user['email'] == 'new@example.test'
    assert created_user['profile_image'] == 'https://example.test/profile.png'
    assert created_user['business_id'] == google_database.businesses.documents[0]['_id']
    with client.session_transaction() as session:
        assert session['_user_id'] == str(created_user['_id'])
        assert 'pre_auth_state' not in session


def test_returning_google_user_uses_subject_without_creating_duplicate(
    client, google_database, monkeypatch
):
    existing = User(
        email='returning@example.test',
        password='not-used',
        name='Returning User',
        _id=ObjectId(),
        auth_provider='google',
        google_sub='google-sub-returning',
    ).to_dict()
    google_database.users.documents.append(existing)
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims(
            'google-sub-returning',
            'returning@example.test',
        ),
    )

    response = _post_google_callback(client, 'verified-by-mocked-google-auth')

    assert response.status_code == 200
    assert response.get_json()['redirect_url'] == '/dashboard/'
    assert len(google_database.users.documents) == 1
    assert len(google_database.businesses.documents) == 0
    with client.session_transaction() as session:
        assert session['_user_id'] == str(existing['_id'])


def test_separate_google_users_create_separate_businesses(
    app, google_database, monkeypatch
):
    claims_by_credential = {
        'first': _google_claims('google-sub-first', 'first@example.test'),
        'second': _google_claims('google-sub-second', 'second@example.test'),
    }
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: claims_by_credential[credential],
    )

    from app import create_app

    first_client = app.test_client()
    first_response = _post_google_callback(first_client, 'first')
    second_app = create_app('testing')
    second_app.config['GOOGLE_CLIENT_ID'] = 'client-id.apps.googleusercontent.com'
    second_client = second_app.test_client()
    second_response = _post_google_callback(second_client, 'second')

    assert first_response.status_code == second_response.status_code == 200
    assert len(google_database.users.documents) == 2
    assert len(google_database.businesses.documents) == 2
    assert {
        document['email'] for document in google_database.users.documents
    } == {'first@example.test', 'second@example.test'}
    assert len({
        document['business_id'] for document in google_database.users.documents
    }) == 2


def test_google_sign_in_does_not_link_existing_password_account(
    client, google_database, monkeypatch
):
    password_user = User(
        email='same@example.test',
        password='password-account',
        name='Password User',
        _id=ObjectId(),
    ).to_dict()
    google_database.users.documents.append(password_user)
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims('different-google-sub', 'same@example.test'),
    )

    response = _post_google_callback(client, 'verified-by-mocked-google-auth')

    assert response.status_code == 409
    assert len(google_database.users.documents) == 1
    assert len(google_database.businesses.documents) == 0
    with client.session_transaction() as session:
        assert '_user_id' not in session


def test_google_sign_in_rejects_unverified_email(client, google_database, monkeypatch):
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims(
            'unverified-sub',
            'unverified@example.test',
            email_verified=False,
        ),
    )

    response = _post_google_callback(client, 'signed-but-unverified')

    assert response.status_code == 401
    assert google_database.users.documents == []
    assert google_database.businesses.documents == []


def test_google_sign_in_rejects_nonce_mismatch(client, google_database, monkeypatch):
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims(
            'wrong-nonce-sub',
            'wrong-nonce@example.test',
            nonce='not-the-session-nonce',
        ),
    )

    response = _post_google_callback(client, 'wrong-nonce-token')

    assert response.status_code == 401
    assert google_database.users.documents == []


def test_google_sign_in_rejects_invalid_credential(client, google_database, monkeypatch):
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: (_ for _ in ()).throw(auth_module.InvalidGoogleCredential()),
    )

    response = _post_google_callback(client, 'invalid-token')

    assert response.status_code == 401
    assert google_database.users.documents == []


def test_login_page_has_google_button_and_session_nonce(app, client):
    app.config['GOOGLE_CLIENT_ID'] = 'client-id.apps.googleusercontent.com'

    response = client.get('/auth/login')

    assert response.status_code == 200
    assert b'Continue with Google' in response.data
    assert b'data-nonce=""' not in response.data


def test_registration_page_has_google_button_and_session_nonce(app, client):
    app.config['GOOGLE_CLIENT_ID'] = 'client-id.apps.googleusercontent.com'

    response = client.get('/auth/register')

    assert response.status_code == 200
    assert b'Continue with Google' in response.data
    assert b'data-nonce=""' not in response.data


def test_google_callback_accepts_csrf_header_from_login_page(
    app, client, google_database, monkeypatch
):
    app.config['GOOGLE_CLIENT_ID'] = 'client-id.apps.googleusercontent.com'
    app.config['WTF_CSRF_ENABLED'] = True
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims(
            'csrf-sub',
            'csrf@example.test',
            nonce=auth_module.session.get('google_nonce'),
        ),
    )
    login_page = client.get('/auth/login')
    csrf_token = re.search(
        rb'<meta name="csrf-token" content="([^"]+)"',
        login_page.data,
    ).group(1).decode()

    response = client.post(
        '/auth/google/callback',
        json={'credential': 'verified-by-mocked-google-auth'},
        headers={
            'Origin': 'http://localhost',
            'X-CSRFToken': csrf_token,
        },
    )

    assert response.status_code == 200
    assert len(google_database.users.documents) == 1


def test_google_sign_in_rejects_cross_origin_post(
    client, google_database, monkeypatch
):
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: None,
    )

    response = client.post(
        '/auth/google/callback',
        json={'credential': 'credential'},
        headers={'Origin': 'https://attacker.example'},
    )

    assert response.status_code == 403
    assert google_database.users.documents == []


def test_google_sign_in_accepts_https_origin_behind_production_proxy(
    app, client, google_database, monkeypatch
):
    app.config['PRODUCTION'] = True
    monkeypatch.setattr(
        auth_module,
        '_verify_google_credential',
        lambda credential: _google_claims('proxy-sub', 'proxy@example.test'),
    )
    with client.session_transaction() as session:
        session['google_nonce'] = 'test-google-nonce'

    response = client.post(
        '/auth/google/callback',
        json={'credential': 'verified-by-mocked-google-auth'},
        headers={'Origin': 'https://localhost'},
    )

    assert response.status_code == 200


def test_google_configuration_missing_returns_service_unavailable(
    app, client, google_database
):
    app.config['GOOGLE_CLIENT_ID'] = ''
    response = client.post(
        '/auth/google/callback',
        json={'credential': 'credential'},
    )
    assert response.status_code == 503


def test_logout_clears_session_and_protects_dashboard(client, login_database):
    login_response = client.post(
        '/auth/login',
        data={
            'email': 'owner@example.test',
            'password': 'correct-password',
            'remember': 'true',
        },
    )
    assert login_response.status_code == 302

    logout_response = client.post('/auth/logout')
    assert logout_response.status_code == 302
    with client.session_transaction() as session:
        assert '_user_id' not in session

    protected_response = client.get('/dashboard/')
    assert protected_response.status_code == 302
    assert '/auth/login' in protected_response.headers['Location']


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
