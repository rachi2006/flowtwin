"""Authentication routes for FlowTwin."""

import re
import secrets
from datetime import datetime
from urllib.parse import unquote, urlsplit

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from bson import ObjectId
from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user import User
from app.models.business import Business

auth_bp = Blueprint('auth', __name__)


class InvalidGoogleCredential(Exception):
    """Raised when Google cannot verify the supplied ID token."""


class GoogleVerificationUnavailable(Exception):
    """Raised when Google's token verification service cannot be reached."""


def _establish_login(user, remember=False):
    """Start an authenticated session without retaining pre-auth session state."""
    session.clear()
    login_user(user, remember=remember)


def _ensure_google_nonce():
    """Create one-use browser state for the Google ID token."""
    if current_app.config.get('GOOGLE_CLIENT_ID') and not session.get('google_nonce'):
        session['google_nonce'] = secrets.token_urlsafe(32)


def _ensure_user_indexes():
    """Create the unique indexes needed to prevent duplicate user identities."""
    if current_app.extensions.get('flowtwin_user_indexes_ready'):
        return

    users = mongo.db.users
    users.create_index(
        [('email', ASCENDING)],
        unique=True,
        name='uniq_users_email',
    )
    users.create_index(
        [('google_sub', ASCENDING)],
        unique=True,
        partialFilterExpression={'google_sub': {'$type': 'string'}},
        name='uniq_users_google_sub',
    )
    current_app.extensions['flowtwin_user_indexes_ready'] = True


def _verify_google_credential(credential):
    """Verify Google's signed ID token and return its trusted claims."""
    client_id = current_app.config.get('GOOGLE_CLIENT_ID')
    if not client_id:
        raise GoogleVerificationUnavailable

    try:
        from google.auth.exceptions import GoogleAuthError, TransportError
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2 import id_token
    except ImportError as error:
        current_app.logger.exception('Google sign-in dependency is unavailable.')
        raise GoogleVerificationUnavailable from error

    try:
        return id_token.verify_oauth2_token(
            credential,
            GoogleRequest(),
            audience=client_id,
        )
    except TransportError as error:
        raise GoogleVerificationUnavailable from error
    except (GoogleAuthError, ValueError, TypeError) as error:
        raise InvalidGoogleCredential from error


def _google_login_response(user, next_url=None):
    """Establish a Google-authenticated session and return its safe destination."""
    user.last_login = datetime.utcnow()
    mongo.db.users.update_one(
        {'_id': ObjectId(user.id)},
        {'$set': {'last_login': user.last_login}},
    )
    _establish_login(user)
    flash('Welcome to FlowTwin!', 'success')
    return jsonify({
        'redirect_url': next_url or url_for('dashboard.index'),
    })


def _remove_unclaimed_business(business_id):
    """Remove a business whose Google user insert failed."""
    try:
        mongo.db.businesses.delete_one({'_id': business_id})
    except PyMongoError:
        current_app.logger.exception(
            'Could not remove unclaimed Google sign-in business (%s).',
            str(business_id),
        )


def _origin_matches_request(origin):
    """Validate the browser origin while allowing HTTPS behind a trusted proxy."""
    try:
        supplied = urlsplit(origin)
        requested = urlsplit(request.host_url)
        supplied_port = supplied.port or (443 if supplied.scheme == 'https' else 80)
        requested_port = requested.port or (443 if requested.scheme == 'https' else 80)
        host_port = urlsplit(f'//{request.host}').port
    except ValueError:
        return False

    if (
        supplied.scheme not in {'http', 'https'}
        or supplied.username
        or supplied.password
        or supplied.path not in {'', '/'}
        or supplied.query
        or supplied.fragment
        or not supplied.hostname
        or supplied.hostname.lower() != (requested.hostname or '').lower()
    ):
        return False

    if current_app.config.get('PRODUCTION'):
        expected_port = host_port or 443
        return supplied.scheme == 'https' and supplied_port == expected_port
    return supplied.scheme == requested.scheme and supplied_port == requested_port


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

    _ensure_google_nonce()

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

        try:
            _ensure_user_indexes()
            user_data = mongo.db.users.find_one({'email': email})
        except PyMongoError:
            current_app.logger.exception('Password sign-in database operation failed.')
            flash('Sign-in is temporarily unavailable. Please try again.', 'error')
            return render_template('auth/login.html')

        if user_data:
            user = User.from_dict(user_data)
            if user.check_password(password):
                user.last_login = datetime.utcnow()
                try:
                    mongo.db.users.update_one(
                        {'_id': user_data['_id']},
                        {'$set': {'last_login': user.last_login}}
                    )
                except PyMongoError:
                    current_app.logger.exception('Password sign-in database operation failed.')
                    flash('Sign-in is temporarily unavailable. Please try again.', 'error')
                    return render_template('auth/login.html')
                _establish_login(user, remember=remember)
                flash('Welcome back!', 'success')
                next_page = _safe_internal_redirect(request.args.get('next'))
                if next_page:
                    return redirect(next_page)
                return redirect(url_for('dashboard.index'))

        flash('Invalid email or password.', 'error')

    return render_template('auth/login.html')


