"""FlowTwin configuration management."""

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

class Config:
    """Base configuration."""

    # Flask
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    WTF_CSRF_ENABLED = True

    # Database
    MONGODB_DB_NAME = os.environ.get('MONGODB_DB_NAME', 'flowtwin')
    MONGO_DBNAME = MONGODB_DB_NAME
    MONGO_URI = os.environ.get(
        'MONGODB_URI',
        f'mongodb://localhost:27017/{MONGODB_DB_NAME}',
    )
    _mongo_uri_parts = urlsplit(MONGO_URI)
    if not _mongo_uri_parts.path.strip('/'):
        MONGO_URI = urlunsplit((
            _mongo_uri_parts.scheme,
            _mongo_uri_parts.netloc,
            f'/{MONGODB_DB_NAME}',
            _mongo_uri_parts.query,
            _mongo_uri_parts.fragment,
        ))

    # Application
    APP_NAME = 'FlowTwin'
    APP_TAGLINE = 'Simulate Before You Decide'
    DEFAULT_CURRENCY = 'INR'
    DEFAULT_CURRENCY_SYMBOL = '₹'
    DEFAULT_LOCALE = 'en-IN'

    # Simulation
    DEFAULT_SIMULATION_HORIZONS = [7, 14, 30, 60]
    DEFAULT_SIMULATION_HORIZON = 30
    SIMULATION_METHODOLOGY_VERSION = '1.0.0'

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

    def __init__(self):
        if not os.environ.get('SECRET_KEY'):
            raise ValueError('SECRET_KEY must be set in production')
        if not os.environ.get('MONGODB_URI'):
            raise ValueError('MONGODB_URI must be set in production')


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