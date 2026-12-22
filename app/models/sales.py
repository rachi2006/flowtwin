"""Sales record model for FlowTwin."""

from datetime import datetime
from bson import ObjectId


class SalesRecord:
    """Daily sales record for a product."""

    def __init__(
        self,
        business_id,
        product_id,
        date,
        units_sold,
        unit_price=None,
        revenue=None,
        _id=None,
    ):
        self.id = str(_id) if _id else None
        self.business_id = str(business_id)
        self.product_id = str(product_id)
        self.date = date if isinstance(date, datetime) else datetime.combine(date, datetime.min.time())
        self.units_sold = int(units_sold)
        self.unit_price = float(unit_price) if unit_price is not None else 0.0
        self.revenue = float(revenue) if revenue is not None else (self.units_sold * self.unit_price)
        self.created_at = datetime.utcnow()

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'business_id': ObjectId(self.business_id),
            'product_id': ObjectId(self.product_id),
            'date': self.date,
            'units_sold': self.units_sold,
            'unit_price': self.unit_price,
            'revenue': self.revenue,
            'created_at': self.created_at,
        }

    @classmethod
    def from_dict(cls, data):
        """Create SalesRecord from MongoDB document."""
        if not data:
            return None
        record = cls(
            business_id=str(data['business_id']),
            product_id=str(data['product_id']),
            date=data['date'],
            units_sold=data['units_sold'],
            unit_price=data.get('unit_price'),
            revenue=data.get('revenue'),
            _id=data.get('_id'),
        )
        record.created_at = data.get('created_at', datetime.utcnow())
        return record

    def __repr__(self):
        return f'<SalesRecord {self.product_id} on {self.date.date()}: {self.units_sold} units>'