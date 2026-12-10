"""Coordinator Agent — orchestrates all 6 agents, evaluates event probabilities, and persists plans."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from agents.demand_agent import DemandAgent
from agents.route_agent import RouteAgent
from agents.weather_agent import WeatherAgent
from config import DB_PATH
import database as db
from engine.optimizer import LogisticsOptimizer
from utils.scoring import compute_event_occurrence_probability


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class CoordinatorReport:
    run_id: str
    weather: Dict[str, Any]
    demands: List[Dict[str, Any]]
    safe_routes: List[Dict[str, Any]]
    rejected_routes: List[Dict[str, Any]]
    delivery_plans: List[Dict[str, Any]]
    unassigned_incidents: List[Dict[str, Any]]
    validation_passed: bool
    validation_errors: List[str]
    event_probabilities: List[Dict[str, Any]] = field(default_factory=list)
    execution_status: str = "COMPLETED"
    timestamp_utc: str = field(default_factory=_utc_now)
    decision_explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class CoordinatorAgent:
    """Central multi-agent coordinator for RESQSWARM."""

    name = "Coordinator Agent"

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.weather_agent = WeatherAgent()
        self.demand_agent = DemandAgent()
        self.route_agent = RouteAgent()
        self.optimizer = LogisticsOptimizer()

    def _validate_plans(
        self,
        plans: List[Dict[str, Any]],
        suppliers: List[Dict[str, Any]],
        vehicles: List[Dict[str, Any]],
        rejected_road_ids: set[str],
    ) -> List[str]:
        errors: List[str] = []
        sup_inv = {s["id"]: s["inventory"] for s in suppliers}
        veh_map = {v["id"]: v for v in vehicles}
        used_vehicles: set[str] = set()
        committed_stock: Dict[str, Dict[str, int]] = {}

        for p in plans:
            if p["road_id"] in rejected_road_ids:
                errors.append(f"{p['id']}: uses blocked road {p['road_id']}.")
            v = veh_map.get(p["vehicle_id"])
            if not v:
                errors.append(f"{p['id']}: unknown vehicle {p['vehicle_id']}.")
            else:
                if p["total_units"] > int(v["capacity_units"]):
                    errors.append(
                        f"{p['id']}: load {p['total_units']} exceeds capacity {v['capacity_units']}."
                    )
            if p["vehicle_id"] in used_vehicles:
                errors.append(f"{p['id']}: vehicle {p['vehicle_id']} double-booked.")
            used_vehicles.add(p["vehicle_id"])

            sup_id = p["supplier_id"]
            committed_stock.setdefault(sup_id, {})
            for item, qty in p["allocated_items"].items():
                committed_stock[sup_id][item] = committed_stock[sup_id].get(item, 0) + qty
                avail = sup_inv.get(sup_id, {}).get(item, 0)
                if committed_stock[sup_id][item] > avail:
                    errors.append(
                        f"{p['id']}: supplier {sup_id} over-allocated {item} ({committed_stock[sup_id][item]} > {avail})."
                    )
        return errors

    def run_swarm(
        self,
        force_simulated_weather: bool = False,
        simulated_rainfall_override: Optional[float] = None,
    ) -> CoordinatorReport:
        """Execute all six agents in sequence, validate, save plans, and log activity."""
        run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
        now = _utc_now()

        # 1. Weather Intelligence Agent
        weather = self.weather_agent.evaluate(
            force_simulated=force_simulated_weather,
            simulated_rainfall_override=simulated_rainfall_override,
        )
        db.log_agent_activity(
            run_id=run_id,
            agent_name="Weather Agent",
            status=weather.execution_status,
            summary=weather.decision_explanation,
            payload=weather.to_dict(),
            db_path=self.db_path,
        )

        # 2. Emergency Demand Agent
        open_incidents = db.fetch_incidents(db_path=self.db_path, status_filter="OPEN")
        demands = self.demand_agent.evaluate(
            incidents=open_incidents,
            weather_multiplier=weather.risk_multiplier,
        )
        demand_summary = (
            f"Evaluated {len(demands)} open incident(s); top priority={demands[0].community_name} ({demands[0].priority_score}/100)"
            if demands
            else "No open incidents requiring immediate allocation."
        )
        db.log_agent_activity(
            run_id=run_id,
            agent_name="Demand Agent",
            status="COMPLETED",
            summary=demand_summary,
            payload={"demands": [d.to_dict() for d in demands]},
            db_path=self.db_path,
        )

        # 3. Route Intelligence Agent
        roads = db.fetch_roads(db_path=self.db_path)
        route_eval = self.route_agent.evaluate_corridors(
            roads=roads,
            weather_risk_level=weather.risk_level,
        )
        safe_routes = route_eval["safe_routes"]
        rejected_routes = route_eval["rejected_routes"]
        db.log_agent_activity(
            run_id=run_id,
            agent_name="Route Agent",
            status="COMPLETED",
            summary=f"{len(safe_routes)} safe corridors cleared; rejected {len(rejected_routes)} flooded/blocked road(s)",
            payload={
                "safe_count": len(safe_routes),
                "rejected": [r.to_dict() for r in rejected_routes],
            },
            db_path=self.db_path,
        )

        # 4. Supply + Fleet + Optimization Engine
        suppliers = db.fetch_suppliers_with_inventory(db_path=self.db_path)
        vehicles = db.fetch_vehicles(db_path=self.db_path)
        plans, unassigned = self.optimizer.optimize(
            demands=demands,
            suppliers=suppliers,
            vehicles=vehicles,
            safe_routes=safe_routes,
            weather=weather,
        )

        db.log_agent_activity(
            run_id=run_id,
            agent_name="Supply Agent",
            status="COMPLETED",
            summary=f"Matched {len(plans)} order(s) across {len(suppliers)} Hyderabad relief depots",
            payload={
                "allocations": [
                    {"plan_id": p["id"], "supplier": p["supplier_name"], "items": p["allocated_items"]}
                    for p in plans
                ]
            },
            db_path=self.db_path,
        )
        db.log_agent_activity(
            run_id=run_id,
            agent_name="Fleet Agent",
            status="COMPLETED",
            summary=f"Assigned {len(plans)} vehicle(s); {len(unassigned)} incident(s) pending resources",
            payload={
                "assignments": [
                    {
                        "plan_id": p["id"],
                        "vehicle": p["vehicle_name"],
                        "utilization_pct": p["capacity_utilization_pct"],
                    }
                    for p in plans
                ],
                "unassigned": unassigned,
            },
            db_path=self.db_path,
        )

        # 5. Community Event Occurrence Probability Forecasts
        communities = db.fetch_communities(db_path=self.db_path)
        plan_by_com = {p["community_id"]: p for p in plans}
        demand_by_com = {d.community_id: d for d in demands}
        event_probabilities: List[Dict[str, Any]] = []

        for com in communities:
            cid = com["id"]
            com_roads = [r for r in roads if r["to_id"] == cid]
            blocked_cnt = sum(1 for r in com_roads if r["status"] == "FLOODED_BLOCKED")
            dem = demand_by_com.get(cid)
            pln = plan_by_com.get(cid)
            if dem and pln:
                coverage = round((pln["total_units"] / max(dem.total_units, 1)) * 100.0, 1)
            elif dem and not pln:
                coverage = 0.0
            else:
                coverage = 100.0

            prob = compute_event_occurrence_probability(
                rainfall_mm_h=weather.rainfall_mm_h,
                wind_speed_kmh=weather.wind_speed_kmh,
                flood_depth_m=float(com["flood_depth_m"]),
                water_isolated=bool(com["water_isolated"]),
                blocked_corridors=blocked_cnt,
                total_corridors=max(len(com_roads), 1),
                supply_coverage_pct=coverage,
                severity=str(com["severity"]),
            )
            prob["community_id"] = cid
            prob["community_name"] = com["name"]
            prob["zone"] = com["zone"]
            event_probabilities.append(prob)

        event_probabilities.sort(
            key=lambda x: x["overall_escalation_probability_pct"], reverse=True
        )

        # 6. Coordinator Validation & Persistence
        rejected_ids = {r.road_id for r in rejected_routes}
        validation_errors = self._validate_plans(plans, suppliers, vehicles, rejected_ids)
        validation_passed = len(validation_errors) == 0

        if validation_passed:
            db.save_delivery_plans(plans, db_path=self.db_path)

        coord_explanation = (
            f"Synthesized Weather ({weather.risk_level}), Demand ({len(demands)} incidents), "
            f"Route ({len(rejected_routes)} blocked excluded), Supply, and Fleet outputs into "
            f"{len(plans)} validated plan(s); top escalation probability={event_probabilities[0]['overall_escalation_probability_pct']}% "
            f"at {event_probabilities[0]['community_name']}."
            if event_probabilities
            else f"Generated {len(plans)} delivery plan(s)."
        )

        db.log_agent_activity(
            run_id=run_id,
            agent_name="Coordinator Agent",
            status="COMPLETED" if validation_passed else "WARNING",
            summary=coord_explanation if validation_passed else f"Validation detected {len(validation_errors)} issue(s)",
            payload={
                "plans_generated": len(plans),
                "unassigned_count": len(unassigned),
                "validation_errors": validation_errors,
                "event_probabilities": event_probabilities,
            },
            db_path=self.db_path,
        )

        return CoordinatorReport(
            run_id=run_id,
            weather=weather.to_dict(),
            demands=[d.to_dict() for d in demands],
            safe_routes=[r.to_dict() for r in safe_routes],
            rejected_routes=[r.to_dict() for r in rejected_routes],
            delivery_plans=plans,
            unassigned_incidents=unassigned,
            validation_passed=validation_passed,
            validation_errors=validation_errors,
            event_probabilities=event_probabilities,
            execution_status="COMPLETED" if validation_passed else "WARNING",
            timestamp_utc=now,
            decision_explanation=coord_explanation,
        )
