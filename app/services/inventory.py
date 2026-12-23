"""Inventory calculations service for FlowTwin."""

from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
from collections import defaultdict
import statistics
from app.models.purchase_order import PurchaseOrder


class InventoryService:
    """Service for inventory calculations and metrics."""

    @staticmethod
    def calculate_avg_daily_demand(sales_records: List[Dict[str, Any]], product_id: str, days: int = 30) -> float:
        """Calculate average daily demand from sales records."""
        product_sales = [r for r in sales_records if r['product_id'] == product_id]
        if not product_sales:
            return 0.0

        # Sort by date and take the most recent N days
        product_sales.sort(key=lambda x: x['date'], reverse=True)
        recent_sales = product_sales[:days]

        if not recent_sales:
            return 0.0

        total_units = sum(r['units_sold'] for r in recent_sales)
        return total_units / len(recent_sales)

    @staticmethod
    def calculate_stock_coverage(current_stock: int, avg_daily_demand: float) -> float:
        """Calculate stock coverage in days."""
        if avg_daily_demand > 0:
            return current_stock / avg_daily_demand
        return float('inf')

    @staticmethod
    def calculate_reorder_point(avg_daily_demand: float, lead_time_days: int, safety_stock: int) -> int:
        """Calculate reorder point: avg_daily_demand * lead_time + safety_stock."""
        return int(round(avg_daily_demand * lead_time_days)) + safety_stock

    @staticmethod
    def calculate_suggested_reorder_qty(
        avg_daily_demand: float,
        current_stock: int,
        safety_stock: int,
        lead_time_days: int,
        review_period_days: int = 14
    ) -> int:
        """Calculate suggested reorder quantity."""
        if avg_daily_demand <= 0:
            return 0

        # Target stock = demand during (lead_time + review_period) + safety_stock
        target_stock = int(round(avg_daily_demand * (lead_time_days + review_period_days))) + safety_stock
        return max(target_stock - current_stock, 0)

    @staticmethod
    def determine_risk_status(
        current_stock: int,
        reorder_point: int,
        stock_coverage_days: float,
        avg_daily_demand: float
    ) -> str:
        """Determine stock risk status."""
        if current_stock <= 0:
            return 'out_of_stock'
        elif current_stock <= reorder_point:
            return 'critical'
        elif stock_coverage_days <= 10:
            return 'low'
        elif stock_coverage_days <= 14:
            return 'medium'
        return 'healthy'

    @staticmethod
    def calculate_inventory_value(products: List[Dict[str, Any]]) -> float:
        """Calculate total inventory value at purchase cost."""
        return sum(p['current_stock'] * p['unit_purchase_cost'] for p in products)

    @staticmethod
    def calculate_total_units(products: List[Dict[str, Any]]) -> int:
        """Calculate total units in inventory."""
        return sum(p['current_stock'] for p in products)

    @staticmethod
    def get_products_below_reorder(products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Get products below their reorder point."""
        return [p for p in products if p['current_stock'] <= p['reorder_point']]

    @staticmethod
    def get_products_at_risk(products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Get products at risk of running out (coverage <= 14 days)."""
        at_risk = []
        for p in products:
            coverage = InventoryService.calculate_stock_coverage(p['current_stock'], p['avg_daily_demand'])
            if coverage <= 14:
                at_risk.append(p)
        return at_risk

    @staticmethod
    def get_out_of_stock(products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Get products that are out of stock."""
        return [p for p in products if p['current_stock'] <= 0]

    @staticmethod
    def enrich_products_with_metrics(
        products: List[Dict[str, Any]],
        suppliers: List[Dict[str, Any]],
        sales_records: List[Dict[str, Any]],
        purchase_orders: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Enrich product data with calculated metrics."""
        # Build supplier lookup
        supplier_lookup = {s['supplier_id']: s for s in suppliers}

        # Calculate avg daily demand for each product from sales
        product_ids = set(p['product_id'] for p in products)
        avg_demands = {}
        for pid in product_ids:
            avg_demands[pid] = InventoryService.calculate_avg_daily_demand(sales_records, pid, 30)

        # Calculate incoming quantities from pending purchase orders
        incoming_qty = defaultdict(int)
        for po in purchase_orders:
            if po['status'] in (PurchaseOrder.STATUS_ORDERED, PurchaseOrder.STATUS_DRAFT):
                for item in po['items']:
                    incoming_qty[item['product_id']] += item['quantity']

        enriched = []
        for product in products:
            supplier = supplier_lookup.get(product['supplier_id'], {})
            lead_time = supplier.get('lead_time_days', 7)

            avg_demand = avg_demands.get(product['product_id'], product.get('avg_daily_demand', 0))
            coverage = InventoryService.calculate_stock_coverage(product['current_stock'], avg_demand)
            reorder_point = InventoryService.calculate_reorder_point(
                avg_demand, lead_time, product['safety_stock']
            )
            suggested_qty = InventoryService.calculate_suggested_reorder_qty(
                avg_demand, product['current_stock'], product['safety_stock'], lead_time
            )
            risk_status = InventoryService.determine_risk_status(
                product['current_stock'], reorder_point, coverage, avg_demand
            )

            enriched.append({
                **product,
                'supplier_name': supplier.get('name', 'Unknown'),
                'supplier_lead_time': lead_time,
                'avg_daily_demand': round(avg_demand, 2),
                'stock_coverage_days': round(coverage, 1) if coverage != float('inf') else None,
                'calculated_reorder_point': reorder_point,
                'suggested_reorder_qty': suggested_qty,
                'incoming_qty': incoming_qty.get(product['product_id'], 0),
                'risk_status': risk_status,
                'inventory_value': product['current_stock'] * product['unit_purchase_cost'],
                'potential_revenue': product['current_stock'] * product['selling_price'],
            })

        return enriched

    @staticmethod
    def calculate_revenue_and_profit(
        sales_records: List[Dict[str, Any]],
        products: List[Dict[str, Any]],
        days: int = 30
    ) -> Dict[str, float]:
        """Calculate revenue and gross profit for a period."""
        end_date = max((r['date'] for r in sales_records), default=datetime.now())
        start_date = end_date - timedelta(days=days)

        product_lookup = {p['product_id']: p for p in products}

        period_sales = [
            r for r in sales_records
            if start_date <= r['date'] <= end_date
        ]

        total_revenue = sum(r['revenue'] for r in period_sales)
        total_cogs = sum(
            r['units_sold'] * product_lookup.get(r['product_id'], {}).get('unit_purchase_cost', 0)
            for r in period_sales
        )
        gross_profit = total_revenue - total_cogs

        return {
            'revenue': total_revenue,
            'cogs': total_cogs,
            'gross_profit': gross_profit,
            'period_days': days,
            'start_date': start_date,
            'end_date': end_date,
        }

    @staticmethod
    def get_daily_sales_chart_data(
        sales_records: List[Dict[str, Any]],
        products: List[Dict[str, Any]],
        days: int = 30
    ) -> Dict[str, Any]:
        """Get daily sales data for charts."""
        end_date = max((r['date'] for r in sales_records), default=datetime.now())
        start_date = end_date - timedelta(days=days)

        # Group by date
        daily_data = defaultdict(lambda: {'revenue': 0, 'units': 0, 'cogs': 0})
        product_lookup = {p['product_id']: p for p in products}

        for r in sales_records:
            if start_date <= r['date'] <= end_date:
                date_str = r['date'].strftime('%Y-%m-%d')
                daily_data[date_str]['revenue'] += r['revenue']
                daily_data[date_str]['units'] += r['units_sold']
                cogs = r['units_sold'] * product_lookup.get(r['product_id'], {}).get('unit_purchase_cost', 0)
                daily_data[date_str]['cogs'] += cogs

        # Fill missing dates
        dates = []
        revenues = []
        units = []
        cogs_list = []
        profits = []

        current = start_date
        while current <= end_date:
            date_str = current.strftime('%Y-%m-%d')
            dates.append(current.strftime('%d %b'))
            data = daily_data[date_str]
            revenues.append(round(data['revenue'], 2))
            units.append(data['units'])
            cogs_list.append(round(data['cogs'], 2))
            profits.append(round(data['revenue'] - data['cogs'], 2))
            current += timedelta(days=1)

        return {
            'labels': dates,
            'revenue': revenues,
            'units': units,
            'cogs': cogs_list,
            'profit': profits,
        }

    @staticmethod
    def get_inventory_chart_data(products: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Get inventory data for charts."""
        # Top 10 products by inventory value
        sorted_products = sorted(products, key=lambda p: p['current_stock'] * p['unit_purchase_cost'], reverse=True)
        top_products = sorted_products[:10]

        return {
            'labels': [p['name'] for p in top_products],
            'stock_values': [p['current_stock'] * p['unit_purchase_cost'] for p in top_products],
            'stock_units': [p['current_stock'] for p in top_products],
            'categories': [p['category'] for p in top_products],
        }

    @staticmethod
    def get_category_breakdown(products: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Get inventory breakdown by category."""
        category_data = defaultdict(lambda: {'units': 0, 'value': 0, 'count': 0})

        for p in products:
            cat = p['category']
            category_data[cat]['units'] += p['current_stock']
            category_data[cat]['value'] += p['current_stock'] * p['unit_purchase_cost']
            category_data[cat]['count'] += 1

        return {
            'categories': list(category_data.keys()),
            'units': [category_data[c]['units'] for c in category_data],
            'values': [category_data[c]['value'] for c in category_data],
            'counts': [category_data[c]['count'] for c in category_data],
        }

    @staticmethod
    def get_supplier_breakdown(
        products: List[Dict[str, Any]],
        suppliers: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Get inventory breakdown by supplier."""
        supplier_lookup = {s['supplier_id']: s for s in suppliers}
        supplier_data = defaultdict(lambda: {'units': 0, 'value': 0, 'products': 0, 'name': ''})

        for p in products:
            sup_id = p['supplier_id']
            supplier = supplier_lookup.get(sup_id, {})
            supplier_data[sup_id]['name'] = supplier.get('name', 'Unknown')
            supplier_data[sup_id]['units'] += p['current_stock']
            supplier_data[sup_id]['value'] += p['current_stock'] * p['unit_purchase_cost']
            supplier_data[sup_id]['products'] += 1

        return {
            'suppliers': list(supplier_data.keys()),
            'names': [supplier_data[s]['name'] for s in supplier_data],
            'units': [supplier_data[s]['units'] for s in supplier_data],
            'values': [supplier_data[s]['value'] for s in supplier_data],
            'product_counts': [supplier_data[s]['products'] for s in supplier_data],
        }

    @staticmethod
    def get_risk_distribution(products: List[Dict[str, Any]]) -> Dict[str, int]:
        """Get count of products by risk status."""
        distribution = {
            'healthy': 0,
            'medium': 0,
            'low': 0,
            'critical': 0,
            'out_of_stock': 0,
        }
        for p in products:
            status = p.get('risk_status', 'unknown')
            if status in distribution:
                distribution[status] += 1
            else:
                distribution[status] = 1
        return distribution

    @staticmethod
    def get_pending_purchase_orders(purchase_orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Get pending purchase orders sorted by expected date."""
        pending = [
            po for po in purchase_orders
            if po['status'] in (PurchaseOrder.STATUS_ORDERED, PurchaseOrder.STATUS_DRAFT)
        ]
        pending.sort(key=lambda x: x.get('expected_date') or datetime.max)
        return pending