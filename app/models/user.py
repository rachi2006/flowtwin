"""User model for FlowTwin."""

from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from bson import ObjectId


class User(UserMixin):
    """User model with Flask-Login integration."""

    def __init__(
        self,
        email,
        password,
        name,
        business_id=None,
        role='owner',
        _id=None,
        auth_provider='password',
        google_sub=None,
        profile_image=None,
    ):
        self.id = str(_id) if _id else None
        self.email = email.lower().strip()
        self._password_hash = generate_password_hash(password)
        self.name = name.strip()
        self.business_id = str(business_id) if business_id else None
        self.role = role  # 'owner', 'manager', 'viewer'
        self.auth_provider = auth_provider
        self.google_sub = google_sub
        self.profile_image = profile_image
        self.created_at = datetime.utcnow()
        self.last_login = None
        self.is_active = True

    def check_password(self, password):
        """Check if provided password matches hash."""
        return bool(self._password_hash) and check_password_hash(self._password_hash, password)

    def set_password(self, password):
        """Set new password."""
        self._password_hash = generate_password_hash(password)

    def get_id(self):
        """Return user ID for Flask-Login."""
        return self.id

    @property
    def is_active(self):
        return getattr(self, '_is_active', True)

    @is_active.setter
    def is_active(self, value):
        self._is_active = value

    @property
    def password_hash(self):
        return self._password_hash

    @password_hash.setter
    def password_hash(self, value):
        self._password_hash = value

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'email': self.email,
            'password_hash': self._password_hash,
            'name': self.name,
            'business_id': ObjectId(self.business_id) if self.business_id else None,
            'role': self.role,
            'auth_provider': self.auth_provider,
            'google_sub': self.google_sub,
            'profile_image': self.profile_image,
            'created_at': self.created_at,
            'last_login': self.last_login,
            'is_active': self.is_active,
        }

    @classmethod
    def from_dict(cls, data):
        """Create User from MongoDB document."""
        if not data:
            return None
        user = cls(
            email=data['email'],
            password='',  # Will be set via password_hash
            name=data['name'],
            business_id=str(data['business_id']) if data.get('business_id') else None,
            role=data.get('role', 'owner'),
            _id=data.get('_id'),
            auth_provider=data.get('auth_provider', 'password'),
            google_sub=data.get('google_sub'),
            profile_image=data.get('profile_image'),
        )
        user._password_hash = data.get('password_hash')
        user.created_at = data.get('created_at', datetime.utcnow())
        user.last_login = data.get('last_login')
        user.is_active = data.get('is_active', True)
        return user

    def __repr__(self):
        return f'<User {self.email}>'