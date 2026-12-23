"""Scenario and simulation result models for FlowTwin."""

from datetime import datetime
from bson import ObjectId
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List


@dataclass
class ScenarioAssumptions:
    """Assumptions for a simulation scenario."""
    # Demand adjustments
    demand_multiplier: float = 1.0
    demand_spike_days: Dict[int, float] = field(default_factory=dict)  # day -> multiplier

    # Supply adjustments
    lead_time_multiplier: float = 1.0
    lead_time_override: Optional[int] = None  # days, applies to all suppliers

    # Price adjustments
    selling_price_multiplier: float = 1.0
    purchase_cost_multiplier: float = 1.0

    # Inventory policy adjustments
    safety_stock_multiplier: float = 1.0
    safety_stock_override: Optional[int] = None  # units, applies to all products
    reorder_point_multiplier: float = 1.0
    order_quantity_multiplier: float = 1.0

    # Simulation settings
    horizon_days: int = 30
    demand_mode: str = 'fixed'  # 'fixed' or 'elastic'
    price_elasticity: float = -0.5  # for elastic demand mode

    def to_dict(self) -> Dict[str, Any]:
        return {
            'demand_multiplier': self.demand_multiplier,
            'demand_spike_days': self.demand_spike_days,
            'lead_time_multiplier': self.lead_time_multiplier,
            'lead_time_override': self.lead_time_override,
            'selling_price_multiplier': self.selling_price_multiplier,
            'purchase_cost_multiplier': self.purchase_cost_multiplier,
            'safety_stock_multiplier': self.safety_stock_multiplier,
            'safety_stock_override': self.safety_stock_override,
            'reorder_point_multiplier': self.reorder_point_multiplier,
            'order_quantity_multiplier': self.order_quantity_multiplier,
            'horizon_days': self.horizon_days,
            'demand_mode': self.demand_mode,
            'price_elasticity': self.price_elasticity,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ScenarioAssumptions':
        return cls(
            demand_multiplier=data.get('demand_multiplier', 1.0),
            demand_spike_days=data.get('demand_spike_days', {}),
            lead_time_multiplier=data.get('lead_time_multiplier', 1.0),
            lead_time_override=data.get('lead_time_override'),
            selling_price_multiplier=data.get('selling_price_multiplier', 1.0),
            purchase_cost_multiplier=data.get('purchase_cost_multiplier', 1.0),
            safety_stock_multiplier=data.get('safety_stock_multiplier', 1.0),
            safety_stock_override=data.get('safety_stock_override'),
            reorder_point_multiplier=data.get('reorder_point_multiplier', 1.0),
            order_quantity_multiplier=data.get('order_quantity_multiplier', 1.0),
            horizon_days=data.get('horizon_days', 30),
            demand_mode=data.get('demand_mode', 'fixed'),
            price_elasticity=data.get('price_elasticity', -0.5),
        )


@dataclass
class SimulationResult:
    """Results from a simulation run."""
    # Summary metrics
    total_demand: int = 0
    total_sold: int = 0
    total_revenue: float = 0.0
    total_cogs: float = 0.0
    gross_profit: float = 0.0
    purchasing_expenditure: float = 0.0
    ending_stock: int = 0
    ending_inventory_value: float = 0.0
    stockout_days: int = 0
    unmet_demand_units: int = 0
    demand_fulfillment_rate: float = 0.0
    peak_funding_requirement: float = 0.0

    # Per-product results
    product_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Daily time series
    daily_results: List[Dict[str, Any]] = field(default_factory=list)

    # Metadata
    simulation_horizon: int = 0
    methodology_version: str = '1.1.0'
    run_at: datetime = field(default_factory=datetime.utcnow)
    assumptions: Optional[ScenarioAssumptions] = None
    purchase_commitments: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'total_demand': self.total_demand,
            'total_sold': self.total_sold,
            'total_revenue': self.total_revenue,
            'total_cogs': self.total_cogs,
            'gross_profit': self.gross_profit,
            'purchasing_expenditure': self.purchasing_expenditure,
            'purchase_commitments': self.purchase_commitments,
            'ending_stock': self.ending_stock,
            'ending_inventory_value': self.ending_inventory_value,
            'stockout_days': self.stockout_days,
            'unmet_demand_units': self.unmet_demand_units,
            'demand_fulfillment_rate': self.demand_fulfillment_rate,
            'peak_funding_requirement': self.peak_funding_requirement,
            'product_results': self.product_results,
            'daily_results': self.daily_results,
            'simulation_horizon': self.simulation_horizon,
            'methodology_version': self.methodology_version,
            'run_at': self.run_at,
            'assumptions': self.assumptions.to_dict() if self.assumptions else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SimulationResult':
        result = cls(
            total_demand=data.get('total_demand', 0),
            total_sold=data.get('total_sold', 0),
            total_revenue=data.get('total_revenue', 0.0),
            total_cogs=data.get('total_cogs', 0.0),
            gross_profit=data.get('gross_profit', 0.0),
            purchasing_expenditure=data.get('purchasing_expenditure', 0.0),
            purchase_commitments=data.get('purchase_commitments', 0.0),
            ending_stock=data.get('ending_stock', 0),
            ending_inventory_value=data.get('ending_inventory_value', 0.0),
            stockout_days=data.get('stockout_days', 0),
            unmet_demand_units=data.get('unmet_demand_units', 0),
            demand_fulfillment_rate=data.get('demand_fulfillment_rate', 0.0),
            peak_funding_requirement=data.get('peak_funding_requirement', 0.0),
            product_results=data.get('product_results', {}),
            daily_results=data.get('daily_results', []),
            simulation_horizon=data.get('simulation_horizon', 0),
            methodology_version=data.get('methodology_version', '1.1.0'),
            run_at=data.get('run_at', datetime.utcnow()),
        )
        if data.get('assumptions'):
            result.assumptions = ScenarioAssumptions.from_dict(data['assumptions'])
        return result


class Scenario:
    """Scenario model for what-if analysis."""

    STATUS_DRAFT = 'draft'
    STATUS_RUNNING = 'running'
    STATUS_COMPLETED = 'completed'
    STATUS_FAILED = 'failed'

    def __init__(
        self,
        business_id,
        name,
        description='',
        assumptions=None,
        source_data_version='current',
        result=None,
        status=STATUS_DRAFT,
        is_baseline=False,
        _id=None,
        simulation_start_date=None,
    ):
        self.id = str(_id) if _id else None
        self.business_id = str(business_id)
        self.name = name.strip()
        self.description = description.strip()
        self.assumptions = assumptions or ScenarioAssumptions()
        self.source_data_version = source_data_version
        self.result = result
        self.status = status
        self.is_baseline = is_baseline
        self.created_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()
        self.run_at = None
        self.methodology_version = '1.1.0'
        self.simulation_start_date = simulation_start_date

    def to_dict(self):
        """Convert to dictionary for MongoDB storage."""
        return {
            '_id': ObjectId(self.id) if self.id else None,
            'business_id': ObjectId(self.business_id),
            'name': self.name,
            'description': self.description,
            'assumptions': self.assumptions.to_dict(),
            'source_data_version': self.source_data_version,
            'result': self.result.to_dict() if self.result else None,
            'status': self.status,
            'is_baseline': self.is_baseline,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'run_at': self.run_at,
            'methodology_version': self.methodology_version,
            'simulation_start_date': self.simulation_start_date,
        }

    @classmethod
    def from_dict(cls, data):
        """Create Scenario from MongoDB document."""
        if not data:
            return None
        scenario = cls(
            business_id=str(data['business_id']),
            name=data['name'],
            description=data.get('description', ''),
            assumptions=ScenarioAssumptions.from_dict(data.get('assumptions', {})),
            source_data_version=data.get('source_data_version', 'current'),
            result=SimulationResult.from_dict(data['result']) if data.get('result') else None,
            status=data.get('status', cls.STATUS_DRAFT),
            is_baseline=data.get('is_baseline', False),
            _id=data.get('_id'),
            simulation_start_date=data.get('simulation_start_date'),
        )
        scenario.created_at = data.get('created_at', datetime.utcnow())
        scenario.updated_at = data.get('updated_at', datetime.utcnow())
        scenario.run_at = data.get('run_at')
        scenario.methodology_version = data.get('methodology_version', '1.1.0')
        scenario.simulation_start_date = data.get('simulation_start_date')
        return scenario

    def __repr__(self):
        return f'<Scenario {self.name} ({self.status})>'