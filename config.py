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
        mongo_uri = 'mongodb://localhost:27017/flowtwin'

    db_name = environment.get('MONGODB_DB_NAME', 'flowtwin').strip() or 'flowtwin'
    parts = urlsplit(mongo_uri)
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


class Config:
    """Base configuration."""

    # Flask
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    WTF_CSRF_ENABLED = True

    # Database
    MONGODB_DB_NAME = os.environ.get('MONGODB_DB_NAME', 'flowtwin')
    MONGO_DBNAME = MONGODB_DB_NAME
    MONGO_URI = resolve_mongo_uri()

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
    ALLOWED_EXTENSIONS = {'csv', 'xlsx'}
    UPLOAD_FOLDER = Path(__file__).parent / 'uploads'

    # Demo mode
    DEMO_MODE_ENABLED = os.environ.get('DEMO_MODE_ENABLED', 'true').lower() == 'true'

    # AI Advisor
    AI_ADVISOR_PROVIDER = os.environ.get('AI_ADVISOR_PROVIDER', 'rule-based')  # 'rule-based' or 'openai'
    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY')
    ANTHROPIC_API_KEY = os.environ.get('ANTHROPIC_API_KEY')
    AI_ADVISOR_MODEL = os.environ.get('AI_ADVISOR_MODEL', 'gpt-4o-mini')

    # Pagination
    DEFAULT_PAGE_SIZE = 25
    MAX_PAGE_SIZE = 100

    # Session
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = 3600  # 1 hour

    @classmethod
    def init_app(cls, app):
        """Initialize application with config."""
        cls.UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)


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
    DEBUG = False
    TESTING = False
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
        if secret_key in unsafe_defaults or len(secret_key) < 32:
            raise ValueError('SECRET_KEY must be a strong random value of at least 32 characters in production')
        app.config['SECRET_KEY'] = secret_key
        cls.MONGO_URI = resolve_mongo_uri(require=True)
        app.config['MONGO_URI'] = cls.MONGO_URI


config_by_name = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig,
}

def get_config():
    """Get configuration based on environment."""
    env = os.environ.get('FLASK_ENV', 'development')
    return config_by_name.get(env, config_by_name['default'])