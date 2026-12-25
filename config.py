"""FlowTwin configuration management."""

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from dotenv import load_dotenv
from pymongo.uri_parser import parse_uri
from pymongo.errors import ConfigurationError, InvalidURI

# Load environment variables from .env file
load_dotenv()


CANONICAL_MONGO_URI = 'MONGO_URI'
LEGACY_MONGO_URI = 'MONGODB_URI'


def resolve_mongo_uri(environment=None, require=False):
    """Resolve and validate the MongoDB URI without exposing it."""
    environment = os.environ if environment is None else environment
    db_name = environment.get('MONGODB_DB_NAME', 'flowtwin')
    db_name = db_name.strip() if isinstance(db_name, str) else ''
    db_name = db_name or 'flowtwin'

    if CANONICAL_MONGO_URI in environment:
        mongo_uri = environment.get(CANONICAL_MONGO_URI)
    elif LEGACY_MONGO_URI in environment:
        mongo_uri = environment.get(LEGACY_MONGO_URI)
    else:
        mongo_uri = None

    mongo_uri = mongo_uri.strip() if isinstance(mongo_uri, str) else ''
    if not mongo_uri:
        if require:
            raise ValueError(
                f'{CANONICAL_MONGO_URI} must be set in production '
                f'(legacy {LEGACY_MONGO_URI} is also supported)'
            )
        mongo_uri = f'mongodb://localhost:27017/{db_name}'

    try:
        parts = urlsplit(mongo_uri)
    except (UnicodeError, ValueError):
        raise ValueError(
            f'MongoDB configuration is invalid: {CANONICAL_MONGO_URI} '
            'is not a valid connection string'
        )
    if parts.scheme not in ('mongodb', 'mongodb+srv'):
        raise ValueError(
            f'MongoDB configuration is invalid: {CANONICAL_MONGO_URI} '
            'must use the mongodb:// or mongodb+srv:// scheme'
        )
    try:
        parse_uri(mongo_uri)
    except (ConfigurationError, InvalidURI, ValueError, TypeError):
        raise ValueError(
            f'MongoDB configuration is invalid: {CANONICAL_MONGO_URI} '
            'is not a valid MongoDB connection string'
        )

    if not parts.path.strip('/'):
        mongo_uri = urlunsplit((
            parts.scheme,
            parts.netloc,
            f'/{db_name}',
            parts.query,
            parts.fragment,
        ))

    return mongo_uri


def _environment_bool(name, default):
    """Parse a boolean environment setting without silently accepting typos."""
    value = os.environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {'1', 'true', 'yes', 'on'}:
        return True
    if normalized in {'0', 'false', 'no', 'off'}:
        return False
    raise ValueError(f'{name} must be set to true or false.')


