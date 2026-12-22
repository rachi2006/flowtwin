"""Product model for FlowTwin."""

from datetime import datetime
from bson import ObjectId


class Product:
    """Product/inventory item model."""

    def __init__(
        self,
        business_id,
        product_id,
        name,
        category,
        supplier_id,
        unit_purchase_cost,
        selling_price,
        current_stock,
        reorder_point,
        safety_stock=0,
        avg_daily_demand=0,
        unit_of_measure='units',
        _id=None,
    ):
        self.id = str(_id) if _id else None
        self.business_id = str(business_id)
        self.product_id = product_id.strip()
        self.name = name.strip()
        self.category = category.strip()
        self.supplier_id = str(supplier_id) if supplier_id else None
        self.unit_purchase_cost = float(unit_purchase_cost)
        self.selling_price = float(selling_price)
        self.current_stock = int(current_stock)
        self.reorder_point = int(reorder_point)
        self.safety_stock = int(safety_stock)
        self.avg_daily_demand = float(avg_daily_demand)
        self.unit_of_measure = unit_of_measure
        self.created_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()
        self.is_active = True

    @property
    def stock_coverage_days(self):
        """Calculate stock coverage in days."""
        if self.avg_daily_demand > 0:
            return self.current_stock / self.avg_daily_demand
        return float('inf')

    @property
    def inventory_value(self):
        """Calculate inventory value at purchase cost."""
        return self.current_stock * self.unit_purchase_cost

    @property
    def risk_status(self):
        """Determine stock risk status."""
        if self.current_stock <= 0:
            return 'out_of_stock'
        elif self.current_stock <= self.reorder_point:
            return 'critical'
        elif self.stock_coverage_days <= 7:
            return 'low'
        elif self.stock_coverage_days <= 14:
            return 'medium'
        return 'healthy'

    @property
    def suggested_reorder_qty(self):
        """Calculate suggested reorder quantity (simple EOQ-inspired)."""
        if self.avg_daily_demand > 0:
            # Simple heuristic: 2 weeks of demand + safety stock
            return max(int(self.avg_daily_demand * 14) + self.safety_stock - self.current_stock, 0)
        return 0

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'business_id': ObjectId(self.business_id),
            'product_id': self.product_id,
            'name': self.name,
            'category': self.category,
            'supplier_id': ObjectId(self.supplier_id) if self.supplier_id else None,
            'unit_purchase_cost': self.unit_purchase_cost,
            'selling_price': self.selling_price,
            'current_stock': self.current_stock,
            'reorder_point': self.reorder_point,
            'safety_stock': self.safety_stock,
            'avg_daily_demand': self.avg_daily_demand,
            'unit_of_measure': self.unit_of_measure,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'is_active': self.is_active,
        }

    @classmethod
    def from_dict(cls, data):
        """Create Product from MongoDB document."""
        if not data:
            return None
        product = cls(
            business_id=str(data['business_id']),
            product_id=data['product_id'],
            name=data['name'],
            category=data['category'],
            supplier_id=str(data['supplier_id']) if data.get('supplier_id') else None,
            unit_purchase_cost=data['unit_purchase_cost'],
            selling_price=data['selling_price'],
            current_stock=data['current_stock'],
            reorder_point=data['reorder_point'],
            safety_stock=data.get('safety_stock', 0),
            avg_daily_demand=data.get('avg_daily_demand', 0),
            unit_of_measure=data.get('unit_of_measure', 'units'),
            _id=data.get('_id'),
        )
        product.created_at = data.get('created_at', datetime.utcnow())
        product.updated_at = data.get('updated_at', datetime.utcnow())
        product.is_active = data.get('is_active', True)
        return product

    def __repr__(self):
        return f'<Product {self.product_id}: {self.name}>'