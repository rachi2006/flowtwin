"""FlowTwin Flask extensions."""

from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_pymongo import PyMongo


login_manager = LoginManager()
csrf = CSRFProtect()
mongo = PyMongo()


def init_extensions(app):
    """Initialize all Flask extensions."""
    login_manager.init_app(app)
    csrf.init_app(app)
    mongo.init_app(app)