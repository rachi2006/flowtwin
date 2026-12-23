"""Authentication routes for FlowTwin."""

import re
from datetime import datetime
from urllib.parse import unquote, urlsplit

from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from bson import ObjectId

from app.extensions import mongo
from app.models.user import User
from app.models.business import Business

auth_bp = Blueprint('auth', __name__)


def _safe_internal_redirect(target):
    """Return a safe root-relative redirect, rejecting encoded URL escapes."""
    if not isinstance(target, str) or not target:
        return None

    candidate = target
    for _ in range(10):
        if (
            not candidate.startswith('/')
            or candidate.startswith('//')
            or '\\' in candidate
            or any(ord(char) < 32 or ord(char) == 127 for char in candidate)
            or re.search(r'%(?![0-9a-fA-F]{2})', candidate)
        ):
            return None

        try:
            parsed = urlsplit(candidate)
            decoded = unquote(candidate, errors='strict')
        except (UnicodeDecodeError, ValueError):
            return None

        if parsed.scheme or parsed.netloc:
            return None
        if decoded == candidate:
            return target
        candidate = decoded

    return None


def _demo_user():
    """Create the non-persistent user used to access demo data."""
    return User(
        email='demo@flowtwin.local',
        password='demo',
        name='Demo User',
        business_id=None,
        _id='demo-user',
    )


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login page."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = request.form.get('remember', False)

        if not email or not password:
            flash('Please enter both email and password.', 'error')
            return render_template('auth/login.html')

        if mongo.db is None:
            flash('Accounts are unavailable without a database. Choose Create one to explore demo mode.', 'info')
            return render_template('auth/login.html')

        # Find user in database
        user_data = mongo.db.users.find_one({'email': email})
        if user_data:
            user = User.from_dict(user_data)
            if user.check_password(password):
                user.last_login = datetime.utcnow()
                mongo.db.users.update_one(
                    {'_id': user_data['_id']},
                    {'$set': {'last_login': user.last_login}}
                )
                login_user(user, remember=remember)
                flash('Welcome back!', 'success')
                next_page = _safe_internal_redirect(request.args.get('next'))
                if next_page:
                    return redirect(next_page)
                return redirect(url_for('dashboard.index'))

        flash('Invalid email or password.', 'error')

    return render_template('auth/login.html')


@auth_bp.route('/demo', methods=['POST'])
def demo_login():
    """Start a temporary session with the sample business data."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    if not current_app.config.get('DEMO_MODE_ENABLED', False):
        flash('Demo access is disabled. Create an account to get started.', 'error')
        return redirect(url_for('auth.login'))

    login_user(_demo_user())
    flash('You are exploring with sample business data. This is not a saved account.', 'info')
    return redirect(url_for('dashboard.index'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Registration page."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        business_name = request.form.get('business_name', '').strip()

        if not all([name, email, password, confirm_password, business_name]):
            flash('All fields are required.', 'error')
            return render_template('auth/register.html')

        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return render_template('auth/register.html')

        if len(password) < 8:
            flash('Password must be at least 8 characters.', 'error')
            return render_template('auth/register.html')

        if mongo.db is None:
            if not current_app.config.get('DEMO_MODE_ENABLED'):
                flash('Registration is unavailable because the database is not configured.', 'error')
                return render_template('auth/register.html')

            login_user(_demo_user())
            flash('Demo mode started. Your account was not saved; sample business data is being shown.', 'info')
            return redirect(url_for('dashboard.index'))

        # Check if email exists
        if mongo.db.users.find_one({'email': email}):
            flash('An account with this email already exists.', 'error')
            return render_template('auth/register.html')

        # Create business and user
        user_id = ObjectId()
        business_id = ObjectId()
        business = Business(name=business_name, owner_id=user_id, _id=business_id)
        user = User(
            email=email,
            password=password,
            name=name,
            business_id=business_id,
            role='owner',
            _id=user_id,
        )
        mongo.db.businesses.insert_one(business.to_dict())
        mongo.db.users.insert_one(user.to_dict())

        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html')


@auth_bp.route('/logout')
@login_required
def logout():
    """Logout."""
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.index'))


# Need to import datetime
from datetime import datetime