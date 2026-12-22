"""Pytest configuration and fixtures for FlowTwin tests."""

import pytest
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def app():
    """Create Flask app for testing."""
    from app import create_app
    app = create_app('testing')
    with app.app_context():
        yield app


@pytest.fixture
def client(app):
    """Create test client."""
    return app.test_client()


@pytest.fixture
def sample_products():
    """Sample product data for tests."""
    return [
        {
            'product_id': 'TEST001',
            'name': 'Test Product 1',
            'category': 'Category A',
            'supplier_id': 'SUP001',
            'unit_purchase_cost': 100.0,
            'selling_price': 150.0,
            'current_stock': 100,
            'reorder_point': 20,
            'safety_stock': 10,
            'avg_daily_demand': 10.0,
            'unit_of_measure': 'units',
        }
    ]


@pytest.fixture
def sample_suppliers():
    """Sample supplier data for tests."""
    return [
        {
            'supplier_id': 'SUP001',
            'name': 'Test Supplier',
            'lead_time_days': 7,
            'payment_terms': 'Net 30',
        }
    ]


@pytest.fixture
def sample_assumptions():
    """Sample scenario assumptions for tests."""
    from app.models.scenario import ScenarioAssumptions
    return ScenarioAssumptions(horizon_days=30)