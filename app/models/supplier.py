"""Supplier model for FlowTwin."""

from datetime import datetime
from bson import ObjectId


class Supplier:
    """Supplier model."""

    def __init__(
        self,
        business_id,
        supplier_id,
        name,
        contact_person='',
        email='',
        phone='',
        address='',
        lead_time_days=7,
        payment_terms='Net 30',
        is_active=True,
        _id=None,
    ):
        self.id = str(_id) if _id else None
        self.business_id = str(business_id)
        self.supplier_id = supplier_id.strip()
        self.name = name.strip()
        self.contact_person = contact_person.strip()
        self.email = email.strip().lower()
        self.phone = phone.strip()
        self.address = address.strip()
        self.lead_time_days = int(lead_time_days)
        self.payment_terms = payment_terms
        self.is_active = is_active
        self.created_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'business_id': ObjectId(self.business_id),
            'supplier_id': self.supplier_id,
            'name': self.name,
            'contact_person': self.contact_person,
            'email': self.email,
            'phone': self.phone,
            'address': self.address,
            'lead_time_days': self.lead_time_days,
            'payment_terms': self.payment_terms,
            'is_active': self.is_active,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
        }

    @classmethod
    def from_dict(cls, data):
        """Create Supplier from MongoDB document."""
        if not data:
            return None
        supplier = cls(
            business_id=str(data['business_id']),
            supplier_id=data['supplier_id'],
            name=data['name'],
            contact_person=data.get('contact_person', ''),
            email=data.get('email', ''),
            phone=data.get('phone', ''),
            address=data.get('address', ''),
            lead_time_days=data.get('lead_time_days', 7),
            payment_terms=data.get('payment_terms', 'Net 30'),
            is_active=data.get('is_active', True),
            _id=data.get('_id'),
        )
        supplier.created_at = data.get('created_at', datetime.utcnow())
        supplier.updated_at = data.get('updated_at', datetime.utcnow())
        return supplier

    def __repr__(self):
        return f'<Supplier {self.supplier_id}: {self.name}>'