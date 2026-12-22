"""Business model for FlowTwin."""

from datetime import datetime
from bson import ObjectId


class Business:
    """Business/tenant model for multi-tenancy."""

    def __init__(self, name, owner_id, currency='INR', locale='en-IN', _id=None):
        self.id = str(_id) if _id else None
        self.name = name.strip()
        self.owner_id = str(owner_id)
        self.currency = currency
        self.locale = locale
        self.currency_symbol = '₹' if currency == 'INR' else '$'
        self.created_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()
        self.is_active = True
        self.settings = {
            'default_simulation_horizon': 30,
            'low_stock_threshold_days': 7,
            'auto_reorder_enabled': False,
        }

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'name': self.name,
            'owner_id': ObjectId(self.owner_id),
            'currency': self.currency,
            'locale': self.locale,
            'currency_symbol': self.currency_symbol,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'is_active': self.is_active,
            'settings': self.settings,
        }

    @classmethod
    def from_dict(cls, data):
        """Create Business from MongoDB document."""
        if not data:
            return None
        business = cls(
            name=data['name'],
            owner_id=str(data['owner_id']),
            currency=data.get('currency', 'INR'),
            locale=data.get('locale', 'en-IN'),
            _id=data.get('_id')
        )
        business.currency_symbol = data.get('currency_symbol', '₹')
        business.created_at = data.get('created_at', datetime.utcnow())
        business.updated_at = data.get('updated_at', datetime.utcnow())
        business.is_active = data.get('is_active', True)
        business.settings = data.get('settings', {})
        return business

    def __repr__(self):
        return f'<Business {self.name}>'