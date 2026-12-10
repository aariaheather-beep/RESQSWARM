"""Constrained supply-demand, route, and fleet optimization engine."""

from copy import deepcopy
from typing import Any, Dict, List, Tuple

from agents.demand_agent import CommunityDemand
from agents.fleet_agent import FleetAgent
from agents.route_agent import RouteAgent, RouteEvaluation
from agents.supply_agent import SupplyAgent
from agents.weather_agent import WeatherReport


def _fit_items_to_capacity(
    available_items: Dict[str, int],
    capacity_units: int,
) -> Dict[str, int]:
    """Scale allocated item quantities down proportionally if they exceed vehicle capacity."""
    total = sum(available_items.values())
    if total <= capacity_units:
        return dict(available_items)
    if capacity_units <= 0 or total == 0:
        return {k: 0 for k in available_items}

    ratio = capacity_units / float(total)
    scaled: Dict[str, int] = {
        k: min(v, int(v * ratio)) for k, v in available_items.items()
    }
    remaining_cap = capacity_units - sum(scaled.values())

    # Distribute any rounding remainder up to available stock
    for k in sorted(available_items.keys()):
        if remaining_cap <= 0:
            break
        headroom = available_items[k] - scaled[k]
        if headroom > 0:
            add = min(headroom, remaining_cap)
            scaled[k] += add
            remaining_cap -= add
    return scaled


class LogisticsOptimizer:
    """Matches prioritized community demands with stocked suppliers, safe routes, and fleet."""

    def __init__(self) -> None:
        self.supply_agent = SupplyAgent()
        self.route_agent = RouteAgent()
        self.fleet_agent = FleetAgent()

    def optimize(
        self,
        demands: List[CommunityDemand],
        suppliers: List[Dict[str, Any]],
        vehicles: List[Dict[str, Any]],
        safe_routes: List[RouteEvaluation],
        weather: WeatherReport,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Generate optimal validated delivery plans and track any unmet incidents."""
        remaining_inventory: Dict[str, Dict[str, int]] = {
            s["id"]: deepcopy(s["inventory"]) for s in suppliers
        }
        suppliers_meta: Dict[str, Dict[str, Any]] = {s["id"]: s for s in suppliers}
        remaining_vehicles: List[Dict[str, Any]] = [
            dict(v) for v in vehicles if v.get("status") == "AVAILABLE"
        ]

        plans: List[Dict[str, Any]] = []
        unassigned: List[Dict[str, Any]] = []

        for idx, demand in enumerate(demands, start=1):
            supplier_matches = self.supply_agent.evaluate_for_demand(
                demand=demand,
                remaining_inventory=remaining_inventory,
                suppliers_meta=suppliers_meta,
            )
            if not supplier_matches:
                unassigned.append(
                    {
                        "incident_id": demand.incident_id,
                        "community_name": demand.community_name,
                        "reason": "No operational supplier has remaining stock for required items.",
                    }
                )
                continue

            require_flood = weather.requires_flood_capable_fleet or demand.water_isolated

            chosen_bundle = None
            for match in supplier_matches:
                route = self.route_agent.best_route(
                    safe_routes=safe_routes,
                    supplier_id=match.supplier_id,
                    community_id=demand.community_id,
                )
                if route is None:
                    continue

                order_units = sum(match.available_for_order.values())
                vehicle = self.fleet_agent.assign_vehicle(
                    preferred_supplier_id=match.supplier_id,
                    required_units=order_units,
                    require_flood_capable=require_flood,
                    available_vehicles=remaining_vehicles,
                )
                if vehicle is None and require_flood:
                    # Try standard vehicle only if community isn't water-isolated
                    if not demand.water_isolated:
                        vehicle = self.fleet_agent.assign_vehicle(
                            preferred_supplier_id=match.supplier_id,
                            required_units=order_units,
                            require_flood_capable=False,
                            available_vehicles=remaining_vehicles,
                        )
                if vehicle is None:
                    continue

                chosen_bundle = (match, route, vehicle)
                break

            if chosen_bundle is None:
                unassigned.append(
                    {
                        "incident_id": demand.incident_id,
                        "community_name": demand.community_name,
                        "reason": (
                            "No combination of stocked supplier, safe non-flooded route, "
                            "and eligible available vehicle found."
                        ),
                    }
                )
                continue

            match, route, vehicle = chosen_bundle
            allocated_items = _fit_items_to_capacity(
                match.available_for_order, vehicle.capacity_units
            )
            total_units = sum(allocated_items.values())
            if total_units <= 0:
                unassigned.append(
                    {
                        "incident_id": demand.incident_id,
                        "community_name": demand.community_name,
                        "reason": "Allocated load resolved to 0 units under current stock/capacity.",
                    }
                )
                continue

            # Reserve stock & vehicle in working state so subsequent incidents don't double-allocate
            for item_name, qty in allocated_items.items():
                remaining_inventory[match.supplier_id][item_name] = max(
                    0, remaining_inventory[match.supplier_id].get(item_name, 0) - qty
                )
            remaining_vehicles = [
                v for v in remaining_vehicles if v["id"] != vehicle.vehicle_id
            ]

            utilization_pct = round(
                (total_units / max(vehicle.capacity_units, 1)) * 100.0, 1
            )
            speed_factor = 0.8 if route.status == "CONGESTED" else 1.0
            eta_minutes = round(
                (route.distance_km / max(vehicle.speed_kmh * speed_factor, 10.0)) * 60.0,
                1,
            )

            shortfall_notes: List[str] = []
            if total_units < demand.total_units:
                pct = round((total_units / max(demand.total_units, 1)) * 100.0, 1)
                shortfall_notes.append(
                    f"Partial fulfillment ({pct}% of requested {demand.total_units:,} units due to stock/vehicle cap)."
                )
            if vehicle.repositioned_from_other_hub:
                shortfall_notes.append(
                    f"Vehicle repositioned from {vehicle.home_supplier_id}."
                )
            shortfall_notes.append(f"Route safety: {route.safety_label} ({route.hazard_reason}).")

            plan_id = f"PLN-{demand.incident_id.split('-')[-1]}-{idx:02d}"
            plans.append(
                {
                    "id": plan_id,
                    "incident_id": demand.incident_id,
                    "community_id": demand.community_id,
                    "community_name": demand.community_name,
                    "supplier_id": match.supplier_id,
                    "supplier_name": match.supplier_name,
                    "vehicle_id": vehicle.vehicle_id,
                    "vehicle_name": vehicle.vehicle_name,
                    "road_id": route.road_id,
                    "road_name": route.road_name,
                    "waypoints": route.waypoints,
                    "allocated_items": allocated_items,
                    "total_units": total_units,
                    "capacity_utilization_pct": utilization_pct,
                    "distance_km": route.distance_km,
                    "eta_minutes": eta_minutes,
                    "priority_score": demand.priority_score,
                    "weather_risk": weather.risk_level,
                    "status": "PENDING_APPROVAL",
                    "notes": " ".join(shortfall_notes),
                }
            )

        return plans, unassigned