def _has_repeated_secret_pattern(secret):
    for pattern_length in range(1, min(16, len(secret) // 2) + 1):
        if (
            len(secret) % pattern_length == 0
            and secret == secret[:pattern_length] * (len(secret) // pattern_length)
        ):
            return True
    return False


class Config:
    """Base configuration."""

    # Flask
    SECRET_KEY = 'dev-secret-key-change-in-production'
    WTF_CSRF_ENABLED = True

    # Database
    MONGODB_DB_NAME = 'flowtwin'
    MONGO_DBNAME = MONGODB_DB_NAME
    MONGO_URI = 'mongodb://localhost:27017/flowtwin'

    # Application
    APP_NAME = 'FlowTwin'
    APP_TAGLINE = 'Simulate Before You Decide'
    DEFAULT_CURRENCY = 'INR'
    DEFAULT_CURRENCY_SYMBOL = '₹'
    DEFAULT_LOCALE = 'en-IN'

    # Simulation
    DEFAULT_SIMULATION_HORIZONS = [7, 14, 30, 60]
    DEFAULT_SIMULATION_HORIZON = 30
    SIMULATION_METHODOLOGY_VERSION = '1.1.0'

    # File upload
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB
    MAX_IMPORT_FILE_SIZE = 10 * 1024 * 1024  # 10 MB per CSV/XLSX file
    ALLOWED_EXTENSIONS = {'csv', 'xlsx'}
    UPLOAD_FOLDER = Path(__file__).parent / 'uploads'

    # Demo mode
    DEMO_MODE_ENABLED = True

    # AI Advisor
    AI_ADVISOR_PROVIDER = 'rule-based'  # 'rule-based' or 'openai'
    OPENAI_API_KEY = None
    ANTHROPIC_API_KEY = None
    AI_ADVISOR_MODEL = 'gpt-4o-mini'

    # Pagination
    DEFAULT_PAGE_SIZE = 25
    MAX_PAGE_SIZE = 100

    # Session
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 3600  # 1 hour

    @classmethod
    def init_app(cls, app):
        """Initialize application with config."""
        cls.UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
        if not app.config.get('TESTING'):
            app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or cls.SECRET_KEY

        if app.config.get('TESTING'):
            app.config['MONGODB_DB_NAME'] = cls.MONGODB_DB_NAME
            mongo_environment = {
                'MONGODB_DB_NAME': cls.MONGODB_DB_NAME,
            }
        else:
            app.config['MONGODB_DB_NAME'] = (
                os.environ.get('MONGODB_DB_NAME', '').strip()
                or cls.MONGODB_DB_NAME
            )
            mongo_environment = dict(os.environ)
        app.config['MONGO_DBNAME'] = app.config['MONGODB_DB_NAME']
        mongo_environment.setdefault(
            'MONGODB_DB_NAME',
            app.config['MONGODB_DB_NAME'],
        )
        app.config['MONGO_URI'] = resolve_mongo_uri(
            environment=mongo_environment,
            require=cls.PRODUCTION,
        )
        app.config['DEMO_MODE_ENABLED'] = _environment_bool(
            'DEMO_MODE_ENABLED',
            cls.DEMO_MODE_ENABLED,
        )
        app.config['AI_ADVISOR_PROVIDER'] = os.environ.get(
            'AI_ADVISOR_PROVIDER',
            cls.AI_ADVISOR_PROVIDER,
        )
        app.config['OPENAI_API_KEY'] = os.environ.get('OPENAI_API_KEY')
        app.config['ANTHROPIC_API_KEY'] = os.environ.get('ANTHROPIC_API_KEY')
        app.config['AI_ADVISOR_MODEL'] = os.environ.get(
            'AI_ADVISOR_MODEL',
            cls.AI_ADVISOR_MODEL,
        )
        app.config['GOOGLE_CLIENT_ID'] = os.environ.get('GOOGLE_CLIENT_ID', '').strip()
        app.config['SESSION_COOKIE_SECURE'] = _environment_bool(
            'SESSION_COOKIE_SECURE',
            cls.SESSION_COOKIE_SECURE,
        )

    PRODUCTION = False


class DevelopmentConfig(Config):
    """Development configuration."""
    DEBUG = True
    TESTING = False


class TestingConfig(Config):
    """Testing configuration."""
    TESTING = True
    DEBUG = True
    MONGODB_DB_NAME = 'flowtwin_test'
    WTF_CSRF_ENABLED = False
    SECRET_KEY = 'test-secret-key'


class ProductionConfig(Config):
    """Production configuration."""
    PRODUCTION = True
    DEBUG = False
    TESTING = False
    DEMO_MODE_ENABLED = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True

    @classmethod
    def init_app(cls, app):
        secret_key = os.environ.get('SECRET_KEY', '').strip()
        unsafe_defaults = {
            'dev-secret-key-change-in-production',
            'change-me',
            'secret',
            'test-secret-key',
        }
        if not secret_key:
            raise ValueError('SECRET_KEY must be set in production')
        if (
            secret_key.lower() in unsafe_defaults
            or len(secret_key) < 32
            or len(set(secret_key)) < 12
            or _has_repeated_secret_pattern(secret_key)
        ):
            raise ValueError(
                'SECRET_KEY must be at least 32 characters and not a weak '
                'placeholder or low-variety value in production'
            )
        if _environment_bool('FLASK_DEBUG', False):
            raise ValueError('FLASK_DEBUG must be disabled in production.')

        super().init_app(app)
        app.config.update(
            SECRET_KEY=secret_key,
            DEBUG=False,
            TESTING=False,
            DEMO_MODE_ENABLED=False,
            SESSION_COOKIE_SECURE=True,
            REMEMBER_COOKIE_SECURE=True,
            WTF_CSRF_ENABLED=True,
        )


config_by_name = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
}

def get_config(environment=None):
    """Get configuration based on environment."""
    env = environment
    if env is None:
        env = os.environ.get('FLASK_ENV', 'development')
    env = env.strip().lower() if isinstance(env, str) else ''
    try:
        return config_by_name[env]
    except KeyError:
        raise ValueError(
            'FLASK_ENV must be one of: development, testing, production.'
        )