import pytest

from app import create_app
from config import resolve_mongo_uri


pytestmark = pytest.mark.integration


STRONG_SECRET_KEY = 'FlowTwin@Prod-9f31C6d8A2e7B5c0!X2'


def test_canonical_mongo_uri_is_used(monkeypatch):
    monkeypatch.setenv('MONGO_URI', 'mongodb://canonical.example:27017')
    monkeypatch.delenv('MONGODB_URI', raising=False)

    resolved = resolve_mongo_uri()

    assert resolved.startswith('mongodb://canonical.example:27017/')
    assert 'canonical.example' in resolved


def test_legacy_mongo_uri_remains_supported(monkeypatch):
    monkeypatch.delenv('MONGO_URI', raising=False)
    monkeypatch.setenv('MONGODB_URI', 'mongodb://legacy.example:27017')

    resolved = resolve_mongo_uri()

    assert resolved.startswith('mongodb://legacy.example:27017/')


def test_canonical_mongo_uri_takes_precedence_over_legacy(monkeypatch):
    monkeypatch.setenv('MONGO_URI', 'mongodb://canonical.example:27017')
    monkeypatch.setenv('MONGODB_URI', 'mongodb://legacy.example:27017')

    resolved = resolve_mongo_uri()

    assert 'canonical.example' in resolved
    assert 'legacy.example' not in resolved


def test_missing_production_mongo_uri_fails_safely(monkeypatch):
    monkeypatch.delenv('MONGO_URI', raising=False)
    monkeypatch.delenv('MONGODB_URI', raising=False)
    monkeypatch.setenv('SECRET_KEY', STRONG_SECRET_KEY)

    with pytest.raises(ValueError, match='MONGO_URI must be set in production'):
        create_app('production')


def test_invalid_production_mongo_uri_does_not_expose_value(monkeypatch):
    secret_like_uri = 'http://user:password@invalid-host/database'
    monkeypatch.setenv('MONGO_URI', secret_like_uri)
    monkeypatch.setenv('SECRET_KEY', STRONG_SECRET_KEY)

    with pytest.raises(ValueError) as error:
        create_app('production')

    assert 'password' not in str(error.value)
    assert 'invalid-host' not in str(error.value)


@pytest.mark.parametrize(
    'secret_key',
    [
        '',
        'change-me',
        'test-secret-key',
        'short',
        'a' * 64,
        '0123456789abcdef' * 4,
    ],
)
def test_production_rejects_missing_or_unsafe_secret(monkeypatch, secret_key):
    monkeypatch.setenv('MONGO_URI', 'mongodb://localhost:27017/flowtwin')
    if secret_key:
        monkeypatch.setenv('SECRET_KEY', secret_key)
    else:
        monkeypatch.delenv('SECRET_KEY', raising=False)

    with pytest.raises(ValueError, match='SECRET_KEY'):
        create_app('production')


def test_weak_secret_is_not_echoed_in_startup_error(monkeypatch):
    weak_secret = 'a' * 64
    monkeypatch.setenv('SECRET_KEY', weak_secret)
    monkeypatch.setenv('MONGO_URI', 'mongodb://localhost:27017/flowtwin')

    with pytest.raises(ValueError) as error:
        create_app('production')

    assert weak_secret not in str(error.value)


def test_development_uses_convenient_safe_local_defaults(monkeypatch):
    for name in (
        'SECRET_KEY',
        'MONGO_URI',
        'MONGODB_URI',
        'MONGODB_DB_NAME',
        'DEMO_MODE_ENABLED',
        'SESSION_COOKIE_SECURE',
    ):
        monkeypatch.delenv(name, raising=False)

    app = create_app('development')

    assert app.config['SECRET_KEY'] == 'dev-secret-key-change-in-production'
    assert app.config['MONGO_URI'] == 'mongodb://localhost:27017/flowtwin'
    assert app.config['DEMO_MODE_ENABLED'] is True
    assert app.config['DEBUG'] is True
    assert app.config['SESSION_COOKIE_SECURE'] is False


def test_factory_reads_environment_settings_when_app_is_created(monkeypatch):
    monkeypatch.setenv('FLASK_ENV', 'development')
    monkeypatch.setenv('SECRET_KEY', 'runtime-development-key')
    monkeypatch.setenv('MONGO_URI', 'mongodb://runtime-host:27017/flowtwin')
    monkeypatch.setenv('DEMO_MODE_ENABLED', 'false')

    app = create_app()

    assert app.config['SECRET_KEY'] == 'runtime-development-key'
    assert app.config['MONGO_URI'] == 'mongodb://runtime-host:27017/flowtwin'
    assert app.config['DEMO_MODE_ENABLED'] is False


def test_production_forces_secure_settings_and_disables_demo(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', STRONG_SECRET_KEY)
    monkeypatch.setenv('MONGO_URI', 'mongodb://localhost:27017/flowtwin')
    monkeypatch.setenv('DEMO_MODE_ENABLED', 'true')
    monkeypatch.setenv('SESSION_COOKIE_SECURE', 'false')
    monkeypatch.delenv('FLASK_DEBUG', raising=False)

    app = create_app('production')

    assert app.config['DEBUG'] is False
    assert app.config['TESTING'] is False
    assert app.config['DEMO_MODE_ENABLED'] is False
    assert app.config['SESSION_COOKIE_SECURE'] is True
    assert app.config['REMEMBER_COOKIE_SECURE'] is True
    assert app.config['WTF_CSRF_ENABLED'] is True


def test_production_rejects_debug_environment_flag(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', STRONG_SECRET_KEY)
    monkeypatch.setenv('MONGO_URI', 'mongodb://localhost:27017/flowtwin')
    monkeypatch.setenv('FLASK_DEBUG', '1')

    with pytest.raises(ValueError, match='FLASK_DEBUG must be disabled'):
        create_app('production')


def test_unknown_environment_does_not_fall_back_to_development(monkeypatch):
    monkeypatch.setenv('FLASK_ENV', 'staging')

    with pytest.raises(ValueError, match='FLASK_ENV must be one of'):
        create_app()


def test_invalid_boolean_environment_setting_fails_clearly(monkeypatch):
    monkeypatch.setenv('DEMO_MODE_ENABLED', 'sometimes')

    with pytest.raises(ValueError, match='DEMO_MODE_ENABLED must be set to true or false'):
        create_app('development')


def test_testing_config_does_not_use_external_database_environment(monkeypatch):
    monkeypatch.setenv('MONGO_URI', 'mongodb://production.example:27017/live')

    app = create_app('testing')

    assert app.config['MONGO_URI'] == 'mongodb://localhost:27017/flowtwin_test'
    assert app.config['MONGODB_DB_NAME'] == 'flowtwin_test'
