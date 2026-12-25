"""FlowTwin — AI-Powered Digital Twin for Small Businesses.

Application factory and initialization.
"""

from flask import Flask
from config import get_config

from app.extensions import login_manager, csrf, mongo


def create_app(config_name=None):
    """Create and configure the Flask application."""
    config = get_config(config_name)

    app = Flask(__name__)
    app.config.from_object(config)
    config.init_app(app)

    # Initialize extensions
    login_manager.init_app(app)
    csrf.init_app(app)
    mongo.init_app(app)

    # Configure login
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access FlowTwin.'
    login_manager.login_message_category = 'info'

    @login_manager.user_loader
    def load_user(user_id):
        from bson import ObjectId
        from app.models.user import User
        if app.config.get('DEMO_MODE_ENABLED') and user_id == 'demo-user':
            from app.routes.auth import _demo_user
            return _demo_user()
        if mongo.db is None:
            return None
        try:
            user_data = mongo.db.users.find_one({'_id': ObjectId(user_id)})
            return User.from_dict(user_data) if user_data else None
        except (TypeError, ValueError):
            return None

    # Register blueprints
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

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(dashboard_bp, url_prefix='/dashboard')
    app.register_blueprint(inventory_bp, url_prefix='/inventory')
    app.register_blueprint(import_bp, url_prefix='/import')
    app.register_blueprint(simulation_bp, url_prefix='/simulation')
    app.register_blueprint(scenarios_bp, url_prefix='/scenarios')
    app.register_blueprint(advisor_bp, url_prefix='/advisor')
    app.register_blueprint(reports_bp, url_prefix='/reports')
    app.register_blueprint(api_bp, url_prefix='/api')

    # Context processors
    @app.context_processor
    def inject_config():
        from app.services.business_data import BusinessDataService

        return {
            'app_name': app.config['APP_NAME'],
            'app_tagline': app.config['APP_TAGLINE'],
            'google_client_id': app.config.get('GOOGLE_CLIENT_ID', ''),
            'currency_symbol': app.config['DEFAULT_CURRENCY_SYMBOL'],
            'demo_mode': app.config['DEMO_MODE_ENABLED'],
            'demo_session': BusinessDataService.is_demo_session(),
        }

    # Template filters
    @app.template_filter('currency')
    def currency_filter(value):
        """Format value as INR currency."""
        if value is None:
            return '₹0.00'
        try:
            return f"₹{float(value):,.2f}"
        except (ValueError, TypeError):
            return '₹0.00'

    @app.template_filter('number')
    def number_filter(value):
        """Format number with commas."""
        if value is None:
            return '0'
        try:
            return f"{float(value):,.0f}"
        except (ValueError, TypeError):
            return '0'

    @app.template_filter('pct')
    def pct_filter(value):
        """Format as percentage."""
        if value is None:
            return '0%'
        try:
            return f"{float(value):.1f}%"
        except (ValueError, TypeError):
            return '0%'

    # Error handlers
    @app.errorhandler(404)
    def not_found_error(error):
        from flask import render_template
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_error(error):
        from flask import render_template
        return render_template('errors/500.html'), 500

    @app.errorhandler(413)
    def file_too_large(error):
        from flask import jsonify, render_template, flash, redirect, request, url_for
        if request.path.startswith('/import/'):
            return jsonify({'error': 'Import request exceeds the 10 MB file limit.'}), 413
        if request.is_json or request.path.startswith(('/api/', '/simulation/', '/scenarios/')):
            return jsonify({'error': 'Request body exceeds the 16 MB limit.'}), 413
        flash('File too large. Maximum size is 16 MB.', 'error')
        return redirect(url_for('import_data.import_index'))

    return app