@auth_bp.route('/google/callback', methods=['POST'])
def google_callback():
    """Verify a Google ID token, then sign in or create its FlowTwin account."""
    if current_user.is_authenticated:
        return jsonify({'redirect_url': url_for('dashboard.index')})

    origin = request.headers.get('Origin')
    if origin and not _origin_matches_request(origin):
        return jsonify({'error': 'Sign-in request was not from this site.'}), 403

    if mongo.db is None:
        return jsonify({'error': 'Sign-in is temporarily unavailable.'}), 503

    payload = request.get_json(silent=True)
    credential = payload.get('credential') if isinstance(payload, dict) else None
    if not isinstance(credential, str) or not credential or len(credential) > 16384:
        return jsonify({'error': 'Google sign-in could not be completed. Please try again.'}), 400

    if not current_app.config.get('GOOGLE_CLIENT_ID'):
        return jsonify({'error': 'Google sign-in is not configured for this application.'}), 503

    try:
        claims = _verify_google_credential(credential)
    except InvalidGoogleCredential:
        return jsonify({'error': 'Google sign-in could not be verified. Please try again.'}), 401
    except GoogleVerificationUnavailable:
        return jsonify({'error': 'Google sign-in is temporarily unavailable. Please try again.'}), 503

    subject = claims.get('sub')
    email = claims.get('email')
    if (
        not isinstance(subject, str)
        or not subject
        or not isinstance(email, str)
        or not email.strip()
        or claims.get('email_verified') is not True
    ):
        return jsonify({'error': 'Use a Google account with a verified email address.'}), 401

    expected_nonce = session.get('google_nonce')
    token_nonce = claims.get('nonce')
    if (
        not isinstance(expected_nonce, str)
        or not isinstance(token_nonce, str)
        or not secrets.compare_digest(expected_nonce, token_nonce)
    ):
        return jsonify({'error': 'Google sign-in expired. Refresh the page and try again.'}), 401
    session.pop('google_nonce', None)

    email = email.strip().lower()
    display_name = claims.get('name')
    if not isinstance(display_name, str) or not display_name.strip():
        display_name = email.split('@', 1)[0]
    else:
        display_name = display_name.strip()

    profile_image = claims.get('picture')
    if isinstance(profile_image, str):
        try:
            picture_parts = urlsplit(profile_image)
        except ValueError:
            profile_image = None
        else:
            if picture_parts.scheme != 'https' or not picture_parts.netloc:
                profile_image = None
    else:
        profile_image = None

    try:
        _ensure_user_indexes()
        user_data = mongo.db.users.find_one({'google_sub': subject})
        if user_data:
            user = User.from_dict(user_data)
            if not user.is_active:
                return jsonify({'error': 'This FlowTwin account is unavailable.'}), 403
            return _google_login_response(
                user,
                _safe_internal_redirect(request.args.get('next')),
            )

        email_user = mongo.db.users.find_one({'email': email})
        if email_user:
            return jsonify({
                'error': (
                    'This email already has a FlowTwin account. Sign in with your '
                    'password; Google account linking is not enabled.'
                ),
            }), 409

        user_id = ObjectId()
        business_id = ObjectId()
        user = User(
            email=email,
            password=secrets.token_urlsafe(32),
            name=display_name,
            business_id=business_id,
            _id=user_id,
            auth_provider='google',
            google_sub=subject,
            profile_image=profile_image,
        )
        business = Business(
            name=f"{display_name}'s Business",
            owner_id=user_id,
            _id=business_id,
        )
        mongo.db.businesses.insert_one(business.to_dict())
        try:
            mongo.db.users.insert_one(user.to_dict())
        except DuplicateKeyError:
            _remove_unclaimed_business(business_id)
            user_data = mongo.db.users.find_one({'google_sub': subject})
            if user_data:
                existing_user = User.from_dict(user_data)
                if existing_user.is_active:
                    return _google_login_response(
                        existing_user,
                        _safe_internal_redirect(request.args.get('next')),
                    )
            if mongo.db.users.find_one({'email': email}):
                return jsonify({
                    'error': (
                        'This email already has a FlowTwin account. Sign in with your '
                        'password; Google account linking is not enabled.'
                    ),
                }), 409
            raise

        return _google_login_response(
            user,
            _safe_internal_redirect(request.args.get('next')),
        )
    except DuplicateKeyError:
        return jsonify({'error': 'This account could not be created. Please try again.'}), 409
    except PyMongoError:
        current_app.logger.exception('Google sign-in database operation failed.')
        return jsonify({'error': 'Sign-in is temporarily unavailable. Please try again.'}), 503


@auth_bp.route('/demo', methods=['POST'])
def demo_login():
    """Start a temporary session with the sample business data."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    if not current_app.config.get('DEMO_MODE_ENABLED', False):
        flash('Demo access is disabled. Create an account to get started.', 'error')
        return redirect(url_for('auth.login'))

    _establish_login(_demo_user())
    flash('You are exploring with sample business data. This is not a saved account.', 'info')
    return redirect(url_for('dashboard.index'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Registration page."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    _ensure_google_nonce()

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

            _establish_login(_demo_user())
            flash('Demo mode started. Your account was not saved; sample business data is being shown.', 'info')
            return redirect(url_for('dashboard.index'))

        try:
            _ensure_user_indexes()
            email_exists = mongo.db.users.find_one({'email': email})
        except PyMongoError:
            current_app.logger.exception('Account registration database operation failed.')
            flash('Account creation is temporarily unavailable. Please try again.', 'error')
            return render_template('auth/register.html')

        if email_exists:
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
        try:
            mongo.db.businesses.insert_one(business.to_dict())
            mongo.db.users.insert_one(user.to_dict())
        except DuplicateKeyError:
            _remove_unclaimed_business(business_id)
            flash('An account with this email already exists.', 'error')
            return render_template('auth/register.html')
        except PyMongoError:
            current_app.logger.exception('Account registration database operation failed.')
            flash('Account creation is temporarily unavailable. Please try again.', 'error')
            return render_template('auth/register.html')

        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html')


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    """Logout."""
    session.clear()
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.index'))