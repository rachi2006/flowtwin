"""Main routes for FlowTwin - landing page and index."""

from flask import Blueprint, render_template, redirect, url_for
from flask_login import current_user, login_required

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    """Landing page - redirect to dashboard if logged in, else to login."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))
    return render_template('main/index.html')


@main_bp.route('/health')
def health_check():
    """Health check endpoint."""
    return {'status': 'ok', 'service': 'FlowTwin'}, 200