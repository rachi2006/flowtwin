"""Purchase order model for FlowTwin."""

from datetime import datetime
from bson import ObjectId


class PurchaseOrder:
    """Purchase order model."""

    STATUS_DRAFT = 'draft'
    STATUS_ORDERED = 'ordered'
    STATUS_RECEIVED = 'received'
    STATUS_CANCELLED = 'cancelled'

    def __init__(
        self,
        business_id,
        order_id,
        supplier_id,
        items,
        order_date,
        expected_date=None,
        status=STATUS_DRAFT,
        notes='',
        _id=None,
    ):
        self.id = str(_id) if _id else None
        self.business_id = str(business_id)
        self.order_id = order_id.strip()
        self.supplier_id = str(supplier_id)
        self.items = items  # List of dicts: {product_id, quantity, unit_cost}
        self.order_date = order_date if isinstance(order_date, datetime) else datetime.combine(order_date, datetime.min.time())
        self.expected_date = expected_date if isinstance(expected_date, datetime) else (datetime.combine(expected_date, datetime.min.time()) if expected_date else None)
        self.status = status
        self.notes = notes.strip()
        self.created_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()
        self.received_at = None

    @property
    def total_cost(self):
        """Calculate total order cost."""
        return sum(item.get('quantity', 0) * item.get('unit_cost', 0) for item in self.items)

    @property
    def is_pending(self):
        """Check if order is pending (not received or cancelled)."""
        return self.status in (self.STATUS_DRAFT, self.STATUS_ORDERED)

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'business_id': ObjectId(self.business_id),
            'order_id': self.order_id,
            'supplier_id': ObjectId(self.supplier_id),
            'items': self.items,
            'order_date': self.order_date,
            'expected_date': self.expected_date,
            'status': self.status,
            'notes': self.notes,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'received_at': self.received_at,
        }

    @classmethod
    def from_dict(cls, data):
        """Create PurchaseOrder from MongoDB document."""
        if not data:
            return None
        po = cls(
            business_id=str(data['business_id']),
            order_id=data['order_id'],
            supplier_id=str(data['supplier_id']),
            items=data['items'],
            order_date=data['order_date'],
            expected_date=data.get('expected_date'),
            status=data.get('status', cls.STATUS_DRAFT),
            notes=data.get('notes', ''),
            _id=data.get('_id'),
        )
        po.created_at = data.get('created_at', datetime.utcnow())
        po.updated_at = data.get('updated_at', datetime.utcnow())
        po.received_at = data.get('received_at')
        return po

    def __repr__(self):
        return f'<PurchaseOrder {self.order_id}: {self.status}>'