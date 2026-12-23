"""Replenishment policies for FlowTwin simulation."""

from dataclasses import dataclass
from typing import Dict, Any
from app.simulation.state import SimProductState

@dataclass
class ReplenishmentPolicy:
    """
    Daily-checked order-up-to policy for inventory simulation.

    Implements an (s, S)-style policy variant:
    - Reorder point (s) = adjusted_reorder_point
    - Order quantity (Q) = target_inventory_position - current_inventory_position
    - Target = demand during (lead_time + review_period_days) + safety_stock

    This avoids duplicate orders by checking inventory position (on_hand + on_order).
    """

    review_period_days: int = 14  # Coverage window used to calculate the target position

    def calculate_order_quantity(
        self,
        state: SimProductState,
        inventory_position: int,
        multiplier: float = 1.0,
    ) -> int:
        """
        Calculate order quantity based on inventory position.

        Args:
            state: Product state with adjusted parameters
            inventory_position: Current on_hand + on_order
            multiplier: Scenario order quantity multiplier

        Returns:
            Order quantity (0 if no order needed)
        """
        if state.adjusted_demand <= 0 or not self.should_reorder(state, inventory_position):
            return 0

        # Target inventory position = demand during (lead_time + review_period) + safety_stock
        target_position = int(round(
            state.adjusted_demand * (state.adjusted_lead_time + self.review_period_days)
            + state.adjusted_safety_stock
        ))

        # Order up to target
        order_qty = target_position - inventory_position
        order_qty = int(round(order_qty * multiplier))

        return max(order_qty, 0)

    def should_reorder(self, state: SimProductState, inventory_position: int) -> bool:
        """Check if a reorder should be placed."""
        reorder_point = state.adjusted_reorder_point or state.reorder_point
        return inventory_position <= reorder_point

    def calculate_reorder_point(self, state: SimProductState) -> int:
        """Calculate reorder point: demand * lead_time + safety_stock."""
        return int(round(
            state.adjusted_demand * state.adjusted_lead_time + state.adjusted_safety_stock
        ))

    def calculate_target_stock(self, state: SimProductState) -> int:
        """Calculate target inventory level."""
        return int(round(
            state.adjusted_demand * (state.adjusted_lead_time + self.review_period_days)
            + state.adjusted_safety_stock
        ))


class BaseStockPolicy(ReplenishmentPolicy):
    """Base-stock (order-up-to) policy."""

    def calculate_order_quantity(
        self,
        state: SimProductState,
        inventory_position: int,
        multiplier: float = 1.0,
    ) -> int:
        """Order up to base stock level."""
        base_stock = self.calculate_target_stock(state)
        order_qty = int(round((base_stock - inventory_position) * multiplier))
        return max(order_qty, 0)


class FixedOrderQuantityPolicy(ReplenishmentPolicy):
    """Fixed order quantity (Q) with reorder point (s)."""

    def __init__(self, fixed_order_qty: int = 0, review_period_days: int = 14):
        super().__init__(review_period_days)
        self.fixed_order_qty = fixed_order_qty

    def calculate_order_quantity(
        self,
        state: SimProductState,
        inventory_position: int,
        multiplier: float = 1.0,
    ) -> int:
        """Return fixed order quantity if reorder point reached."""
        if self.should_reorder(state, inventory_position):
            return int(round(self.fixed_order_qty * multiplier))
        return 0


def get_policy(policy_name: str, **kwargs) -> ReplenishmentPolicy:
    """Factory function to get replenishment policy by name."""
    policies = {
        'periodic_review': ReplenishmentPolicy,
        'base_stock': BaseStockPolicy,
        'fixed_qty': FixedOrderQuantityPolicy,
    }

    policy_class = policies.get(policy_name, ReplenishmentPolicy)
    return policy_class(**kwargs)