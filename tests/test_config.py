import pytest

from app import create_app
from config import resolve_mongo_uri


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
    monkeypatch.setenv('SECRET_KEY', 'a' * 32)

    with pytest.raises(ValueError, match='MONGO_URI must be set in production'):
        create_app('production')


def test_invalid_production_mongo_uri_does_not_expose_value(monkeypatch):
    secret_like_uri = 'http://user:password@invalid-host/database'
    monkeypatch.setenv('MONGO_URI', secret_like_uri)
    monkeypatch.setenv('SECRET_KEY', 'a' * 32)

    with pytest.raises(ValueError) as error:
        create_app('production')

    assert 'password' not in str(error.value)
    assert 'invalid-host' not in str(error.value)


@pytest.mark.parametrize('secret_key', ['', 'change-me', 'test-secret-key', 'short'])
def test_production_rejects_missing_or_unsafe_secret(monkeypatch, secret_key):
    monkeypatch.setenv('MONGO_URI', 'mongodb://localhost:27017/flowtwin')
    if secret_key:
        monkeypatch.setenv('SECRET_KEY', secret_key)
    else:
        monkeypatch.delenv('SECRET_KEY', raising=False)

    with pytest.raises(ValueError, match='SECRET_KEY'):
        create_app('production')
