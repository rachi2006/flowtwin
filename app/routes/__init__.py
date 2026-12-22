"""FlowTwin route blueprints package."""

from app.routes.main import main_bp
from app.routes.auth import auth_bp
from app.routes.dashboard import dashboard_bp
from app.routes.inventory import inventory_bp
from app.routes.import_data import import_bp
from app.routes.simulation import simulation_bp
from app.routes.scenarios import scenarios_bp
from app.routes.advisor import advisor_bp
from app.routes.reports import reports_bp
from app.routes.api import api_bp

__all__ = [
    'main_bp',
    'auth_bp',
    'dashboard_bp',
    'inventory_bp',
    'import_bp',
    'simulation_bp',
    'scenarios_bp',
    'advisor_bp',
    'reports_bp',
    'api_bp',
]